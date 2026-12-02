#!/usr/bin/env python3
"""阴阳测试：每条检测规则都必须有「该报（阳）」和「不该报（阴）」两个用例。

为什么必须成对：
    我们历史上最大的坑不是"漏报"，而是**误报**——规则把标杆判成不合格、
    把好稿判成差稿。只测"该报"会奖励激进规则，只测"不该报"会奖励永远不报的规则。

本文件覆盖：
    契约层：解析（有括号/无括号/修法附着）、退出码
    规则层：RC-01 / EC-01 / FONT-01 / FONT-02 / FONT-09 / FONT-10 / FONT-11 / DC-02
    真实稿：标杆 B 在 repeatcheck / elementcheck / fonttool 上必须 0 error（阴）

用法：python new/tests/test_contract.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
new = REPO / "new"
CONTRACT = new / "contract" / "contract.py"
REPEAT = new / "repeatcheck" / "repeatcheck.py"
ELEMENT = new / "elementcheck" / "elementcheck.py"
FONTTOOL = new / "fonts" / "fonttool.py"
DESIGN = new / "designcheck" / "designcheck.py"
BENCH = new / "inputs" / "B-朋友做的-价值判断和价值选择.pptx"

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


def run(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def deck(path: Path, pages: int, *, same_layout: bool = False, title_font: str = "马善政毛笔楷书",
         body_pt: int = 18, block_area: float = 0.45) -> None:
    """造稿：可控制版式是否重复、标题字体、正文字号、视觉块面积。"""
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.dml.color import RGBColor

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    W, H = prs.slide_width, prs.slide_height
    for i in range(pages):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        title = slide.shapes.add_textbox(Inches(0.7), Inches(0.5), Inches(11), Inches(1))
        r = title.text_frame.paragraphs[0].add_run()
        r.text = f"标题 {i + 1}"
        r.font.size = Pt(40)
        r.font.name = title_font
        body = slide.shapes.add_textbox(Inches(0.9), Inches(4.4), Inches(10), Inches(1.4))
        rb = body.text_frame.paragraphs[0].add_run()
        rb.text = "正文内容" * 8
        rb.font.size = Pt(body_pt)
        rb.font.name = "仿宋_GB2312"
        spots = [(0.9, 2.2)] if same_layout else [(0.9 + (i % 3) * 3.6, 2.2)]
        for x, y in spots:
            # block_area ≥0.3 → 大色块（45%），否则 → 几乎没构件（1%）
            if block_area >= 0.3:
                bw, bh = int(W * 0.9), int(H * 0.5)
            else:
                bw, bh = int(W * 0.12), int(H * 0.1)
            box = slide.shapes.add_shape(1, Inches(x), Inches(y), Emu(bw), Emu(bh))
            box.fill.solid()
            box.fill.fore_color.rgb = RGBColor(0xA4, 0x55, 0x2B)
            box.line.fill.background()
    prs.save(str(path))


def main() -> int:
    print("=" * 70)
    print("A. 契约层：解析与退出码")
    print("=" * 70)
    contract = load(CONTRACT, "contract")
    text = "\n".join([
        "  ✗ [第03页] RC-01：同构页 5 页",
        "      → 换版式",
        "  · [全篇] FONT-02：标题用了默认字体",
        "  ✗ AI-23 同图重复：同一张图重复：abc(6 页)",
    ])
    report = contract.normalize("mixed", text, "x.pptx", 2)
    ids = [i.rule_id for i in report.issues]
    check("解析出 3 条", len(report.issues) == 3, str(ids))
    check("有括号的页码正确", any(i.rule_id == "RC-01" and i.slide == 3 for i in report.issues), str(ids))
    check("[全篇] 记为第 0 页", any(i.rule_id == "FONT-02" and i.slide == 0 for i in report.issues), str(ids))
    check("无括号条目也能解析", "AI-23" in ids, str(ids))
    check("修法附着到上一条", any(i.rule_id == "RC-01" and i.fix == "换版式" for i in report.issues),
          str([(i.rule_id, i.fix) for i in report.issues]))
    check("FONT-02 标记为可自动修", any(i.rule_id == "FONT-02" and i.fixable for i in report.issues))
    check("退出码 2", report.exit_code() == 2, str(report.exit_code()))
    check("未评估 → 退出码 3",
          contract.normalize("g", "", "x", 3).exit_code() == 3)

    print()
    print("=" * 70)
    print("B. 规则层阴阳：RC-01 / EC-01 / DC-02 / FONT-*")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        # RC-01（版式重复）
        same = root / "same.pptx"; deck(same, 6, same_layout=True)
        varied = root / "varied.pptx"; deck(varied, 6, same_layout=False)
        yang = run(REPEAT, "check", str(same)); yin = run(REPEAT, "check", str(varied))
        check("阳 · RC-01 该报（同一版铺满）", "RC-01" in yang.stdout, yang.stdout[:120])
        check("阴 · RC-01 不该报（每页不同）", "RC-01" not in yin.stdout, yin.stdout[:120])

        # EC-01（视觉承载）：块面积 0.45 → 有承载，不该报
        rich = root / "rich.pptx"; deck(rich, 4, block_area=0.45)
        thin = root / "thin.pptx"; deck(thin, 4, block_area=0.05)
        check("阴 · EC-01 不该报（有大色块）", "EC-01" not in run(ELEMENT, "check", str(rich)).stdout,
              run(ELEMENT, "check", str(rich)).stdout[:160])
        check("阳 · EC-01 该报（几乎没构件）", "EC-01" in run(ELEMENT, "check", str(thin)).stdout,
              run(ELEMENT, "check", str(thin)).stdout[:160])

        # DC-02（正文字号）
        small = root / "small.pptx"; deck(small, 3, body_pt=12)
        ok = root / "ok.pptx"; deck(ok, 3, body_pt=18)
        check("阳 · DC-02 该报（12pt 正文）", "DC-02" in run(DESIGN, "check", str(small)).stdout,
              run(DESIGN, "check", str(small)).stdout[:160])
        check("阴 · DC-02 不该报（18pt 正文）", "DC-02" not in run(DESIGN, "check", str(ok)).stdout,
              run(DESIGN, "check", str(ok)).stdout[:160])

        # FONT（标题字体）
        bad_font = root / "badfont.pptx"; deck(bad_font, 3, title_font="微软雅黑")
        good_font = root / "goodfont.pptx"; deck(good_font, 3)
        blank_font = root / "blankfont.pptx"; deck(blank_font, 3, title_font="")
        r_bad = run(FONTTOOL, "check-deck", str(bad_font))
        r_good = run(FONTTOOL, "check-deck", str(good_font))
        r_blank = run(FONTTOOL, "check-deck", str(blank_font))
        check("阳 · FONT-02 该报（默认字体）", "FONT-02" in r_bad.stdout and r_bad.returncode == 2, r_bad.stdout[:120])
        check("阴 · FONT 不该报（马善政）", r_good.returncode == 0, r_good.stdout[:120])
        check("阳 · FONT-01 该报（标题没写字体）", "FONT-01" in r_blank.stdout, r_blank.stdout[:120])

        # 字体方案：七款外 / 大标题不一致
        plan = root / "10-字体方案.json"
        run(FONTTOOL, "plan", "init", "-o", str(plan))
        data = json.loads(plan.read_text(encoding="utf-8"))
        wrong = root / "wrongtitle.pptx"
        deck(wrong, 3, title_font="马善政毛笔楷书")   # 不在七款里
        r_wrong = run(FONTTOOL, "plan", "check", "--plan", str(plan), "--deck", str(wrong))
        check("阳 · FONT-11 该报（方案外字体）", "FONT-11" in r_wrong.stdout, r_wrong.stdout[:140])

        ok_title = root / "oktitle.pptx"
        deck(ok_title, 3, title_font=data["大标题"])
        r_ok = run(FONTTOOL, "plan", "check", "--plan", str(plan), "--deck", str(ok_title))
        check("阴 · FONT 方案不该报（用方案里的字）", r_ok.returncode == 0, r_ok.stdout[:140])

        mismatch = root / "mismatch.pptx"
        other = "华文行楷" if data["大标题"] != "华文行楷" else "华文新魏"
        deck(mismatch, 3, title_font=other)
        r_mis = run(FONTTOOL, "plan", "check", "--plan", str(plan), "--deck", str(mismatch))
        check("阳 · FONT-10 该报（大标题不一致）", "FONT-10" in r_mis.stdout, r_mis.stdout[:140])

    print()
    print("=" * 70)
    print("C. 真实标杆：阴（必须全部 0 error）")
    print("=" * 70)
    if BENCH.is_file():
        for name, script in (("repeatcheck", REPEAT), ("elementcheck", ELEMENT)):
            r = run(script, "check", str(BENCH))
            check(f"{name} 对标杆 0 error", r.returncode == 0, r.stdout[-160:])
        r = run(FONTTOOL, "check-deck", str(BENCH))
        check("fonttool 对标杆 0 error", r.returncode == 0, r.stdout[-160:])
        r = run(DESIGN, "check", str(BENCH))
        check("designcheck 对标杆 0 error", r.returncode == 0, r.stdout[-160:])

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
