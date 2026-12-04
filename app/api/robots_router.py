"""FastAPI 路由：把 robots 判定暴露成内部接口，供情报简报模块复用。

接口说明：

* ``GET /api/robots/check?url=...`` → 该 URL 是否允许抓取；
* ``GET /api/robots/crawl-delay?host=...`` → 该主机的 Crawl-delay。

依赖注入点：``get_policy`` 可以在测试里替换成离线桩（不连网）。
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from ..robots.policy import RobotsPolicy, get_policy

__all__ = ["router"]

router = APIRouter(prefix="/api/robots", tags=["robots"])


def get_policy_dependency() -> RobotsPolicy:
    return get_policy()


@router.get("/check")
def check_url(
    url: str = Query(..., description="待判定的完整 URL"),
    user_agent: Optional[str] = Query(None, description="抓取器 UA 名，默认取环境变量"),
    policy: RobotsPolicy = Depends(get_policy_dependency),
) -> dict:
    """判定 URL 是否允许抓取。"""

    if not url:
        raise HTTPException(status_code=400, detail="url is required")
    decision = policy.is_allowed(url, user_agent)
    return decision.to_dict()


@router.get("/crawl-delay")
def crawl_delay(
    host: str = Query(..., description="主机名"),
    user_agent: Optional[str] = Query(None),
    policy: RobotsPolicy = Depends(get_policy_dependency),
) -> dict:
    """取主机的 Crawl-delay（秒）。"""

    if not host:
        raise HTTPException(status_code=400, detail="host is required")
    delay = policy.crawl_delay(host, user_agent)
    return {"host": host, "crawl_delay": delay}
