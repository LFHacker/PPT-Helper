#!/usr/bin/env python3
"""reflect —— 反思回环：跑门禁 → 读契约 → 自动修 → 再跑，直到收敛或到上限。

为什么要有它：
    我们原来是"跑一轮门禁 → 人看返工单 → 我改"，中间要人。PPTAgent 的做法是
    generate → render → review → revise 自己转起来。这层就是那个 revise。

只修"标记为可自动修"的：
    contract 里只有登记过 fix_id 的问题才允许自动修（默认 replace-default-font），
    其余一律进返工单交给人——**自动修不能乱动内容**。

用法：
    python reflect.py run <项目目录> [--max-passes 3]
    python reflect.py fixers                 # 看有哪些自动修复器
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
    """安装后与 rework.py 同目录；开发期在 new/rework/ 下。"""
    for candidate in (HERE / "rework.py", REPO / "new" / "rework" / "rework.py"):
        if candidate.is_file():
            return candidate
    return REPO / "new" / "rework" / "rework.py"


REWORK = _find_rework()

DEFAULT_FONTS = {
    "微软雅黑", "microsoft yahei", "microsoft yahei ui", "msyh",
    "宋体", "simsun", "黑体", "simhei", "等线", "dengxian",
    "arial", "calibri", "times new roman", "仿宋", "fangsong", "楷体", "kaiti",
}


def pick_title_font(project: Path) -> str:
    """优先用项目字体方案里的大标题，否则用内置默认。"""
    plan = project / "10-字体方案.json"
    if plan.is_file():
        try:
            data = json.loads(plan.read_text(encoding="utf-8-sig"))
            name = str(data.get("大标题") or "").strip()
            if name:
                return name
        except Exception:  # noqa: BLE001
            pass
    return "马善政毛笔楷书"


def find_deck(project: Path) -> Path | None:
    decks = sorted([*project.glob("*.pptx"), *project.glob("out/*.pptx"), *project.glob("out/**/*.pptx")],
                   key=lambda p: p.stat().st_size, reverse=True)
    return decks[0] if decks else None


def fix_default_font(deck: Path, target: str) -> int:
    """把标题/正文里的默认字体换成目标字体，返回改动 run 数。"""
    from pptx import Presentation

    prs = Presentation(str(deck))
    changed = 0
    for slide in prs.slides:
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    name = (run.font.name or "").strip()
                    if not name or name.lower() in DEFAULT_FONTS:
                        run.font.name = target
                        changed += 1
    if changed:
        prs.save(str(deck))
    return changed


FIXERS = {
    "replace-default-font": "把默认/缺失字体替换为方案里的内置字体",
}


def run_gates(project: Path) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, str(REWORK), "run", str(project)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=1200)
    return proc.returncode, proc.stdout + proc.stderr


def read_contract(project: Path) -> dict:
    path = project / "gates-report.json"
    if not path.is_file():
        return {"issues": [], "summary": {}}
    return json.loads(path.read_text(encoding="utf-8-sig"))


def reflect(project: Path, max_passes: int = 3, verbose: bool = True) -> dict:
    project = Path(project)
    deck = find_deck(project)
    if deck is None:
        raise SystemExit(f"✗ {project} 里没有 pptx")
    target_font = pick_title_font(project)
    history = []
    for pas in range(1, max_passes + 1):
        code, text = run_gates(project)
        report = read_contract(project)
        summary = report.get("summary", {})
        fixable = [i for i in report.get("issues", []) if i.get("fixable")]
        history.append({"pass": pas, "exit": code, "summary": summary,
                        "fixable": [i["rule_id"] for i in fixable]})
        if verbose:
            print(f"[第 {pas} 遍] exit={code}  error={summary.get('error', '?')} "
                  f"warning={summary.get('warning', '?')}  可自动修 {len(fixable)} 条")
        if not fixable:
            break
        # 现在只有一种自动修：默认字体替换
        if any(i.get("fix_id") == "replace-default-font" for i in fixable):
            changed = fix_default_font(deck, target_font)
            if verbose:
                print(f"    自动修：默认字体 → {target_font}（{changed} 处）")
            if changed == 0:
                break
    return {"deck": str(deck), "passes": history, "title_font": target_font,
            "report": str(project / "gates-report.json")}


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    parser = argparse.ArgumentParser(description="反思回环：跑门禁-自动修-再跑")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("project")
    p.add_argument("--max-passes", type=int, default=3)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=lambda a: _run_cmd(a))
    p = sub.add_parser("fixers")
    p.set_defaults(func=lambda a: _fixers_cmd(a))
    args = parser.parse_args(argv)
    return args.func(args)


def _run_cmd(args) -> int:
    result = reflect(Path(args.project), args.max_passes)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    last = result["passes"][-1]["summary"] if result["passes"] else {}
    print(f"收敛：{len(result['passes'])} 遍，末遍 error={last.get('error', '?')}")
    return 0


def _fixers_cmd(args) -> int:
    for key, desc in FIXERS.items():
        print(f"  {key:<24}{desc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
