"""
一键跑验收检查并生成机器可读证据（docs/checks/ac-states.log）。

用法（仓库根目录）：

    python tools/run_checks.py

产物：

* docs/checks/pytest-full.txt   —— 全量 pytest 末行原文；
* docs/checks/ac-states.log      —— 每条 AC 的状态 / 期望 / 实测 / 证据文件；
* docs/checks/pytest-ac1.txt     —— 30 条参数化用例的 pytest 末行原文。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "checks"

SECURITY_TARGETS = [
    ("S1", "robots 抓取的 SSRF 防护：逐跳校验 + 跳数上限",
     ["tests/test_fetcher_redirect.py", "tests/test_fetcher_ssrf.py"], "docs/checks/pytest-ssrf.txt"),
    ("S2", "离线用例不发起任何真实网络访问",
     ["tests/test_no_network.py"], "docs/checks/pytest-offline.txt"),
]

AC_TARGETS = [
    ("AC1", "30 条构造的 robots 规则用例判定全部正确",
     ["tests/test_parser_cases.py"], "docs/checks/pytest-ac1.txt"),
    ("AC2", "robots 返回 503 时该主机所有 URL 判定为禁止",
     ["tests/test_policy_status.py"], "docs/checks/pytest-ac2.txt"),
    ("AC3", "robots 返回 404 时判定为允许",
     ["tests/test_policy_status.py"], "docs/checks/pytest-ac3.txt"),
    ("AC4", "缓存 24 小时内重复判定不再发起网络请求",
     ["tests/test_cache_ttl.py"], "docs/checks/pytest-ac4.txt"),
]


def run_pytest(targets: list[str]) -> tuple:
    # 用当前解释器跑 pytest，避免 PATH 上的 python 与本脚本的解释器不一致。
    command = [sys.executable, "-m", "pytest"] + targets
    completed = subprocess.run(
        command, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    return completed.returncode, (completed.stdout or "") + (completed.stderr or "")


def last_line(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    overall = 0
    log_lines = []

    code, output = run_pytest(["tests"])
    (OUT_DIR / "pytest-full.txt").write_text(output, encoding="utf-8")
    overall = overall or code
    full_last = last_line(output)

    log_lines.append("# AC 状态表（由 tools/run_checks.py 生成）")
    log_lines.append("")
    log_lines.append("AC | 状态 | 期望 | 实测 | 证据文件")
    log_lines.append("--- | --- | --- | --- | ---")

    for ac_id, expectation, targets, evidence in AC_TARGETS:
        code, output = run_pytest(targets)
        (ROOT / evidence).write_text(output, encoding="utf-8")
        overall = overall or code
        measured = last_line(output)
        status = "PASS" if code == 0 else "FAIL"
        log_lines.append(
            ac_id + " | " + status + " | " + expectation + " | " + measured + " | " + evidence
        )

    for check_id, expectation, targets, evidence in SECURITY_TARGETS:
        code, output = run_pytest(targets)
        (ROOT / evidence).write_text(output, encoding="utf-8")
        overall = overall or code
        measured = last_line(output)
        status = "PASS" if code == 0 else "FAIL"
        log_lines.append(
            check_id + " | " + status + " | " + expectation + " | " + measured + " | " + evidence
        )

    log_lines.append("")
    log_lines.append("全量: " + full_last)
    log_lines.append("")
    (OUT_DIR / "ac-states.log").write_text(chr(10).join(log_lines), encoding="utf-8")
    print(full_last)
    for line in log_lines:
        if line.startswith("AC") or line.startswith("S"):
            print(line)
    return overall


if __name__ == "__main__":
    raise SystemExit(main())
