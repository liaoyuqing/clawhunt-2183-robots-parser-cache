"""
闸门：被 robots 禁止的 URL 不得发起任何抓取请求。
"""

from __future__ import annotations

import pytest

from app.robots.guard import CrawlGuard, needs_auth
from app.robots.policy import RobotsPolicy

from .fakes import CountingFetcher, FakeClock, make_cache, ok_response

HOST = "shop.example.com"
ROBOTS = "User-agent: *" + chr(10) + "Disallow: /private/"


class RecordingGate:
    """记录真正发起的取数动作。"""

    def __init__(self) -> None:
        self.fetched: list = []

    def fetch(self, url: str, **kwargs):
        self.fetched.append(url)
        return {"url": url}


def _guard():
    clock = FakeClock()
    fetcher = CountingFetcher(responses={HOST: ok_response(HOST, ROBOTS)})
    policy = RobotsPolicy(fetcher=fetcher, cache=make_cache(clock), clock=clock)
    return CrawlGuard(policy), fetcher


def test_blocked_url_records_status_blocked_by_robots() -> None:
    guard, _ = _guard()
    outcome = guard.check("https://" + HOST + "/private/secret")
    assert outcome.allowed is False
    assert outcome.status == "blocked_by_robots"
    assert outcome.matched_rule is not None
    assert outcome.matched_rule.directive == "Disallow"


def test_allowed_url_records_status_allowed() -> None:
    guard, _ = _guard()
    outcome = guard.check("https://" + HOST + "/public/page")
    assert outcome.allowed is True
    assert outcome.status == "allowed"


def test_guard_fetch_does_not_call_gate_for_blocked_url() -> None:
    """被拦的 URL 一次请求都不发。"""
    guard, _ = _guard()
    gate = RecordingGate()
    with pytest.raises(PermissionError):
        guard.guard_fetch(gate, "https://" + HOST + "/private/secret")
    assert gate.fetched == [], "被 robots 拦住时不允许发出任何请求"


def test_guard_fetch_calls_gate_for_allowed_url() -> None:
    guard, _ = _guard()
    gate = RecordingGate()
    result = guard.guard_fetch(gate, "https://" + HOST + "/public/page")
    assert gate.fetched == ["https://" + HOST + "/public/page"]
    assert result["url"].endswith("/public/page")


def test_robots_txt_itself_is_implicitly_allowed() -> None:
    """RFC 9309：/robots.txt 永远允许。"""
    guard, _ = _guard()
    outcome = guard.check("https://" + HOST + "/robots.txt")
    assert outcome.allowed is True


@pytest.mark.parametrize("status", [401, 403])
def test_401_and_403_pages_are_not_fetched(status: int) -> None:
    """需要登录或返回 401/403 的页面不再抓取。"""
    assert needs_auth(status) is True


@pytest.mark.parametrize("status", [200, 204, 301, 404, 429, 500])
def test_other_status_codes_are_not_treated_as_auth_required(status: int) -> None:
    assert needs_auth(status) is False
