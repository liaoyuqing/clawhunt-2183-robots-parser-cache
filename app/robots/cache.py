"""
缓存层：键 = host，24 小时 TTL，时钟可注入。

两种实现共用同一个协议 ``RobotsCache``：

* ``InMemoryRobotsCache`` —— 默认实现，进程内字典，零外部依赖；
* ``RedisRobotsCache``    —— 切换点：把 ``REDIS_URL`` 指到真实 Redis 即可，
  但 Redis **不是硬依赖**，默认路径完全不需要它。

时钟通过构造参数 ``clock`` 注入（返回 epoch 秒），因此「24 小时内重复判定
不再发起网络请求」这类用例可以离线复现。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

__all__ = [
    "CacheEntry",
    "InMemoryRobotsCache",
    "RobotsCache",
    "RedisRobotsCache",
    "SystemClock",
]


class SystemClock:
    """默认时钟：返回 epoch 秒。"""

    def now(self) -> float:
        return time.time()


def _read_clock(clock) -> float:
    """统一时钟取值：既接受 ``() -> float``，也接受带 ``now()`` 方法的对象。"""
    if clock is None:
        return time.time()
    now = getattr(clock, "now", None)
    if callable(now):
        return float(now())
    if callable(clock):
        return float(clock())
    return float(clock)


@dataclass(frozen=True)
class CacheEntry:
    """一条缓存记录。"""

    host: str
    payload: str
    stored_at: float
    expires_at: float

    def is_expired(self, now: float) -> bool:
        return now >= self.expires_at


class RobotsCache(Protocol):
    """缓存协议。"""

    def get(self, host: str) -> Optional[CacheEntry]:
        ...

    def set(self, host: str, payload: str, ttl_seconds: int) -> CacheEntry:
        ...

    def delete(self, host: str) -> None:
        ...


class InMemoryRobotsCache:
    """进程内实现（默认）。"""

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock = clock or SystemClock()
        self._entries: dict[str, CacheEntry] = {}
        self.hits = 0
        self.misses = 0

    def now(self) -> float:
        return _read_clock(self._clock)

    def get(self, host: str) -> Optional[CacheEntry]:
        entry = self._entries.get(host)
        if entry is None:
            self.misses += 1
            return None
        if entry.is_expired(self.now()):
            del self._entries[host]
            self.misses += 1
            return None
        self.hits += 1
        return entry

    def set(self, host: str, payload: str, ttl_seconds: int) -> CacheEntry:
        stored_at = self.now()
        entry = CacheEntry(
            host=host,
            payload=payload,
            stored_at=stored_at,
            expires_at=stored_at + ttl_seconds,
        )
        self._entries[host] = entry
        return entry

    def delete(self, host: str) -> None:
        self._entries.pop(host, None)

    def __len__(self) -> int:
        return len(self._entries)


class RedisRobotsCache:
    """Redis 实现（可选）。

    切换点：``RedisRobotsCache(redis_url=..., clock=...)``；默认值仍然是内存实现，
    所以单元测试与离线复现不需要 Redis。

    键名 ``robots:v1:{host}``，值是 JSON，Redis 自身的 TTL 负责过期。
    """

    KEY_PREFIX = "robots:v1:"

    def __init__(self, redis_url: str, clock: Callable[[], float] | None = None, client=None) -> None:
        self.redis_url = redis_url
        self._clock = clock or SystemClock()
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import redis  # 延迟导入：Redis 不是硬依赖

            self._client = redis.Redis.from_url(self.redis_url, decode_responses=True)
        return self._client

    def now(self) -> float:
        return self._clock.now()

    def _key(self, host: str) -> str:
        return self.KEY_PREFIX + host

    def get(self, host: str) -> Optional[CacheEntry]:
        raw = self.client.get(self._key(host))
        if not raw:
            return None
        import json

        data = json.loads(raw)
        entry = CacheEntry(
            host=host,
            payload=data["payload"],
            stored_at=float(data["stored_at"]),
            expires_at=float(data["expires_at"]),
        )
        if entry.is_expired(self.now()):
            self.client.delete(self._key(host))
            return None
        return entry

    def set(self, host: str, payload: str, ttl_seconds: int) -> CacheEntry:
        import json

        stored_at = self.now()
        entry = CacheEntry(
            host=host,
            payload=payload,
            stored_at=stored_at,
            expires_at=stored_at + ttl_seconds,
        )
        self.client.setex(
            self._key(host),
            ttl_seconds,
            json.dumps({"payload": payload, "stored_at": stored_at, "expires_at": entry.expires_at}),
        )
        return entry

    def delete(self, host: str) -> None:
        self.client.delete(self._key(host))
