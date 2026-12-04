"""数据库落地：``intel_robots_cache`` 表与基于它的缓存实现。

统一技术约定：业务表统一含 id(UUID) / org_id / site_id / created_at / created_by /
updated_at / deleted_at（软删除）；配置与密钥只从环境变量读取。

本模块用 SQLAlchemy 2 声明式写法，默认 SQLite（零外部依赖可离线复跑），
连接串从 ``DATABASE_URL`` 环境变量读取。

注意：判定链路的**默认**缓存实现是内存版 ``InMemoryRobotsCache``；
本模块是可选的持久化落点（跨进程共享 24 小时缓存时启用）。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .cache import CacheEntry

__all__ = [
    "Base",
    "IntelRobotsCacheRow",
    "SqlRobotsCache",
    "utcnow",
]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class IntelRobotsCacheRow(Base):
    """robots.txt 缓存表。"""

    __tablename__ = "intel_robots_cache"
    __table_args__ = (UniqueConstraint("org_id", "site_id", "host", name="uq_intel_robots_cache_host"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    org_id: Mapped[str] = mapped_column(String(36), nullable=False, default="")
    site_id: Mapped[str] = mapped_column(String(36), nullable=False, default="")
    host: Mapped[str] = mapped_column(String(255), nullable=False)
    http_status: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, default="ok")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    truncated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class SqlRobotsCache:
    """基于 ``intel_robots_cache`` 表的缓存实现（实现同一个 RobotsCache 协议）。"""

    def __init__(self, session_factory, org_id: str = "", site_id: str = "", clock=None) -> None:
        self.session_factory = session_factory
        self.org_id = org_id
        self.site_id = site_id
        self._clock = clock

    def now(self) -> float:
        if self._clock is not None:
            return self._clock()
        return utcnow().timestamp()

    def get(self, host: str) -> Optional[CacheEntry]:
        session = self.session_factory()
        try:
            row = (
                session.query(IntelRobotsCacheRow)
                .filter(
                    IntelRobotsCacheRow.org_id == self.org_id,
                    IntelRobotsCacheRow.site_id == self.site_id,
                    IntelRobotsCacheRow.host == host,
                    IntelRobotsCacheRow.deleted_at.is_(None),
                )
                .first()
            )
            if row is None:
                return None
            expires_at = _as_timestamp(row.expires_at)
            if expires_at <= self.now():
                row.deleted_at = utcnow()
                session.commit()
                return None
            return CacheEntry(
                host=row.host,
                payload=row.content,
                stored_at=_as_timestamp(row.fetched_at),
                expires_at=expires_at,
            )
        finally:
            session.close()

    def set(self, host: str, payload: str, ttl_seconds: int) -> CacheEntry:
        now = self.now()
        expires_at = now + ttl_seconds
        session = self.session_factory()
        try:
            row = (
                session.query(IntelRobotsCacheRow)
                .filter(
                    IntelRobotsCacheRow.org_id == self.org_id,
                    IntelRobotsCacheRow.site_id == self.site_id,
                    IntelRobotsCacheRow.host == host,
                )
                .first()
            )
            if row is None:
                row = IntelRobotsCacheRow(
                    org_id=self.org_id,
                    site_id=self.site_id,
                    host=host,
                    created_by="robots-module",
                )
                session.add(row)
            row.content = payload
            row.content_bytes = len(payload.encode("utf-8"))
            row.fetched_at = utcnow()
            row.expires_at = datetime.fromtimestamp(expires_at, tz=timezone.utc)
            row.updated_at = utcnow()
            row.deleted_at = None
            session.commit()
            return CacheEntry(host=host, payload=payload, stored_at=now, expires_at=expires_at)
        finally:
            session.close()

    def delete(self, host: str) -> None:
        session = self.session_factory()
        try:
            row = (
                session.query(IntelRobotsCacheRow)
                .filter(
                    IntelRobotsCacheRow.org_id == self.org_id,
                    IntelRobotsCacheRow.site_id == self.site_id,
                    IntelRobotsCacheRow.host == host,
                )
                .first()
            )
            if row is not None:
                row.deleted_at = utcnow()
                session.commit()
        finally:
            session.close()


def _as_timestamp(value) -> float:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()
    return float(value)
