#!/usr/bin/env python3
"""layoutkit + designcheck 自检。

守两件事：
  · 配方拆得对（满版图/主视觉/纯文字三类能分开，坐标归一化在 0~1）
  · 设计检查**用标杆自己校准**（标杆必须 0 命中；故意造一份"12pt 小字 + 大标题"的稿子必须报错）

用法：python new/tests/test_layoutkit.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_DIR = HERE.parent / "layoutkit"
CHK_DIR = HERE.parent / "designcheck"
BENCH = HERE.parent.parent / "new" / "inputs" / "B-朋友做的-价值判断和价值选择.pptx"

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


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def make_deck(path: Path, body_pt: int, title_pt: int, decor: int = 0) -> None:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    for i in range(2):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(0.8), Inches(0.6), Inches(11), Inches(1.2))
        run_ = box.text_frame.paragraphs[0].add_run()
        run_.text = f"标题{i + 1}"
        run_.font.size = Pt(title_pt)
        body = slide.shapes.add_textbox(Inches(0.8), Inches(2.2), Inches(11), Inches(4))
        para = body.text_frame.paragraphs[0]
        run2 = para.add_run()
        run2.text = "正文内容" * 6
        run2.font.size = Pt(body_pt)
        for d in range(decor):
            from pptx.util import Emu
            dot = slide.shapes.add_textbox(Emu(1000 + d * 2000), Emu(1000), Emu(1500), Emu(1500))
            dot.text_frame.text = ""
    prs.save(str(path))


def main() -> int:
    kit = load(KIT_DIR / "layoutkit.py", "layoutkit")
    chk = load(CHK_DIR / "designcheck.py", "designcheck")

    print("=" * 70)
    print("1. 配方结构判定（用标杆当已知答案）")
    print("=" * 70)
    if BENCH.is_file():
        lib = kit.extract(BENCH)
        recipes = lib["recipes"]
        check("拆出 22 页", len(recipes) == 22, str(len(recipes)))
        structures = {r["structure"] for r in recipes}
        check("能识别 full-bleed", "full-bleed" in structures, str(structures))
        check("能识别 text-only", "text-only" in structures, str(structures))
        check("能识别 hero 布局", any(s.startswith("hero") for s in structures), str(structures))
        coords_ok = all(0 <= v <= 1.02 for r in recipes for s in r["slots"] for v in s["bbox"])
        check("坐标归一化在 0~1", coords_ok)
        check("首页判为 cover", recipes[0]["role"] == "cover", recipes[0]["role"])
        check("末页判为 ending", recipes[-1]["role"] == "ending", recipes[-1]["role"])
        full_bleed = sum(1 for r in recipes if r["structure"] == "full-bleed")
        check("满版图页数量合理（1~8 页）", 1 <= full_bleed <= 8, f"{full_bleed} 页")
    else:
        check("标杆存在（缺失则跳过）", True, "本机无标杆文件")

    print()
    print("=" * 70)
    print("2. 设计参数：从标杆实测（不是硬编码）")
    print("=" * 70)
    params = chk.load_params()
    check("有字号级差参数", params["font_gap_max"] > 1, str(params["font_gap_max"]))
    check("有正文最小字号", params["min_body_font_px"] >= 12, str(params["min_body_font_px"]))
    check("有满版图比例", 0 < params["full_bleed_ratio"] < 1, str(params["full_bleed_ratio"]))

    print()
    print("=" * 70)
    print("3. 设计检查：标杆必须 0 命中，小字必须报错")
    print("=" * 70)
    if BENCH.is_file():
        findings = chk.check(BENCH, params)
        errors = [f for f in findings if f["level"] == "error"]
        check("标杆 0 error（校准成立）", not errors, str([f["code"] for f in errors]))

    with tempfile.TemporaryDirectory() as tmp:
        small = Path(tmp) / "small.pptx"
        make_deck(small, body_pt=12, title_pt=40)
        findings = chk.check(small, params)
        codes = {f["code"] for f in findings}
        check("12pt 正文 → DC-02", "DC-02" in codes, str(codes))
        check("40/12 断层 → DC-01", "DC-01" in codes, str(codes))
        check("零装饰 → DC-03", "DC-03" in codes, str(codes))
        check("无满版图 → DC-04", "DC-04" in codes, str(codes))
        r = run(CHK_DIR / "designcheck.py", "check", str(small))
        check("有小字时 exit 2", r.returncode == 2, r.stdout)
        check("报告里写明阈值来自标杆", "标杆" in r.stdout, r.stdout[:200])

        good = Path(tmp) / "good.pptx"
        make_deck(good, body_pt=18, title_pt=22, decor=2)
        findings = chk.check(good, params)
        check("18/22 无断层", not [f for f in findings if f["code"] == "DC-01"],
              str([f["code"] for f in findings]))

    print()
    print("=" * 70)
    print("4. pick 检索与 CLI")
    print("=" * 70)
    if BENCH.is_file():
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "recipes.json"
            r = run(KIT_DIR / "layoutkit.py", "extract", str(BENCH), "-o", str(out))
            check("extract 成功", r.returncode == 0 and out.is_file(), r.stdout)
            r = run(KIT_DIR / "layoutkit.py", "pick", "--role", "content",
                    "--library", str(out), "--count", "3")
            check("pick content 有结果", r.returncode == 0 and "content" in r.stdout, r.stdout[:200])
            r = run(KIT_DIR / "layoutkit.py", "pick", "--relation", "contrast",
                    "--library", str(out))
            check("pick 按关系检索不崩", r.returncode == 0, r.stdout + r.stderr)
            r = run(KIT_DIR / "layoutkit.py", "stats", str(BENCH))
            check("stats 打印设计参数", "字号" in r.stdout and "满版图" in r.stdout, r.stdout[:200])

    r = run(KIT_DIR / "layoutkit.py", "extract", str(HERE / "不存在.pptx"))
    check("参考稿不存在 → exit 2", r.returncode == 2)
    r = run(CHK_DIR / "designcheck.py", "params")
    check("params 能打印来源", r.returncode == 0 and "标杆" in r.stdout, r.stdout[:120])

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
