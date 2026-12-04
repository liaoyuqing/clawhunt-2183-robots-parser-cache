"""
解析器细节：分组结构、Crawl-delay、UA 匹配模式、截断。
"""

from __future__ import annotations

from app.robots.parser import (
    MATCH_EXACT,
    MATCH_PREFIX,
    MATCH_SUBSTRING,
    crawl_delay_for,
    evaluate,
    parse_robots,
    select_groups,
)


def test_consecutive_user_agent_lines_form_one_group() -> None:
    text = "User-agent: A" + chr(10) + "User-agent: B" + chr(10) + "Disallow: /x/"
    rules = parse_robots(text)
    assert len(rules.groups) == 1
    assert rules.groups[0].agents == ("A", "B")


def test_rule_after_user_agent_starts_a_new_group() -> None:
    text = "User-agent: A" + chr(10) + "Disallow: /x/" + chr(10) + "User-agent: B" + chr(10) + "Disallow: /y/"
    rules = parse_robots(text)
    assert len(rules.groups) == 2


def test_rules_before_any_user_agent_line_are_ignored() -> None:
    text = "Disallow: /orphan/" + chr(10) + "User-agent: *" + chr(10) + "Disallow: /real/"
    rules = parse_robots(text)
    assert len(rules.groups) == 1
    decision = evaluate(text, "https://shop.example.com/orphan/x")
    assert decision.allowed is True


def test_crawl_delay_is_read() -> None:
    text = "User-agent: *" + chr(10) + "Crawl-delay: 2.5"
    assert crawl_delay_for(parse_robots(text)) == 2.5


def test_crawl_delay_is_none_when_absent() -> None:
    assert crawl_delay_for(parse_robots("User-agent: *")) is None


def test_exact_mode_does_not_match_longer_token() -> None:
    text = "User-agent: MemberSpaceIntelBotNews" + chr(10) + "Disallow: /x/"
    rules = parse_robots(text)
    assert select_groups(rules, "MemberSpaceIntelBot", MATCH_EXACT) == ()


def test_prefix_mode_matches_product_token() -> None:
    text = "User-agent: MemberSpaceIntelBot" + chr(10) + "Disallow: /x/"
    rules = parse_robots(text)
    assert len(select_groups(rules, "MemberSpaceIntelBot", MATCH_PREFIX)) == 1


def test_substring_mode_matches() -> None:
    text = "User-agent: IntelBot" + chr(10) + "Disallow: /x/"
    rules = parse_robots(text)
    assert len(select_groups(rules, "MemberSpaceIntelBot", MATCH_SUBSTRING)) == 1


def test_max_bytes_truncates_the_file() -> None:
    text = "User-agent: *" + chr(10) + "Disallow: /keep/" + chr(10) + "Disallow: /drop/"
    rules = parse_robots(text, max_bytes=30)
    patterns = [rule.pattern for rule in rules.groups[0].rules]
    assert "/keep/" in patterns
    assert "/drop/" not in patterns


def test_sitemap_lines_are_collected() -> None:
    text = "User-agent: *" + chr(10) + "Sitemap: https://shop.example.com/sitemap.xml"
    rules = parse_robots(text)
    assert rules.sitemaps == ("https://shop.example.com/sitemap.xml",)


def test_multiple_matching_groups_are_combined() -> None:
    """RFC 9309：多个组匹配同一个 token 时，规则合并后一起比。"""
    text = "User-agent: MemberSpaceIntelBot" + chr(10) + "Disallow: /a/" + chr(10) + "User-agent: MemberSpaceIntelBot" + chr(10) + "Disallow: /b/"
    rules = parse_robots(text)
    assert len(select_groups(rules, "MemberSpaceIntelBot")) == 2
    assert evaluate(text, "https://shop.example.com/b/x").allowed is False
