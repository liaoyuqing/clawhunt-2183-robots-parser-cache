"""
持久化缓存：intel_robots_cache 表（SQLite，零外部依赖可离线复跑）。
"""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.robots.db import Base, IntelRobotsCacheRow, SqlRobotsCache

from .fakes import FakeClock


def _session_factory():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)


def test_sql_cache_round_trip() -> None:
    clock = FakeClock()
    cache = SqlRobotsCache(_session_factory(), org_id="org-1", site_id="site-1", clock=clock)
    cache.set("shop.example.com", "User-agent: *", 24 * 3600)
    entry = cache.get("shop.example.com")
    assert entry is not None
    assert entry.payload == "User-agent: *"


def test_sql_cache_expires_after_ttl() -> None:
    clock = FakeClock()
    cache = SqlRobotsCache(_session_factory(), org_id="org-1", site_id="site-1", clock=clock)
    cache.set("shop.example.com", "User-agent: *", 24 * 3600)
    clock.advance(24 * 3600 + 1)
    assert cache.get("shop.example.com") is None


def test_sql_cache_rows_have_common_columns() -> None:
    """业务表统一含 id / org_id / site_id / created_at / created_by / updated_at / deleted_at。"""
    columns = set(IntelRobotsCacheRow.__table__.columns.keys())
    for name in ("id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at"):
        assert name in columns, name


def test_sql_cache_isolates_org_and_site() -> None:
    clock = FakeClock()
    factory = _session_factory()
    a = SqlRobotsCache(factory, org_id="org-1", site_id="site-1", clock=clock)
    b = SqlRobotsCache(factory, org_id="org-2", site_id="site-1", clock=clock)
    a.set("shop.example.com", "A", 3600)
    assert b.get("shop.example.com") is None
