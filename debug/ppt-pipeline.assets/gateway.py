#!/usr/bin/env python3
"""gateway —— 机器接口：给 agent / MCP / CI 用的稳定出入口。

设计目标（吸取 noppt 的 MCP 暴露、LayoutProof 的机器契约）：
    · 只输出 JSON，不输出人话；
    · 退出码只有四义：0 通过 / 2 有问题 / 3 未评估 / 1 用法错误；
    · 不改变项目里的任何东西（只读门禁，不改稿）。

用法：
    python gateway.py rules                      # 规则与退出码自述
    python gateway.py check --deck a.pptx        # 单文件过 5 道"看成品"的门禁
    python gateway.py project --dir work7        # 整个项目过 14 道门禁（等同 rework）

面向 MCP：把它当一个 stdio 工具，输入参数、输出上面的 JSON、按退出码分支即可。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
def _find_rework() -> Path:
    for candidate in (HERE / "rework.py", REPO / "new" / "rework" / "rework.py"):
        if candidate.is_file():
            return candidate
    return REPO / "new" / "rework" / "rework.py"


REWORK = _find_rework()

EXIT_OK, EXIT_USAGE, EXIT_ISSUES, EXIT_SKIPPED = 0, 1, 2, 3

DECK_GATES = [
    {"id": "ai_smell", "script": "new/aismell/ai_smell.py", "args": ["report", "{deck}"],
     "what": "去 AI 味（结构通道）"},
    {"id": "designcheck", "script": "new/designcheck/designcheck.py", "args": ["check", "{deck}"],
     "what": "字号断层/正文过小/零装饰/满版图节奏"},
    {"id": "elementcheck", "script": "new/elementcheck/elementcheck.py", "args": ["check", "{deck}"],
     "what": "偷懒式简化（构件不足）"},
    {"id": "repeatcheck", "script": "new/repeatcheck/repeatcheck.py", "args": ["check", "{deck}"],
     "what": "版式/图形复用率"},
    {"id": "fonttool", "script": "new/fonts/fonttool.py", "args": ["check-deck", "{deck}"],
     "what": "标题字体硬规则"},
]


def load_contract():
    candidates = [HERE / "contract.py", REPO / "new" / "contract" / "contract.py"]
    path = next((c for c in candidates if c.is_file()), None)
    if path is None:
        return None
    import importlib.util
    spec = importlib.util.spec_from_file_location("contract", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["contract"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def resolve_script(gate: dict) -> Path | None:
    """门禁脚本定位：assets 平层 → assets/<子目录>/ → 开发期 new/<name>/。

    2026-11-29 新机实测：fonttool.py 在 assets/fonts/ 子目录，旧实现只找平层与 new/，
    永远找不到 → 字体门永久 exit 3「未评估」，项目级门禁过不了。
    """
    rel = Path(gate["script"])
    flat = HERE / rel.name
    if flat.is_file():
        return flat
    sub = HERE / rel.parent.name / rel.name
    if sub.is_file():
        return sub
    layered = REPO / rel
    return layered if layered.is_file() else None


def run_one(deck: Path, gate: dict) -> dict:
    script = resolve_script(gate)
    if script is None:
        return {"gate": gate["id"], "what": gate["what"], "exit": 3,
                "issues": [], "note": "找不到门禁脚本，视为未评估"}
    args = [str(deck) if a == "{deck}" else a for a in gate["args"]]
    proc = subprocess.run([sys.executable, str(script), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=600)
    contract = load_contract()
    issues = []
    if contract is not None:
        report = contract.normalize(gate["id"], proc.stdout + proc.stderr, str(deck), proc.returncode)
        issues = [i.__dict__ for i in report.issues]
    return {"gate": gate["id"], "what": gate["what"], "exit": proc.returncode,
            "issues": issues}


def cmd_rules(args) -> int:
    payload = {
        "schema_version": "1.0",
        "exit_codes": {"0": "通过", "2": "发现问题", "3": "未能评估", "1": "用法/内部错误"},
        "deck_gates": [{k: g[k] for k in ("id", "what")} for g in DECK_GATES],
        "project_gates": "项目级用 rework.py run <dir>（14 道，含规范/流程/内容/逻辑/图片/视觉/字体方案）",
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_check(args) -> int:
    deck = Path(args.deck)
    if not deck.is_file():
        print(json.dumps({"schema_version": "1.0", "error": f"找不到 {deck}"}, ensure_ascii=False))
        return EXIT_USAGE
    results = [run_one(deck, gate) for gate in DECK_GATES]
    errors = sum(1 for r in results for i in r["issues"] if i["severity"] == "error")
    skipped = sum(1 for r in results if r["exit"] == EXIT_SKIPPED)
    payload = {"schema_version": "1.0", "deck": str(deck), "gates": results,
               "summary": {"error": errors, "gates_run": len(results), "gates_skipped": skipped}}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if skipped == len(results):
        return EXIT_SKIPPED
    return EXIT_ISSUES if errors else EXIT_OK


def cmd_project(args) -> int:
    project = Path(args.dir)
    if not project.is_dir():
        print(json.dumps({"schema_version": "1.0", "error": f"找不到 {project}"}, ensure_ascii=False))
        return EXIT_USAGE
    proc = subprocess.run([sys.executable, str(REWORK), "run", str(project)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=1800)
    report_path = project / "gates-report.json"
    if report_path.is_file():
        print(report_path.read_text(encoding="utf-8-sig").strip())
        payload = json.loads(report_path.read_text(encoding="utf-8-sig"))
        return EXIT_ISSUES if payload["summary"]["error"] else EXIT_OK
    print(json.dumps({"schema_version": "1.0", "exit": proc.returncode,
                      "stdout": proc.stdout[-2000:], "stderr": proc.stderr[-2000:]},
                     ensure_ascii=False))
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    parser = argparse.ArgumentParser(description="门禁的机器接口")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("rules"); p.set_defaults(func=cmd_rules)
    p = sub.add_parser("check"); p.add_argument("--deck", required=True); p.set_defaults(func=cmd_check)
    p = sub.add_parser("project"); p.add_argument("--dir", required=True); p.set_defaults(func=cmd_project)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
