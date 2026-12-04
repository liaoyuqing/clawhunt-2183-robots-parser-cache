"""
AC2 / AC3：robots.txt 取回失败时的主机级判定。

* 503 → 该主机所有 URL 判定为禁止；
* 404 → 判定为允许；
* 其它 5xx / 超时 / 网络错误 → 保守按禁止（README 已写明是本单口径）；
* 429 → 退避，期间保守按禁止；
* 4xx（429 除外）→ 无限制。
"""

from __future__ import annotations

import pytest

from app.robots.fetcher import (
    OUTCOME_CLIENT_ERROR,
    OUTCOME_RATE_LIMITED,
    OUTCOME_SERVER_ERROR,
    OUTCOME_UNREACHABLE,
)
from app.robots.policy import RobotsPolicy

from .fakes import CountingFetcher, FakeClock, make_cache, status_response

HOST = "shop.example.com"


def _policy(fetcher: CountingFetcher) -> RobotsPolicy:
    clock = FakeClock()
    return RobotsPolicy(fetcher=fetcher, cache=make_cache(clock), clock=clock)


@pytest.mark.parametrize(
    "path",
    ["/", "/index.html", "/a/b/c", "/search?q=1", "/very/deep/path/without/robots.txt"],
)
def test_ac2_robots_503_denies_every_url_on_that_host(path: str) -> None:
    """AC2：robots 返回 503 → 该主机所有 URL 判定为禁止。"""
    fetcher = CountingFetcher(
        responses={HOST: status_response(HOST, 503, OUTCOME_SERVER_ERROR)},
    )
    policy = _policy(fetcher)
    allowed, rule = policy.get_crawl_allowed("https://" + HOST + path)
    assert allowed is False, ("503 时该主机应全部禁止，实际路径 " + path)
    assert rule is not None
    assert rule.directive == "Disallow"
    assert rule.pattern == "/"


def test_ac2_503_denies_whole_host_not_only_robots_paths() -> None:
    """AC2：503 是主机级结论，不是按路径匹配。"""
    fetcher = CountingFetcher(
        responses={HOST: status_response(HOST, 503, OUTCOME_SERVER_ERROR)},
    )
    policy = _policy(fetcher)
    urls = [
        "https://" + HOST + "/",
        "https://" + HOST + "/public/page",
        "https://" + HOST + "/private/secret",
    ]
    results = [policy.is_allowed(url).allowed for url in urls]
    assert results == [False, False, False]
    assert fetcher.call_count == 1, "同一主机只应取回一次 robots.txt"


@pytest.mark.parametrize(
    "path",
    ["/", "/index.html", "/a/b/c", "/search?q=1"],
)
def test_ac3_robots_404_allows_every_url(path: str) -> None:
    """AC3：robots 返回 404 → 判定为允许。"""
    fetcher = CountingFetcher(
        responses={HOST: status_response(HOST, 404, "not_found")},
    )
    policy = _policy(fetcher)
    allowed, rule = policy.get_crawl_allowed("https://" + HOST + path)
    assert allowed is True, ("404 时该主机应全部允许，实际路径 " + path)
    assert rule is None


def test_ac3_404_is_host_wide_not_path_wide() -> None:
    """AC3：404 是主机级结论。"""
    fetcher = CountingFetcher(
        responses={HOST: status_response(HOST, 404, "not_found")},
    )
    policy = _policy(fetcher)
    urls = [
        "https://" + HOST + "/",
        "https://" + HOST + "/private/secret",
        "https://" + HOST + "/admin/panel",
    ]
    results = [policy.is_allowed(url).allowed for url in urls]
    assert results == [True, True, True]


@pytest.mark.parametrize(
    "status,outcome",
    [
        (500, OUTCOME_SERVER_ERROR),
        (502, OUTCOME_SERVER_ERROR),
        (503, OUTCOME_SERVER_ERROR),
        (504, OUTCOME_SERVER_ERROR),
    ],
)
def test_other_5xx_is_denied_conservatively(status: int, outcome: str) -> None:
    """其它 5xx 与 503 同口径：保守按禁止（README 已写明）。"""
    fetcher = CountingFetcher(
        responses={HOST: status_response(HOST, status, outcome)},
    )
    policy = _policy(fetcher)
    allowed, _ = policy.get_crawl_allowed("https://" + HOST + "/any")
    assert allowed is False


def test_network_error_is_denied_conservatively() -> None:
    """网络错误 / 超时 → 保守按禁止。"""
    fetcher = CountingFetcher(
        responses={HOST: status_response(HOST, 0, OUTCOME_UNREACHABLE)},
    )
    policy = _policy(fetcher)
    allowed, _ = policy.get_crawl_allowed("https://" + HOST + "/any")
    assert allowed is False


def test_rate_limited_is_denied_until_backoff() -> None:
    """429 → 退避，期间保守按禁止。"""
    fetcher = CountingFetcher(
        responses={HOST: status_response(HOST, 429, OUTCOME_RATE_LIMITED)},
    )
    policy = _policy(fetcher)
    allowed, _ = policy.get_crawl_allowed("https://" + HOST + "/any")
    assert allowed is False


def test_client_error_other_than_429_is_treated_as_no_restriction() -> None:
    """4xx（429 除外）→ 无限制。"""
    fetcher = CountingFetcher(
        responses={HOST: status_response(HOST, 403, OUTCOME_CLIENT_ERROR)},
    )
    policy = _policy(fetcher)
    allowed, _ = policy.get_crawl_allowed("https://" + HOST + "/any")
    assert allowed is True
