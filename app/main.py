"""FastAPI 应用入口。

本模块只把 robots 判定接口挂出来，方便在本地验证；
真正的业务集成点见 README「对接点」一节。
"""

from __future__ import annotations

from fastapi import FastAPI

from .api.robots_router import router as robots_router

__all__ = ["app", "create_app"]


def create_app() -> FastAPI:
    application = FastAPI(
        title="MemberSpace robots compliance module",
        version="1.0.0",
        description="robots.txt 规则解析、缓存与可抓取判定",
    )
    application.include_router(robots_router)

    @application.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    return application


app = create_app()
