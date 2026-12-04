"""
robots.txt 解析、缓存与可抓取判定。

分层：

* ``parser``  —— 纯函数：robots 文本 + URL → allow/deny 结论，不做任何 IO；
* ``fetcher`` —— 抓取层：按 host 取回 robots.txt（协议 + 离线桩 + 真实实现）；
* ``cache``   —— 缓存层：键 = host，24 小时 TTL，可注入时钟；
* ``policy``  —— 判定层：``is_allowed`` / ``get_crawl_allowed`` / ``crawl_delay``；
* ``guard``   —— 闸门：所有抓取请求发起前必须过闸，被禁止的 URL 记录状态。
"""

from .cache import CacheEntry, InMemoryRobotsCache, RedisRobotsCache, RobotsCache
from .fetcher import (
    MAX_REDIRECTS,
    HttpsRobotsFetcher,
    RobotsFetchResult,
    RobotsFetcher,
    StaticRobotsFetcher,
)
from .guard import CrawlGuard, FetchGate, GateOutcome
from .parser import (
    DEFAULT_USER_AGENT,
    Decision,
    Group,
    RobotsRules,
    Rule,
    crawl_delay_for,
    decide,
    evaluate,
    parse_robots,
    select_groups,
)
from .policy import CrawlDecision, RobotsPolicy, get_crawl_allowed, get_policy

__all__ = [
    "CacheEntry",
    "CrawlDecision",
    "CrawlGuard",
    "DEFAULT_USER_AGENT",
    "Decision",
    "FetchGate",
    "GateOutcome",
    "Group",
    "HttpsRobotsFetcher",
    "MAX_REDIRECTS",
    "InMemoryRobotsCache",
    "RedisRobotsCache",
    "RobotsCache",
    "RobotsFetchResult",
    "RobotsFetcher",
    "RobotsPolicy",
    "RobotsRules",
    "Rule",
    "StaticRobotsFetcher",
    "crawl_delay_for",
    "decide",
    "evaluate",
    "get_crawl_allowed",
    "get_policy",
    "parse_robots",
    "select_groups",
]
