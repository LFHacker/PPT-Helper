#!/usr/bin/env python3
"""repeatcheck 自检：版式复用率。

已知答案（真实稿）：
  · work7 班会稿：14 页里 6 个内容页指纹完全相同（占内容页 86%）→ 必须报 RC-01
  · 标杆 B：章节页重复（3 页）但内容页各不相同 → 必须 0 error
  · v3：同上 → 0 error

用法：python new/tests/test_repeatcheck.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
TOOL = REPO / "new" / "repeatcheck" / "repeatcheck.py"
WORK7 = REPO / "work7" / "out" / "final" / "主题班会_AI破冰小组出道（按材料制作）.pptx"
BENCH = REPO / "new" / "inputs" / "B-朋友做的-价值判断和价值选择.pptx"
V3 = REPO / "work5" / "out" / "工匠精神说课_16页_v3.pptx"

PASSED = 0
FAILED = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED += 1
        print(f"[FAIL] {name}" + (f" —— {detail}" if detail else ""))


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def make_deck(path: Path, pages: int, same_layout: bool) -> None:
    """same_layout=True：每页都放同样的三块（复现 AI 的模板复用）。"""
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    for i in range(pages):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        spots = [(0.8, 0.8), (0.8, 3.0), (7.0, 0.8)] if same_layout else \
                [(0.8 + (i % 3) * 3.5, 0.8 + (i % 4) * 1.4)]
        for j, (x, y) in enumerate(spots):
            box = slide.shapes.add_shape(1, Inches(x), Inches(y), Inches(4), Inches(1.6))
            box.fill.solid()
            box.fill.fore_color.rgb = RGBColor(0xA4, 0x55, 0x2B)
            box.line.fill.background()
            tf = box.text_frame
            run_ = tf.paragraphs[0].add_run()
            run_.text = f"要点 {i + 1}-{j + 1}"
            run_.font.size = Pt(20)
    prs.save(str(path))


def main() -> int:
    print("=" * 70)
    print("1. work7 班会稿：必须报 RC-01")
    print("=" * 70)
    if WORK7.is_file():
        r = run("check", str(WORK7))
        check("exit 2", r.returncode == 2, r.stdout[-200:])
        check("报 RC-01", "RC-01" in r.stdout, r.stdout[:200])
        check("报出同构页数与页码", "同构页" in r.stdout and "第 2、" in r.stdout, r.stdout[:200])

    print()
    print("=" * 70)
    print("2. 标杆与 v3：0 error（章节页重复不算）")
    print("=" * 70)
    for name, path in (("标杆 B", BENCH), ("v3", V3)):
        if not path.is_file():
            check(f"{name} 存在（缺失跳过）", True)
            continue
        r = run("check", str(path))
        check(f"{name} exit 0", r.returncode == 0, r.stdout[-200:])
        check(f"{name} 无 RC-01", "RC-01" not in r.stdout, r.stdout[:200])

    print()
    print("=" * 70)
    print("3. 合成稿：同一版铺满 → RC-01；每页不同 → 通过")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        same = Path(tmp) / "same.pptx"
        make_deck(same, 6, same_layout=True)
        r = run("check", str(same))
        check("同一版铺满 exit 2", r.returncode == 2, r.stdout[-160:])
        check("同一版铺满报 RC-01/RC-02",
              "RC-01" in r.stdout or "RC-02" in r.stdout, r.stdout[:160])

        varied = Path(tmp) / "varied.pptx"
        make_deck(varied, 6, same_layout=False)
        r = run("check", str(varied))
        check("每页不同 exit 0", r.returncode == 0, r.stdout[-160:])

    print()
    print("=" * 70)
    print("4. stats 能列出每页簇")
    print("=" * 70)
    if WORK7.is_file():
        r = run("stats", str(WORK7))
        check("stats 输出簇编号", r.returncode == 0 and "簇#" in r.stdout, r.stdout[:160])

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
