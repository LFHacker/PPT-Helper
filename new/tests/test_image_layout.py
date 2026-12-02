#!/usr/bin/env python3
"""DC-09b（图文分栏）自检：四种合规关系要放过，图文交错要抓住。

用户的排版习惯（口述）：图占一条边、字占对边 —— 左文右图 / 右文左图 / 上文下图 / 下文上图。
校准要求：标杆必须 0 命中（第一版把横贯整页的大标题算进"文字包围盒"，误报 14 处，
改成"逐张图找对边伙伴"后才过）。

用法：python new/tests/test_image_layout.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DC = REPO / "docs" / "skills" / "ppt-pipeline.assets" / "designcheck.py"
BENCH = REPO / "new" / "inputs" / "B-朋友做的-价值判断和价值选择.pptx"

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


def count(path: Path, code: str = "DC-09b") -> int:
    r = subprocess.run([sys.executable, str(DC), "check", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return sum(1 for ln in (r.stdout + r.stderr).splitlines() if code in ln)


def build(tmp: Path, name: str, pic_left: float, text_left: float,
          pic_top: float = 1.5, text_top: float = 1.8) -> Path:
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches, Pt

    img = tmp / "seed.png"
    if not img.is_file():
        Image.new("RGB", (800, 600), (200, 120, 60)).save(img)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.shapes.add_picture(str(img), Inches(pic_left), Inches(pic_top), Inches(4), Inches(3))
    box = s.shapes.add_textbox(Inches(text_left), Inches(text_top), Inches(4), Inches(2.4))
    run = box.text_frame.paragraphs[0].add_run()
    run.text = "测试正文，用来判断图文关系是否交错"
    run.font.size = Pt(20)
    out = tmp / f"{name}.pptx"
    prs.save(str(out))
    return out


def main() -> int:
    print("=" * 66)
    print("1. 校准：标杆必须 0 命中")
    print("=" * 66)
    if BENCH.is_file():
        n = count(BENCH)
        check("标杆 B DC-09b = 0", n == 0, f"命中 {n} 处")

    print()
    print("=" * 66)
    print("2. 四种合规分栏都要放过")
    print("=" * 66)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        check("左文右图", count(build(root, "lr", 8.6, 0.6)) == 0)
        check("右文左图", count(build(root, "rl", 0.6, 8.6)) == 0)
        check("上文下图", count(build(root, "tb", 3.0, 3.0, pic_top=3.6, text_top=0.6)) == 0)
        check("下文上图", count(build(root, "bt", 3.0, 3.0, pic_top=0.6, text_top=3.6)) == 0)

    print()
    print("=" * 66)
    print("3. 图文交错必须抓住")
    print("=" * 66)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        n = count(build(root, "bad", 2.0, 2.2))
        check("文字压在图上 → 报 DC-09b", n >= 1, f"命中 {n}")

    print()
    print("=" * 66)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 66)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
