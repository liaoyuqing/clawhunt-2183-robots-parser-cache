"""
测试替身：假时钟、计数型 fetcher 桩、内存缓存。

这里的 fetcher 桩**不会**发起任何网络请求；``calls`` 记录被请求过的 host，
是「第二次判定没有再发网络请求」这条验收标准的直接证据。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.robots.cache import InMemoryRobotsCache
from app.robots.fetcher import (
    OUTCOME_CLIENT_ERROR,
    OUTCOME_NOT_FOUND,
    OUTCOME_OK,
    OUTCOME_RATE_LIMITED,
    OUTCOME_SERVER_ERROR,
    OUTCOME_UNREACHABLE,
    RobotsFetchResult,
)


class FakeClock:
    """可推进的假时钟（返回 epoch 秒）。"""

    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@dataclass
class CountingFetcher:
    """计数型 fetcher 桩：按 host 返回预置结果，并记录每次调用。"""

    responses: dict = field(default_factory=dict)
    default: RobotsFetchResult | None = None
    calls: list = field(default_factory=list)

    def fetch(self, host: str) -> RobotsFetchResult:
        self.calls.append(host)
        if host in self.responses:
            return self.responses[host]
        if self.default is not None:
            return self.default
        return RobotsFetchResult(host=host, status=404, outcome=OUTCOME_NOT_FOUND)

    @property
    def call_count(self) -> int:
        return len(self.calls)


def ok_response(host: str, body: str) -> RobotsFetchResult:
    return RobotsFetchResult(host=host, status=200, outcome=OUTCOME_OK, body=body)


def status_response(host: str, status: int, outcome: str) -> RobotsFetchResult:
    return RobotsFetchResult(host=host, status=status, outcome=outcome, error="http " + str(status))


def make_cache(clock=None) -> InMemoryRobotsCache:
    return InMemoryRobotsCache(clock=clock or FakeClock())
