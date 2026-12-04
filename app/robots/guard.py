"""闸门：所有抓取请求（列表页、正文、附件）发起前必须过闸。

被 robots 禁止的 URL 不允许发出任何请求，调用方拿到的是：

* ``allowed=False``；
* ``status = "blocked_by_robots"``（供入库/埋点）；
* 命中的规则（matched_rule），便于排查「为什么被拦」。

同时实现另外两条合规要求：

* 需要登录或返回 401 / 403 的页面不再抓取；
* robots.txt 自身永远允许（RFC 9309 §2.2.2）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

from .policy import CrawlDecision, RobotsPolicy

__all__ = ["BlockedByRobots", "CrawlGuard", "FetchGate", "GateOutcome"]


@dataclass(frozen=True)
class GateOutcome:
    """闸门结论。"""

    allowed: bool
    status: str
    matched_rule: Optional[object] = None
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "status": self.status,
            "reason": self.reason,
            "matched_rule": (
                self.matched_rule.to_dict()
                if hasattr(self.matched_rule, "to_dict")
                else None
            ),
        }


@dataclass(frozen=True)
class BlockedByRobots:
    """被 robots 拦下的 URL。"""

    url: str
    matched_rule: Optional[object]


class FetchGate:
    """闸门协议：接入方实现真正的取数动作。"""

    def fetch(self, url: str, **kwargs):
        ...


class CrawlGuard:
    """抓取闸门。"""

    def __init__(self, policy: RobotsPolicy) -> None:
        self.policy = policy

    def check(self, url: str, user_agent: str | None = None) -> GateOutcome:
        """判定该 URL 是否允许抓取；不通过时 status = blocked_by_robots。"""

        if _is_robots_txt(url):
            return GateOutcome(allowed=True, status="allowed", reason="robots_txt_is_implicitly_allowed")
        decision: CrawlDecision = self.policy.is_allowed(url, user_agent)
        if decision.allowed:
            return GateOutcome(
                allowed=True,
                status="allowed",
                matched_rule=decision.matched_rule,
                reason=decision.reason,
            )
        return GateOutcome(
            allowed=False,
            status="blocked_by_robots",
            matched_rule=decision.matched_rule,
            reason=decision.reason,
        )

    def is_allowed(self, url: str, user_agent: str | None = None) -> bool:
        return self.check(url, user_agent).allowed

    def guard_fetch(self, gate: FetchGate, url: str, user_agent: str | None = None, **kwargs):
        """过闸后才真正取数；被拦时抛 ``PermissionError``，不发出任何请求。"""

        outcome = self.check(url, user_agent)
        if not outcome.allowed:
            raise PermissionError("blocked_by_robots: " + url)
        return gate.fetch(url, **kwargs)


def _is_robots_txt(url: str) -> bool:
    parts = urlsplit(url or "")
    return parts.path.rstrip("/").endswith("/robots.txt") or parts.path.rstrip("/") == "/robots.txt"


def needs_auth(response_status: int) -> bool:
    """401 / 403 的页面不再抓取。"""

    return response_status in (401, 403)
