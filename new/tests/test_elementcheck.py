#!/usr/bin/env python3
"""elementcheck 自检：分清「简约」和「简陋」。

已知答案：
  · 标杆 B（22 页）必须 0 命中（阈值就是从它身上量的）
  · 一张满版大图 + 一行字 → 简约，必须通过
  · 白底 + 一块色 + 一堆文字 → 简陋，必须报 EC-01
  · 有底层（整页图片/色块）且视觉够 → 不报 EC-02

用法：python new/tests/test_elementcheck.py
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "elementcheck" / "elementcheck.py"
REPO = HERE.parent.parent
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


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def deck(path: Path, kind: str) -> None:
    """造两种页：minimal（一张大图+一行字）与 lazy（白底+一块色+多段文字）。"""
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    W, H = prs.slide_width, prs.slide_height

    def add_text(slide, left, top, width, height, text, size, gray=False):
        box = slide.shapes.add_textbox(left, top, width, height)
        run_ = box.text_frame.paragraphs[0].add_run()
        run_.text = text
        run_.font.size = Pt(size)
        if gray:
            run_.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

    for _ in range(3):   # 3 页：首尾算封面/致谢，中间那页才是内容页
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        if kind == "minimal":
            # 满版色块当"大图"（面积 100% → 视为整页层），配一行大字
            bg = slide.shapes.add_shape(1, 0, 0, W, H)  # RECTANGLE
            bg.fill.solid()
            bg.fill.fore_color.rgb = RGBColor(0x8B, 0x5A, 0x3C)
            add_text(slide, Inches(1), Inches(5.2), Inches(8), Inches(1), "一句大字", 48)
        else:
            # 一块小色 + 四段文字（典型的"凑"）
            block = slide.shapes.add_shape(1, Inches(0.8), Inches(5.2), Inches(11), Inches(1.2))
            block.fill.solid()
            block.fill.fore_color.rgb = RGBColor(0xC0, 0x7A, 0x50)
            for i in range(4):
                add_text(slide, Inches(0.8), Inches(0.8 + i * 0.9), Inches(8), Inches(0.6),
                         f"正文第 {i + 1} 段内容", 18, gray=True)
    prs.save(str(path))


def main() -> int:
    spec = importlib.util.spec_from_file_location("elementcheck", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["elementcheck"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]

    print("=" * 70)
    print("1. 标杆必须 0 命中（阈值来源自证）")
    print("=" * 70)
    if BENCH.is_file():
        findings = module.check(BENCH)
        check("标杆 0 条", not findings, str([(f["code"], f["page"]) for f in findings][:5]))
        pages = module.scan(BENCH)
        median_comp = sorted(p["components"] for p in pages)[len(pages) // 2]
        check("标杆构件中位数在 2~4 之间", 2 <= median_comp <= 4, str(median_comp))
        bg_pages = sum(1 for p in pages if p["bg_layers"] > 0)
        check("标杆绝大多数页有底层（≥15/22）", bg_pages >= 15, str(bg_pages))
    else:
        check("标杆存在（缺失则跳过）", True)

    print()
    print("=" * 70)
    print("2. 简约（一张大图+一行字）必须通过")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        minimal = root / "minimal.pptx"
        deck(minimal, "minimal")
        findings = module.check(minimal)
        codes = [f["code"] for f in findings]
        check("简约页不报 EC-01", "EC-01" not in codes, str(codes))

        print()
        print("=" * 70)
        print("3. 简陋（白底+一块色+多段文字）必须报 EC-01")
        print("=" * 70)
        lazy = root / "lazy.pptx"
        deck(lazy, "lazy")
        findings = module.check(lazy)
        codes = [f["code"] for f in findings]
        check("简陋页报 EC-01", "EC-01" in codes, str(codes))
        check("简陋页报 EC-02（无底层）", "EC-02" in codes, str(codes))
        r = run("check", str(lazy))
        check("CLI exit 2", r.returncode == 2, r.stdout)
        check("CLI 输出带页码", "[第02页]" in r.stdout, r.stdout[:200])

    print()
    print("=" * 70)
    print("4. 统计命令")
    print("=" * 70)
    if BENCH.is_file():
        r = run("stats", str(BENCH))
        check("stats 逐页输出", r.returncode == 0 and "构件" in r.stdout, r.stdout[:120])
    r = run("check", str(HERE / "不存在.pptx"))
    check("文件不存在 → exit 2", r.returncode == 2)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
