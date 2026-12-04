"""
判定层：把解析器、缓存、抓取层拼成「这个 URL 能不能抓」。

对外三个入口：

* ``is_allowed(url, user_agent=None)`` → ``CrawlDecision``（含 allowed 与 matched_rule）；
* ``get_crawl_allowed(url, user_agent=None)`` → ``(allowed, matched_rule)``；
* ``crawl_delay(host)`` → 秒数或 None；
* ``fetch_robots(host)`` → 取回并写入缓存的 robots 文本。

本单口径（与平台需求原文一致，README 有对照表）：

* robots.txt 返回 404 或其它 4xx（429 除外）→ 该主机**无限制**；
* robots.txt 返回 5xx、超时或网络错误 → 该主机**全部禁止**，1 小时后重试；
* robots.txt 返回 429 → 按 Retry-After 退避，期间该主机保守按禁止处理；
* robots.txt 超过 500KB 只解析前 500KB；
* 缓存 24 小时有效（键 = host）。

缓存里存的永远是「该主机当前生效的 robots 文本」：

* 正常 2xx → 原始文本；
* 404 / 其它 4xx → 空文本（等价于无限制）；
* 5xx / 429 / 网络错误 → ``User-agent: *`` + ``Disallow: /``（等价于全部禁止）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional
from urllib.parse import urlsplit

from .cache import InMemoryRobotsCache, RobotsCache, SystemClock
from .fetcher import (
    OUTCOME_CLIENT_ERROR,
    OUTCOME_NOT_FOUND,
    OUTCOME_OK,
    OUTCOME_RATE_LIMITED,
    OUTCOME_SERVER_ERROR,
    OUTCOME_UNREACHABLE,
    RobotsFetchResult,
    RobotsFetcher,
    StaticRobotsFetcher,
)
from .parser import Rule, crawl_delay_for, decide, parse_robots
from .settings import RobotsSettings, load_settings

__all__ = [
    "CrawlDecision",
    "DENY_ALL_ROBOTS",
    "RobotsPolicy",
    "get_crawl_allowed",
    "get_policy",
]


DENY_ALL_ROBOTS = "User-agent: *" + chr(10) + "Disallow: /"


@dataclass(frozen=True)
class CrawlDecision:
    """判定结果（含原因，便于排查与埋点）。"""

    allowed: bool
    matched_rule: Optional[Rule]
    reason: str
    host: str
    from_cache: bool = False

    def to_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "host": self.host,
            "from_cache": self.from_cache,
            "matched_rule": self.matched_rule.to_dict() if self.matched_rule else None,
        }


class RobotsPolicy:
    """robots 合规策略对象。

    所有依赖都可注入：测试里换成离线桩与假时钟即可完整复现判定与缓存行为。
    """

    def __init__(
        self,
        fetcher: RobotsFetcher | None = None,
        cache: RobotsCache | None = None,
        settings: RobotsSettings | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.fetcher = fetcher or StaticRobotsFetcher()
        self.cache = cache or InMemoryRobotsCache(clock=clock or SystemClock())
        self._clock = clock

    @property
    def user_agent(self) -> str:
        return self.settings.user_agent_name

    # ------------------------------------------------------------------
    # 取回与缓存
    # ------------------------------------------------------------------
    def fetch_robots(self, host: str) -> str:
        """取回 host 的 robots.txt 文本（命中缓存则直接返回）。"""

        payload, _ = self._load(host)
        return payload

    def refresh_robots(self, host: str) -> RobotsFetchResult:
        """强制重新取回一次 robots.txt（忽略缓存），返回原始取回结果。"""

        host = (host or "").strip().lower()
        result = self.fetcher.fetch(host)
        payload = _payload_for_result(result)
        ttl = self._ttl_for(result)
        self.cache.set(host, payload, ttl)
        return result

    def _ttl_for(self, result: RobotsFetchResult) -> int:
        if result.outcome in (OUTCOME_SERVER_ERROR, OUTCOME_RATE_LIMITED, OUTCOME_UNREACHABLE):
            # 错误态短 TTL：本单口径是 1 小时后重试。
            return self.settings.error_retry_seconds
        return self.settings.cache_ttl_seconds

    def _load(self, host: str) -> tuple[str, bool]:
        """返回 ``(生效的 robots 文本, 是否来自缓存)``。"""

        host = (host or "").strip().lower()
        entry = self.cache.get(host)
        if entry is not None:
            return entry.payload, True
        result = self.fetcher.fetch(host)
        payload = _payload_for_result(result)
        self.cache.set(host, payload, self._ttl_for(result))
        return payload, False

    # ------------------------------------------------------------------
    # 判定
    # ------------------------------------------------------------------
    def is_allowed(self, url: str, user_agent: str | None = None) -> CrawlDecision:
        """判定某个 URL 是否允许抓取。"""

        host = host_of(url)
        agent = user_agent or self.user_agent
        text, from_cache = self._load(host)
        decision = decide(parse_robots(text), url, agent)
        return CrawlDecision(
            allowed=decision.allowed,
            matched_rule=decision.matched_rule,
            reason=decision.reason,
            host=host,
            from_cache=from_cache,
        )

    def get_crawl_allowed(self, url: str, user_agent: str | None = None) -> tuple[bool, Optional[Rule]]:
        """返回 ``(allowed, matched_rule)``。"""

        decision = self.is_allowed(url, user_agent)
        return decision.allowed, decision.matched_rule

    def crawl_delay(self, host: str, user_agent: str | None = None) -> Optional[float]:
        """取该主机的 Crawl-delay（秒）；没有则 None。"""

        host = (host or "").strip().lower()
        text, _ = self._load(host)
        return crawl_delay_for(parse_robots(text), user_agent or self.user_agent)


def _payload_for_result(result: RobotsFetchResult) -> str:
    """把抓取结果映射成缓存里存的「生效 robots 文本」。"""

    if result.outcome == OUTCOME_OK:
        return result.body
    if result.outcome in (OUTCOME_NOT_FOUND, OUTCOME_CLIENT_ERROR):
        # 无 robots.txt 或 4xx：该主机无限制。
        return ""
    if result.outcome == OUTCOME_RATE_LIMITED:
        return DENY_ALL_ROBOTS
    # 5xx / 网络错误：保守全部禁止。
    return DENY_ALL_ROBOTS


def host_of(url: str) -> str:
    """取 URL 的主机名（小写）。"""

    parts = urlsplit(url or "")
    return (parts.hostname or "").strip().lower()


_DEFAULT_POLICY: RobotsPolicy | None = None


def get_policy() -> RobotsPolicy:
    """进程级默认策略（首次调用时构造）。"""

    global _DEFAULT_POLICY
    if _DEFAULT_POLICY is None:
        _DEFAULT_POLICY = RobotsPolicy()
    return _DEFAULT_POLICY


def get_crawl_allowed(url: str, user_agent: str | None = None) -> tuple[bool, Optional[Rule]]:
    """模块级便捷入口。"""

    return get_policy().get_crawl_allowed(url, user_agent)
