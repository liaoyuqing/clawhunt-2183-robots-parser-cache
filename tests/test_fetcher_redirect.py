"""
重定向的逐跳 SSRF 校验（这是「公网域名 302 到内网」这条绕过路径的回归用例）。

所有用例都注入假 opener 与假 resolver，**不发起任何真实网络请求**。

防护要求：

* 不自动跟随 30x（自动跟随会跳过目标主机的校验）；
* 拿到 Location 后对目标主机重跑 is_public_host；
* 任一跳不合法 → UNREACHABLE 并写明是第几跳、什么原因；
* 跳数上限 MAX_REDIRECTS，超限同样 UNREACHABLE。
"""

from __future__ import annotations

import ipaddress

from app.robots.fetcher import (
    HttpsRobotsFetcher,
    MAX_REDIRECTS,
    OUTCOME_OK,
    OUTCOME_UNREACHABLE,
)

PUBLIC_V4 = str(ipaddress.ip_address(0x5DB8D822))
LOOPBACK_V4 = str(ipaddress.ip_address(0x7F000001))

ROBOTS_BODY = b"User-agent: *" + bytes([10]) + b"Disallow: /private/"


def _resolver(mapping):
    """按主机名返回预置地址；未登记的主机当作公网。"""

    def resolve(host: str):
        address = mapping.get(host, PUBLIC_V4)
        return [(2, 1, 6, "", (address, 0))]

    return resolve


class RedirectingOpener:
    """按 URL 返回预置响应，并记录每次被调用的 URL。"""

    def __init__(self, routes) -> None:
        self.routes = dict(routes)
        self.calls: list = []

    def __call__(self, url: str):
        self.calls.append(url)
        if url in self.routes:
            return self.routes[url]
        return 404, {}, b""


def test_redirect_to_loopback_host_is_rejected() -> None:
    """公网域名 302 到「解析为环回地址」的主机 → 拒绝，且不去取那个地址。"""
    opener = RedirectingOpener({
        "https://shop.example.com/robots.txt": (
            302,
            {"Location": "https://internal.example.com/robots.txt"},
            b"",
        ),
    })
    resolver = _resolver({"internal.example.com": LOOPBACK_V4})
    fetcher = HttpsRobotsFetcher(resolver=resolver, opener=opener)
    result = fetcher.fetch("shop.example.com")
    assert result.outcome == OUTCOME_UNREACHABLE
    assert "redirect hop 1 rejected" in (result.error or "")
    assert result.redirects == 0
    # 第二跳从未被请求
    assert opener.calls == ["https://shop.example.com/robots.txt"]


def test_redirect_to_literal_loopback_ip_is_rejected() -> None:
    """Location 直接写环回 IP 字面量 → 拒绝（IP 字面量一律不放行）。"""
    opener = RedirectingOpener({
        "https://shop.example.com/robots.txt": (
            302,
            {"Location": "https://" + LOOPBACK_V4 + "/robots.txt"},
            b"",
        ),
    })
    fetcher = HttpsRobotsFetcher(resolver=_resolver({}), opener=opener)
    result = fetcher.fetch("shop.example.com")
    assert result.outcome == OUTCOME_UNREACHABLE
    assert "ip literal host is not allowed" in (result.error or "")


def test_redirect_to_another_public_host_is_followed() -> None:
    """跳到另一个公网主机 → 放行并取到正文。"""
    opener = RedirectingOpener({
        "https://shop.example.com/robots.txt": (
            301,
            {"Location": "https://cdn.example.com/robots.txt"},
            b"",
        ),
        "https://cdn.example.com/robots.txt": (200, {}, ROBOTS_BODY),
    })
    fetcher = HttpsRobotsFetcher(resolver=_resolver({}), opener=opener)
    result = fetcher.fetch("shop.example.com")
    assert result.outcome == OUTCOME_OK
    assert result.redirects == 1
    assert "Disallow: /private/" in result.body
    assert opener.calls == [
        "https://shop.example.com/robots.txt",
        "https://cdn.example.com/robots.txt",
    ]


def test_redirect_chain_exceeding_limit_is_rejected() -> None:
    """每一跳都是合法公网，但超过跳数上限 → 拒绝。"""
    routes = {}
    hops_total = MAX_REDIRECTS + 2
    for index in range(hops_total):
        routes["https://hop" + str(index) + ".example.com/robots.txt"] = (
            302,
            {"Location": "https://hop" + str(index + 1) + ".example.com/robots.txt"},
            b"",
        )
    opener = RedirectingOpener(routes)
    fetcher = HttpsRobotsFetcher(resolver=_resolver({}), opener=opener)
    result = fetcher.fetch("hop0.example.com")
    assert result.outcome == OUTCOME_UNREACHABLE
    assert "redirect limit exceeded" in (result.error or "")
    # 跟随了 MAX_REDIRECTS 跳，没有继续追下去
    assert result.redirects == MAX_REDIRECTS
    assert len(opener.calls) == MAX_REDIRECTS + 1


def test_redirect_without_location_is_rejected() -> None:
    opener = RedirectingOpener({
        "https://shop.example.com/robots.txt": (302, {}, b""),
    })
    fetcher = HttpsRobotsFetcher(resolver=_resolver({}), opener=opener)
    result = fetcher.fetch("shop.example.com")
    assert result.outcome == OUTCOME_UNREACHABLE
    assert "redirect without Location" in (result.error or "")


def test_redirect_to_plain_http_is_rejected() -> None:
    """降级到 http 的重定向也拒绝（本模块只允许 https）。"""
    opener = RedirectingOpener({
        "https://shop.example.com/robots.txt": (
            302,
            {"Location": "http://shop.example.com/robots.txt"},
            b"",
        ),
    })
    fetcher = HttpsRobotsFetcher(resolver=_resolver({}), opener=opener)
    result = fetcher.fetch("shop.example.com")
    assert result.outcome == OUTCOME_UNREACHABLE
    assert "is not https" in (result.error or "")


def test_entry_host_is_still_checked_before_any_request() -> None:
    """入口主机不合法时，opener 一次都不被调用。"""
    opener = RedirectingOpener({})
    resolver = _resolver({"evil.example.com": LOOPBACK_V4})
    fetcher = HttpsRobotsFetcher(resolver=resolver, opener=opener)
    result = fetcher.fetch("evil.example.com")
    assert result.outcome == OUTCOME_UNREACHABLE
    assert opener.calls == []


def test_default_opener_really_does_not_follow_redirects() -> None:
    """直接检查默认 opener 的重定向处理器：它必须拒绝处理 30x，

    这样 urllib 才会把 30x 变成 HTTPError 交给 fetch 逐跳校验。
    只看 fetch 的循环是不够的 —— 如果哪天有人把 opener 换回 urllib 默认值，
    自动跟随会悄悄回来，这条用例就是那个回归护栏。
    """
    import urllib.request

    from app.robots.fetcher import _build_no_redirect_opener

    opener = _build_no_redirect_opener()
    handlers = [
        handler
        for handler in opener.handlers
        if isinstance(handler, urllib.request.HTTPRedirectHandler)
    ]
    assert handlers, "必须挂一个自定义的重定向处理器"
    handler = handlers[0]
    # redirect_request 返回 None = 不处理该重定向
    assert handler.redirect_request(None, None, 302, "Found", {}, "https://x.example.com/") is None
    assert handler.redirect_request(None, None, 301, "Moved", {}, "https://x.example.com/") is None
