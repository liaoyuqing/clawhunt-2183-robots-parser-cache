"""
反向对照：故意写错的判定器必须被断言抓住。

目的是证明这些测试**真的能变红**，而不是「怎么写都过」。
做法：实现三个有缺陷的判定器（第一命中即返回 / 忽略 $ 锚定 / 不做最长匹配），
然后用同一批断言检查它们会被抓住。
"""

from __future__ import annotations

from app.robots.parser import evaluate, parse_robots


def _first_match_wins(robots_text: str, url: str) -> bool:
    """有缺陷的判定器：命中第一条就返回，不比最长匹配。"""
    rules = parse_robots(robots_text)
    from app.robots.parser import select_groups, url_target

    target = url_target(url)
    for group in select_groups(rules, "MemberSpaceIntelBot"):
        for rule in group.rules:
            if rule.matches(target):
                return rule.allow
    return True


def _ignore_anchor(robots_text: str, url: str) -> bool:
    """有缺陷的判定器：忽略 $ 锚定。"""
    from app.robots.parser import select_groups, url_target

    rules = parse_robots(robots_text)
    target = url_target(url)
    for group in select_groups(rules, "MemberSpaceIntelBot"):
        for rule in group.rules:
            plain = rule.pattern[:-1] if rule.anchored else rule.pattern
            if plain and target.startswith(plain):
                return rule.allow
    return True


def _ignore_user_agent_group(robots_text: str, url: str) -> bool:
    """有缺陷的判定器：不区分 User-agent 分组，一律用 * 组。"""
    from app.robots.parser import select_groups, url_target

    rules = parse_robots(robots_text)
    target = url_target(url)
    groups = tuple(group for group in rules.groups if any(a.strip() == "*" for a in group.agents))
    for group in groups:
        for rule in group.rules:
            if rule.matches(target):
                return rule.allow
    return True


def test_first_match_wins_breaks_longest_match() -> None:
    text = "User-agent: *" + chr(10) + "Allow: /a/" + chr(10) + "Disallow: /a/b/"
    url = "https://shop.example.com/a/b/c"
    assert evaluate(text, url).allowed is False
    assert _first_match_wins(text, url) is True, "有缺陷的判定器应当给出相反结论"


def test_ignoring_anchor_breaks_dollar_rule() -> None:
    text = "User-agent: *" + chr(10) + "Disallow: /exact$"
    url = "https://shop.example.com/exactly"
    assert evaluate(text, url).allowed is True
    assert _ignore_anchor(text, url) is False, "有缺陷的判定器应当给出相反结论"


def test_ignoring_user_agent_group_breaks_grouping() -> None:
    text = "User-agent: MemberSpaceIntelBot" + chr(10) + "Disallow: /intel/" + chr(10) + chr(10) + "User-agent: *" + chr(10) + "Disallow: /everyone/"
    url = "https://shop.example.com/everyone/x"
    assert evaluate(text, url).allowed is True
    assert _ignore_user_agent_group(text, url) is False, "有缺陷的判定器应当给出相反结论"
