"""
RFC 9309 原文示例的逐条对照。

这里把 RFC 的示例原样搬进用例，作为「口径没跑偏」的锚点。
"""

from __future__ import annotations

from app.robots.parser import evaluate, parse_robots


def test_rfc9309_section_5_2_longest_match_example() -> None:
    """RFC 9309 §5.2：更长的 Disallow 胜出。"""
    text = "User-Agent: foobot" + chr(10) + "Allow: /example/page/" + chr(10) + "Disallow: /example/page/disallowed.gif"
    decision = evaluate(text, "https://example.com/example/page/disallowed.gif", user_agent="foobot")
    assert decision.allowed is False
    assert decision.matched_rule is not None
    assert decision.matched_rule.pattern == "/example/page/disallowed.gif"


def test_rfc9309_section_5_2_other_branch_is_allowed() -> None:
    text = "User-Agent: foobot" + chr(10) + "Allow: /example/page/" + chr(10) + "Disallow: /example/page/disallowed.gif"
    decision = evaluate(text, "https://example.com/example/page/other.gif", user_agent="foobot")
    assert decision.allowed is True


def test_rfc9309_section_2_2_1_star_group_fallback_example() -> None:
    """RFC 9309 §2.2.1 Figure 3：没有专用组时用 * 组。"""
    text = "user-agent: *" + chr(10) + "disallow: /foo" + chr(10) + "disallow: /bar" + chr(10) + "user-agent: BazBot" + chr(10) + "disallow: /baz"
    # ExampleBot 没有专用组 → 用 * 组：/foo 与 /bar 被禁。
    decision = evaluate(text, "https://example.com/foo", user_agent="ExampleBot")
    assert decision.allowed is False
    assert decision.matched_rule is not None
    assert decision.matched_rule.pattern == "/foo"
    # /baz 只写在 BazBot 组里，对 ExampleBot 不生效 → 放行。
    assert evaluate(text, "https://example.com/baz", user_agent="ExampleBot").allowed is True
    # BazBot 则命中自己的专用组。
    assert evaluate(text, "https://example.com/baz", user_agent="BazBot").allowed is False


def test_rfc9309_section_2_2_1_merged_groups_example() -> None:
    """RFC 9309 §2.2.1 Figure 2：两个同名组要合并。"""
    text = "user-agent: ExampleBot" + chr(10) + "disallow: /foo" + chr(10) + "disallow: /bar" + chr(10) + "user-agent: ExampleBot" + chr(10) + "disallow: /baz"
    rules = parse_robots(text)
    assert len(rules.groups) == 2
    for path in ("/foo", "/bar", "/baz"):
        decision = evaluate(text, "https://example.com" + path, user_agent="ExampleBot")
        assert decision.allowed is False, path


def test_rfc9309_section_2_2_2_no_match_is_allowed() -> None:
    """RFC 9309 §2.2.2：没有命中就允许。"""
    text = "user-agent: *" + chr(10) + "disallow: /private/"
    decision = evaluate(text, "https://example.com/public/page")
    assert decision.allowed is True


def test_rfc9309_section_2_2_2_equivalent_rules_prefer_allow() -> None:
    """RFC 9309 §2.2.2：allow 与 disallow 等价时用 allow。"""
    text = "user-agent: *" + chr(10) + "disallow: /x/" + chr(10) + "allow: /x/"
    decision = evaluate(text, "https://example.com/x/y")
    assert decision.allowed is True


def test_rfc9309_section_2_2_4_ignores_unknown_records() -> None:
    """RFC 9309 §2.2.4：非协议记录可以宽松忽略。"""
    text = "user-agent: *" + chr(10) + "host: example.com" + chr(10) + "crawl-timeout: 5" + chr(10) + "disallow: /x/"
    decision = evaluate(text, "https://example.com/x/y")
    assert decision.allowed is False
