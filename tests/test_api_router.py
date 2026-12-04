"""
接口层：判定结果通过 HTTP 暴露，且依赖可替换为离线桩（不连网）。
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api.robots_router import router
from app.main import create_app
from app.robots.policy import RobotsPolicy

from .fakes import CountingFetcher, FakeClock, make_cache, ok_response

HOST = "shop.example.com"
ROBOTS = "User-agent: *" + chr(10) + "Disallow: /private/"


def _app() -> tuple:
    clock = FakeClock()
    fetcher = CountingFetcher(responses={HOST: ok_response(HOST, ROBOTS)})
    policy = RobotsPolicy(fetcher=fetcher, cache=make_cache(clock), clock=clock)
    application = create_app()
    application.dependency_overrides[
        __import__("app.api.robots_router", fromlist=["x"]).get_policy_dependency
    ] = lambda: policy
    return TestClient(application), fetcher


def test_check_endpoint_allows_public_path() -> None:
    client, fetcher = _app()
    response = client.get("/api/robots/check", params={"url": "https://" + HOST + "/public/page"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["allowed"] is True
    assert payload["host"] == HOST


def test_check_endpoint_blocks_private_path() -> None:
    client, fetcher = _app()
    response = client.get("/api/robots/check", params={"url": "https://" + HOST + "/private/secret"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["allowed"] is False
    assert payload["matched_rule"]["directive"] == "Disallow"


def test_check_endpoint_requires_url() -> None:
    client, fetcher = _app()
    response = client.get("/api/robots/check")
    assert response.status_code == 422


def test_crawl_delay_endpoint() -> None:
    clock = FakeClock()
    robots = "User-agent: *" + chr(10) + "Crawl-delay: 7"
    fetcher = CountingFetcher(responses={HOST: ok_response(HOST, robots)})
    policy = RobotsPolicy(fetcher=fetcher, cache=make_cache(clock), clock=clock)
    application = create_app()
    import app.api.robots_router as router_module

    application.dependency_overrides[router_module.get_policy_dependency] = lambda: policy
    client = TestClient(application)
    response = client.get("/api/robots/crawl-delay", params={"host": HOST})
    assert response.status_code == 200
    assert response.json()["crawl_delay"] == 7.0


def test_healthz() -> None:
    client, fetcher = _app()
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
