"""
AC4：缓存 24 小时内重复判定不再发起网络请求。

用计数型 fetcher 桩 + 可推进的假时钟证明：

* 第一次判定取回一次 robots.txt；
* 24 小时内（哪怕换了路径、换了 UA）再次判定，fetcher 的 calls 仍然是 1 ——
  即一次网络请求都没再发；
* 超过 24 小时后缓存过期，会重新取回（calls 变成 2）；
* 缓存键是 host：同一主机的不同路径共用一份缓存；不同主机各自一份。
"""

from __future__ import annotations

from app.robots.policy import RobotsPolicy

from .fakes import CountingFetcher, FakeClock, make_cache, ok_response

HOST = "shop.example.com"
OTHER_HOST = "other.example.com"

ROBOTS = "User-agent: *" + chr(10) + "Disallow: /private/"


def _build() -> tuple:
    clock = FakeClock()
    fetcher = CountingFetcher(
        responses={
            HOST: ok_response(HOST, ROBOTS),
            OTHER_HOST: ok_response(OTHER_HOST, ROBOTS),
        },
    )
    policy = RobotsPolicy(fetcher=fetcher, cache=make_cache(clock), clock=clock)
    return policy, fetcher, clock


def test_ac4_second_decision_within_24h_issues_no_new_request() -> None:
    """AC4：24 小时内重复判定不再发起网络请求。"""
    policy, fetcher, clock = _build()

    first = policy.is_allowed("https://" + HOST + "/private/secret")
    assert first.allowed is False
    assert fetcher.call_count == 1

    # 第二次判定：不同路径、同一主机
    second = policy.is_allowed("https://" + HOST + "/public/page")
    assert second.allowed is True
    # 关键断言：一次网络请求都没再发
    assert fetcher.call_count == 1, "缓存命中时不应再次请求 robots.txt"
    assert second.from_cache is True


def test_ac4_repeated_decisions_within_24h_never_call_fetcher() -> None:
    """AC4：连续多次判定（含不同 UA）始终只有一次取回。"""
    policy, fetcher, clock = _build()

    policy.is_allowed("https://" + HOST + "/one")
    for index in range(20):
        policy.is_allowed("https://" + HOST + "/path/" + str(index))
    policy.is_allowed("https://" + HOST + "/x", user_agent="OtherBot")
    assert fetcher.call_count == 1


def test_ac4_cache_survives_23h59m() -> None:
    """边界：23 小时 59 分后仍在 TTL 内。"""
    policy, fetcher, clock = _build()
    policy.is_allowed("https://" + HOST + "/one")
    clock.advance(23 * 3600 + 59 * 60)
    policy.is_allowed("https://" + HOST + "/two")
    assert fetcher.call_count == 1


def test_ac4_cache_expires_after_24h_and_refetches() -> None:
    """边界：满 24 小时后缓存过期，重新取回。"""
    policy, fetcher, clock = _build()
    policy.is_allowed("https://" + HOST + "/one")
    assert fetcher.call_count == 1
    clock.advance(24 * 3600 + 1)
    policy.is_allowed("https://" + HOST + "/two")
    assert fetcher.call_count == 2, "超过 24 小时应重新取回 robots.txt"


def test_cache_key_is_host_so_paths_share_one_entry() -> None:
    """缓存键 = host：同一主机不同路径共用一份缓存。"""
    policy, fetcher, clock = _build()
    policy.is_allowed("https://" + HOST + "/a")
    policy.is_allowed("https://" + HOST + "/b")
    policy.is_allowed("https://" + HOST + "/c")
    assert fetcher.call_count == 1


def test_different_hosts_are_cached_separately() -> None:
    """不同主机各自一份缓存。"""
    policy, fetcher, clock = _build()
    policy.is_allowed("https://" + HOST + "/a")
    policy.is_allowed("https://" + OTHER_HOST + "/a")
    assert fetcher.call_count == 2
    assert sorted(fetcher.calls) == sorted([HOST, OTHER_HOST])


def test_error_state_uses_shorter_retry_ttl() -> None:
    """错误态用 1 小时重试 TTL（不是 24 小时）。"""
    clock = FakeClock()
    from app.robots.fetcher import OUTCOME_SERVER_ERROR
    from .fakes import status_response

    fetcher = CountingFetcher(
        responses={HOST: status_response(HOST, 503, OUTCOME_SERVER_ERROR)},
    )
    policy = RobotsPolicy(fetcher=fetcher, cache=make_cache(clock), clock=clock)
    policy.is_allowed("https://" + HOST + "/a")
    assert fetcher.call_count == 1
    clock.advance(3600 + 1)
    policy.is_allowed("https://" + HOST + "/a")
    assert fetcher.call_count == 2, "错误态 1 小时后应重试"
