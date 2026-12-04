"""
robots.txt 解析与判定（纯函数，全程不做 IO）。

判定口径（对照 RFC 9309，差异见 README「判定规则表」）：

* **分组**：连续的 ``User-agent`` 行属于同一组；组内已经出现规则之后再出现
  ``User-agent`` 行即开启新组。出现在任何 User-agent 行之前的规则按 RFC 的
  SHOULD 忽略（不属于任何组）。
* **匹配目标**：URL 的 path + query（fragment 不参与，因为 fragment 不会发给服务端）；
  只由未保留字符构成的百分号编码在比较前先还原（%41 → A）。
* **通配**：``*`` 匹配任意长度字符序列；规则末尾的 ``$`` 表示锚定到字符串结尾。
* **择一**：命中多条规则时取更具体的一条（去掉通配符后的字面字符数最多）；
  长度相同时 Allow 优先。
* **未命中**：任何规则都没命中 → 放行。
* **UA 选择**：默认 ``exact`` 模式（大小写不敏感完全相等），匹配不到时回落到
  ``*`` 组；``prefix`` / ``substring`` 模式可按需切换（见 ``select_groups``）。

本模块不做任何网络访问，也不读环境变量：传入文本与 URL，拿到结论。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Optional, Sequence
from urllib.parse import urlsplit

__all__ = [
    "DEFAULT_USER_AGENT",
    "Decision",
    "Group",
    "MATCH_EXACT",
    "MATCH_PREFIX",
    "MATCH_SUBSTRING",
    "RobotsRules",
    "Rule",
    "crawl_delay_for",
    "decide",
    "evaluate",
    "match_rule",
    "parse_robots",
    "select_groups",
    "url_target",
]

DEFAULT_USER_AGENT = "MemberSpaceIntelBot"

# UA 名匹配模式。
MATCH_EXACT = "exact"          # 大小写不敏感完全相等（默认）
MATCH_PREFIX = "prefix"        # robots 侧的 UA 名是抓取器 token 的前缀（RFC 9309 产品 token 语义）
MATCH_SUBSTRING = "substring"  # robots 侧的 UA 名出现在抓取器 token 里（urllib.robotparser 语义）

# RFC 3986 §2.3 未保留字符：它们的百分号编码在匹配前先还原（%41 -> A）。
_UNRESERVED = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
)
_PERCENT_RE = re.compile(r"%([0-9A-Fa-f]{2})")


def _decode_unreserved(text: str) -> str:
    """把只由未保留字符构成的百分号编码还原成原字符。"""

    def _repl(match) -> str:
        char = chr(int(match.group(1), 16))
        return char if char in _UNRESERVED else match.group(0)

    return _PERCENT_RE.sub(_repl, text)


def _compile_pattern(pattern: str):
    """把 robots 规则里的路径模式编译成正则（``*`` 通配，末尾 ``$`` 锚定）。"""

    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    chunks = [".*" if ch == "*" else re.escape(ch) for ch in body]
    expression = "".join(chunks)
    return re.compile("^" + expression + ("$" if anchored else ""))


def _specificity(body: str) -> int:
    """规则具体度：去掉 ``*`` 之后的字面字符数（``$`` 锚定符不计入）。"""

    return len(body.replace("*", ""))


@dataclass(frozen=True)
class Rule:
    """一条 Allow / Disallow 规则。"""

    agents: tuple
    pattern: str
    allow: bool
    anchored: bool
    length: int
    regex: object

    @property
    def directive(self) -> str:
        return "Allow" if self.allow else "Disallow"

    def matches(self, target: str) -> bool:
        return self.regex.match(target) is not None

    def to_dict(self) -> dict:
        return {
            "directive": self.directive,
            "pattern": self.pattern,
            "agents": list(self.agents),
            "length": self.length,
            "anchored": self.anchored,
        }


@dataclass(frozen=True)
class Group:
    """一个 User-agent 分组。"""

    agents: tuple
    rules: tuple
    crawl_delay: Optional[float] = None


@dataclass(frozen=True)
class RobotsRules:
    """解析后的 robots.txt。"""

    groups: tuple = ()
    sitemaps: tuple = ()


@dataclass(frozen=True)
class Decision:
    """判定结论。"""

    allowed: bool
    matched_rule: Optional[Rule]
    target: str
    reason: str

    def to_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "matched_rule": self.matched_rule.to_dict() if self.matched_rule else None,
        }


def parse_robots(text: str, max_bytes: Optional[int] = None) -> RobotsRules:
    """把 robots.txt 文本解析成规则结构（纯函数）。

    ``max_bytes`` 不为空时只解析前 N 个字节（本单口径：robots 文件超过 500KB
    只解析前 500KB）。
    """

    if max_bytes is not None and max_bytes >= 0:
        text = (text or "").encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore")

    groups = []
    agents = []
    rules = []
    sitemaps = []
    delay = None
    seen_rule = False

    def flush() -> None:
        nonlocal agents, rules, delay, seen_rule
        if agents:
            groups.append(
                Group(
                    agents=tuple(agents),
                    rules=tuple(replace(rule, agents=tuple(agents)) for rule in rules),
                    crawl_delay=delay,
                )
            )
        agents = []
        rules = []
        delay = None
        seen_rule = False

    for raw_line in (text or "").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            if seen_rule:
                flush()
            agents.append(value)
        elif key in ("allow", "disallow"):
            seen_rule = True
            if not value:
                # 空值规则不匹配任何路径，等价于「这条规则不存在」。
                continue
            pattern = _decode_unreserved(value)
            anchored = pattern.endswith("$")
            body = pattern[:-1] if anchored else pattern
            rules.append(
                Rule(
                    agents=(),
                    pattern=pattern,
                    allow=(key == "allow"),
                    anchored=anchored,
                    length=_specificity(body),
                    regex=_compile_pattern(pattern),
                )
            )
        elif key == "crawl-delay":
            try:
                delay = float(value)
            except ValueError:
                pass
        elif key == "sitemap":
            sitemaps.append(value)
        # 其它字段（Host / Crawl-timeout 等）一律忽略。

    flush()
    return RobotsRules(groups=tuple(groups), sitemaps=tuple(sitemaps))


def _agent_matches(group_agents: Sequence[str], token: str, mode: str) -> bool:
    for agent in group_agents:
        value = (agent or "").strip().lower()
        if not value or value == "*":
            continue
        if mode == MATCH_SUBSTRING:
            if value in token:
                return True
        elif mode == MATCH_PREFIX:
            if token.startswith(value):
                return True
        else:  # MATCH_EXACT
            if value == token:
                return True
    return False


def select_groups(rules: RobotsRules, user_agent: str, mode: str = MATCH_EXACT) -> tuple:
    """挑出与抓取器 UA 对应的分组。

    顺序（RFC 9309 §2.2.1）：

    1. 命中与抓取器 UA 匹配的组（多个组按 RFC 合并规则，等价于把规则摊平后一起比）；
    2. 没有则回落到 ``*`` 组；
    3. 两者都没有 → 无限制。

    ``mode`` 三选一：``exact``（默认）、``prefix``、``substring``。
    """

    token = (user_agent or "").strip().lower()
    matched = tuple(
        group
        for group in rules.groups
        if _agent_matches(group.agents, token, mode)
    )
    if matched:
        return matched
    return tuple(
        group for group in rules.groups if any((agent or "").strip() == "*" for agent in group.agents)
    )


def url_target(url: str) -> str:
    """把 URL 变成规则匹配目标：path + query（去掉 fragment，还原未保留字符编码）。"""

    parts = urlsplit(url or "")
    target = parts.path or "/"
    if parts.query:
        target = target + "?" + parts.query
    return _decode_unreserved(target)


def match_rule(groups: Sequence[Group], target: str) -> Optional[Rule]:
    """在候选分组里挑出最具体的一条规则；同长度时 Allow 优先。"""

    best = None
    for group in groups:
        for rule in group.rules:
            if not rule.matches(target):
                continue
            if best is None or rule.length > best.length:
                best = rule
            elif rule.length == best.length and rule.allow and not best.allow:
                best = rule
    return best


def decide(
    rules: RobotsRules,
    url: str,
    user_agent: str = DEFAULT_USER_AGENT,
    mode: str = MATCH_EXACT,
) -> Decision:
    """用已解析的规则判定某个 URL 是否允许抓取（纯函数）。"""

    target = url_target(url)
    rule = match_rule(select_groups(rules, user_agent, mode), target)
    if rule is None:
        return Decision(allowed=True, matched_rule=None, target=target, reason="no_matching_rule")
    return Decision(
        allowed=rule.allow,
        matched_rule=rule,
        target=target,
        reason="rule_matched",
    )


def evaluate(
    robots_text: str,
    url: str,
    user_agent: str = DEFAULT_USER_AGENT,
    mode: str = MATCH_EXACT,
) -> Decision:
    """一步到位：robots 文本 + URL → 结论（纯函数，不连网）。"""

    return decide(parse_robots(robots_text), url, user_agent, mode)


def crawl_delay_for(rules: RobotsRules, user_agent: str = DEFAULT_USER_AGENT, mode: str = MATCH_EXACT) -> Optional[float]:
    """取抓取器对应分组里的 Crawl-delay（秒）；没有则返回 None。"""

    delays = [
        group.crawl_delay
        for group in select_groups(rules, user_agent, mode)
        if group.crawl_delay is not None
    ]
    return max(delays) if delays else None
