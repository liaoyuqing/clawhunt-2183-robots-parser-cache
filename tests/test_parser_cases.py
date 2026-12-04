"""
AC1：30 条构造的 robots 规则用例（最长匹配、通配、$ 结尾、分组）判定全部正确。

用例表是参数化的（规则文本、URL、期望结论三列），定义在 tests/cases.py，
与 docs/checks/robots-cases.md 同源。
"""

from __future__ import annotations

import pytest

from app.robots.parser import evaluate

from .cases import ROBOTS_CASES


@pytest.mark.parametrize(
    ("case_id", "intent", "robots_text", "url", "expected_allowed"),
    ROBOTS_CASES,
    ids=[case[0] for case in ROBOTS_CASES],
)
def test_robots_rule_case(
    case_id: str,
    intent: str,
    robots_text: str,
    url: str,
    expected_allowed: bool,
) -> None:
    decision = evaluate(robots_text, url)
    assert decision.allowed is expected_allowed, (
        case_id + " " + intent + " url=" + url
    )


def test_case_table_has_exactly_30_entries() -> None:
    assert len(ROBOTS_CASES) == 30


def test_case_table_has_unique_ids() -> None:
    ids = [case[0] for case in ROBOTS_CASES]
    assert len(set(ids)) == 30
