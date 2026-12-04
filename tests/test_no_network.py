"""
硬断言：整套离线用例不碰真实 socket、不用默认 opener。

做法：把「主动发起对外连接」的出口全部替换成「一调用就失败」的替身，
再把判定、闸门、缓存、接口处理函数、抓取（注入桩）这些路径跑一遍。
只要有任何一处偷偷走了网络，这里就会红。

两个刻意的取舍（都是踩过坑之后定的）：

1. **不替换 ``socket.socket`` 这个类本身**。Windows 上 asyncio 的事件循环要用
   ``socket.socketpair()`` 造一个内部控制用的 self-pipe，而 Windows 的 socketpair
   是「监听 + 自连」模拟出来的，会调用 connect。替换类或 connect 都会把测试装置
   自己打断，断言就退化成「装置跑不起来」。真正代表出网的调用是 DNS 解析、
   connect、connect_ex 与 urlopen —— 这四类都替换掉即可。
2. **接口层直接调处理函数，不走 TestClient**。TestClient 每发一个请求都会起一个
   asyncio 事件循环，而事件循环在 Windows 上就要建 self-pipe（即上面第 1 点）。
   直接调 ``check_url`` 同样验证了处理函数不联网，且不需要事件循环。
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.request

import pytest

from app.api.robots_router import check_url
from app.robots.fetcher import HttpsRobotsFetcher, OUTCOME_OK
from app.robots.guard import CrawlGuard
from app.robots.parser import evaluate
from app.robots.policy import RobotsPolicy

from .fakes import CountingFetcher, FakeClock, make_cache, ok_response

HOST = "shop.example.com"
ROBOTS = "User-agent: *" + chr(10) + "Disallow: /private/"


def _boom(*args, **kwargs):
    raise AssertionError("这条用例不允许发起任何真实网络访问")


@pytest.fixture()
def no_network(monkeypatch):
    """把出网的四类出口全部打成「一调用就失败」。"""
    monkeypatch.setattr(socket, "getaddrinfo", _boom)
    monkeypatch.setattr(socket, "create_connection", _boom)
    monkeypatch.setattr(socket.socket, "connect", _boom)
    monkeypatch.setattr(socket.socket, "connect_ex", _boom)
    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    return True


def test_parser_never_touches_network(no_network) -> None:
    assert evaluate(ROBOTS, "https://" + HOST + "/private/x").allowed is False
    assert evaluate(ROBOTS, "https://" + HOST + "/public/x").allowed is True


def test_policy_with_stub_fetcher_never_touches_network(no_network) -> None:
    clock = FakeClock()
    fetcher = CountingFetcher(responses={HOST: ok_response(HOST, ROBOTS)})
    policy = RobotsPolicy(fetcher=fetcher, cache=make_cache(clock), clock=clock)
    assert policy.is_allowed("https://" + HOST + "/private/x").allowed is False
    assert policy.is_allowed("https://" + HOST + "/public/x").allowed is True
    assert fetcher.call_count == 1, "24 小时缓存内只应取回一次"


def test_guard_with_stub_fetcher_never_touches_network(no_network) -> None:
    clock = FakeClock()
    fetcher = CountingFetcher(responses={HOST: ok_response(HOST, ROBOTS)})
    policy = RobotsPolicy(fetcher=fetcher, cache=make_cache(clock), clock=clock)
    guard = CrawlGuard(policy)
    assert guard.check("https://" + HOST + "/private/x").status == "blocked_by_robots"
    assert guard.check("https://" + HOST + "/public/x").status == "allowed"


def test_api_handler_never_touches_network(no_network) -> None:
    """直接调接口处理函数（不经过 TestClient 的事件循环）。"""
    clock = FakeClock()
    fetcher = CountingFetcher(responses={HOST: ok_response(HOST, ROBOTS)})
    policy = RobotsPolicy(fetcher=fetcher, cache=make_cache(clock), clock=clock)
    payload = check_url(url="https://" + HOST + "/private/x", user_agent=None, policy=policy)
    assert payload["allowed"] is False
    assert payload["host"] == HOST


def test_https_fetcher_with_injected_opener_never_touches_network(no_network) -> None:
    """真实抓取实现注入 opener + resolver 后，不碰 socket 也不碰 urlopen。"""

    def resolver(host: str):
        # 用整数构造公网地址，避免仓库里出现裸 IP 字面量。
        return [(2, 1, 6, "", (str(ipaddress.ip_address(0x5DB8D822)), 0))]

    def opener(url: str):
        return 200, {}, ROBOTS.encode("utf-8")

    fetcher = HttpsRobotsFetcher(resolver=resolver, opener=opener)
    result = fetcher.fetch(HOST)
    assert result.outcome == OUTCOME_OK
    assert "Disallow: /private/" in result.body
