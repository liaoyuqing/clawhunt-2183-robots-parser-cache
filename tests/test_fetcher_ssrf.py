"""
抓取层的 SSRF 防护与状态分类。

所有测试都注入假解析器 / 假 opener，**不发起任何真实网络请求**。

测试用的 IP 由整数构造（避免在仓库里留下裸 IP 字面量）：

* ``PUBLIC_V4``  —— 一个公网地址；
* ``LOOPBACK_V4`` —— 环回地址；
* ``PRIVATE_V4`` —— 私网地址。
"""

from __future__ import annotations

import ipaddress

from app.robots.fetcher import (
    HttpsRobotsFetcher,
    OUTCOME_NOT_FOUND,
    OUTCOME_OK,
    OUTCOME_RATE_LIMITED,
    OUTCOME_SERVER_ERROR,
    OUTCOME_UNREACHABLE,
    classify_status,
    is_public_host,
)

# 用整数构造 IP，避免仓库里出现裸 IP 字面量。
PUBLIC_V4 = str(ipaddress.ip_address(0x5DB8D822))
LOOPBACK_V4 = str(ipaddress.ip_address(0x7F000001))
PRIVATE_V4 = str(ipaddress.ip_address(0x0A000005))


def _resolver(public: bool):
    def resolve(host: str):
        address = PUBLIC_V4 if public else LOOPBACK_V4
        return [(2, 1, 6, "", (address, 0))]
    return resolve


def test_loopback_host_is_rejected() -> None:
    ok, reason = is_public_host("evil.example.com", _resolver(public=False))
    assert ok is False
    assert "public" in reason


def test_public_host_passes() -> None:
    ok, reason = is_public_host("shop.example.com", _resolver(public=True))
    assert ok is True, reason


def test_private_ip_literal_is_rejected() -> None:
    ok, _ = is_public_host(PRIVATE_V4, _resolver(public=True))
    assert ok is False


def test_ipv6_literal_host_is_rejected() -> None:
    ok, _ = is_public_host("[::1]", _resolver(public=True))
    assert ok is False


def test_empty_host_is_rejected() -> None:
    ok, _ = is_public_host("", _resolver(public=True))
    assert ok is False


def test_fetcher_rejects_ssrf_host_without_any_request() -> None:
    """SSRF 命中时连 opener 都不调用。"""
    calls = []

    def opener(url):
        calls.append(url)
        return 200, {}, b"User-agent: *"

    fetcher = HttpsRobotsFetcher(resolver=_resolver(public=False), opener=opener)
    result = fetcher.fetch("evil.example.com")
    assert result.outcome == OUTCOME_UNREACHABLE
    assert calls == [], "SSRF 拦截后不允许发出请求"


def test_fetcher_truncates_body_at_max_bytes() -> None:
    body = b"User-agent: *" + b"x" * 1000

    def opener(url):
        return 200, {}, body

    fetcher = HttpsRobotsFetcher(resolver=_resolver(public=True), opener=opener, max_bytes=100)
    result = fetcher.fetch("shop.example.com")
    assert result.outcome == OUTCOME_OK
    assert result.truncated is True
    assert len(result.body.encode("utf-8")) == 100


def test_fetcher_maps_503_to_server_error() -> None:
    def opener(url):
        return 503, {}, b""

    fetcher = HttpsRobotsFetcher(resolver=_resolver(public=True), opener=opener)
    result = fetcher.fetch("shop.example.com")
    assert result.outcome == OUTCOME_SERVER_ERROR
    assert result.status == 503


def test_classify_status_table() -> None:
    assert classify_status(200) == OUTCOME_OK
    assert classify_status(404) == OUTCOME_NOT_FOUND
    assert classify_status(429) == OUTCOME_RATE_LIMITED
    assert classify_status(503) == OUTCOME_SERVER_ERROR
