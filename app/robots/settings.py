"""运行参数：全部从环境变量读取，代码里不出现任何密钥。"""

from __future__ import annotations

import os
from dataclasses import dataclass

__all__ = ["RobotsSettings", "load_settings"]

DEFAULT_USER_AGENT_NAME = "MemberSpaceIntelBot"
DEFAULT_CACHE_TTL_SECONDS = 24 * 60 * 60
DEFAULT_ERROR_RETRY_SECONDS = 60 * 60
DEFAULT_MAX_BYTES = 500 * 1024
DEFAULT_FETCH_TIMEOUT_SECONDS = 10.0


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class RobotsSettings:
    """模块级配置。"""

    user_agent_name: str = DEFAULT_USER_AGENT_NAME
    cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS
    error_retry_seconds: int = DEFAULT_ERROR_RETRY_SECONDS
    max_bytes: int = DEFAULT_MAX_BYTES
    fetch_timeout_seconds: float = DEFAULT_FETCH_TIMEOUT_SECONDS
    database_url: str | None = None
    redis_url: str | None = None


def load_settings(env: dict[str, str] | None = None) -> RobotsSettings:
    """从环境变量装配配置（不读任何配置文件里的密钥）。"""
    source = os.environ if env is None else env

    def _get(name: str, default: str | None = None) -> str | None:
        raw = source.get(name)
        if raw is None:
            return default
        raw = raw.strip()
        return raw if raw else default

    def _get_int(name: str, default: int) -> int:
        raw = _get(name)
        if raw is None:
            return default
        try:
            return int(raw)
        except ValueError:
            return default

    def _get_float(name: str, default: float) -> float:
        raw = _get(name)
        if raw is None:
            return default
        try:
            return float(raw)
        except ValueError:
            return default

    return RobotsSettings(
        user_agent_name=_get("ROBOTS_USER_AGENT", DEFAULT_USER_AGENT_NAME) or DEFAULT_USER_AGENT_NAME,
        cache_ttl_seconds=_get_int("ROBOTS_CACHE_TTL_SECONDS", DEFAULT_CACHE_TTL_SECONDS),
        error_retry_seconds=_get_int("ROBOTS_ERROR_RETRY_SECONDS", DEFAULT_ERROR_RETRY_SECONDS),
        max_bytes=_get_int("ROBOTS_MAX_BYTES", DEFAULT_MAX_BYTES),
        fetch_timeout_seconds=_get_float("ROBOTS_FETCH_TIMEOUT_SECONDS", DEFAULT_FETCH_TIMEOUT_SECONDS),
        database_url=_get("DATABASE_URL"),
        redis_url=_get("REDIS_URL"),
    )
