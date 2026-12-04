"""
把 tests/cases.py 里的 30 条用例表导出成 docs/checks/robots-cases.md。

用法（在仓库根目录执行）：

    python tools/gen_case_table.py

输出与 pytest 用的是同一张表，不会出现两处漂移。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.cases import ROBOTS_CASES  # noqa: E402

OUT = ROOT / "docs" / "checks" / "robots-cases.md"


def _cell(text: str) -> str:
    return text.replace("|", chr(92) + "|").replace(chr(10), "<br>")


def render() -> str:
    lines = []
    lines.append("# robots 规则用例表（30 条）")
    lines.append("")
    lines.append("本表由 `tests/cases.py` 生成（`python tools/gen_case_table.py`），")
    lines.append("与 `tests/test_parser_cases.py` 的参数化用例同源。")
    lines.append("")
    lines.append("| 编号 | 说明 | 规则文本（robots.txt） | URL | 期望结论 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for case_id, intent, robots_text, url, expected in ROBOTS_CASES:
        verdict = "允许" if expected else "禁止"
        lines.append(
            "| " + case_id + " | " + _cell(intent) + " | `" + _cell(robots_text) + "` | `"
            + url + "` | " + verdict + " |"
        )
    lines.append("")
    lines.append("合计 " + str(len(ROBOTS_CASES)) + " 条用例。")
    lines.append("")
    return chr(10).join(lines)


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(), encoding="utf-8")
    print("wrote " + str(OUT) + " with " + str(len(ROBOTS_CASES)) + " cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
