#!/usr/bin/env python3
"""标杆规则自检（DC-12/13/14/16）：该报的要报，不该报的不报。

规则来自 `docs/skills/ppt-pipeline.assets/标杆手法规则.md`（拆
`C:\\0.PPT标杆库\\副本理论现实知行(1).pptx` 得出）。每条都要两个夹具：
一个"该报"，一个"不该报" —— 只测该报会造出"永远为真"的假规则。

用法：python new/tests/test_benchmark_rules.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DC = REPO / "docs" / "skills" / "ppt-pipeline.assets" / "designcheck.py"
BENCH_NEW = Path(r"C:\0.PPT标杆库\副本理论现实知行(1).pptx")
BENCH_OLD = REPO / "new" / "inputs" / "B-朋友做的-价值判断和价值选择.pptx"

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


def run_deck(path: Path) -> tuple[str, int]:
    r = subprocess.run([sys.executable, str(DC), "check", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (r.stdout or "") + (r.stderr or ""), r.returncode


def count(out: str, code: str) -> int:
    return sum(1 for ln in out.splitlines() if code in ln)


def build(tmp: Path, *, face: str = "微软雅黑", size: int = 24,
          chars: int = 60, colors: list[str] | None = None) -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    box = s.shapes.add_textbox(Inches(0.8), Inches(1.0), Inches(11), Inches(4))
    tf = box.text_frame
    tf.word_wrap = True
    para = tf.paragraphs[0]
    # 一个 run 承载全部文字（字数统计按 shape）
    run = para.add_run()
    run.text = "测" * max(1, chars)
    run.font.size = Pt(size)
    run.font.name = face
    # 额外上色（制造"有彩色种类"）
    for i, c in enumerate(colors or []):
        r2 = para.add_run()
        r2.text = "色"
        r2.font.size = Pt(size)
        r2.font.name = face
        r2.font.color.rgb = RGBColor(int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
    p = tmp / f"t{abs(hash((face, size, chars, tuple(colors or ())))) % 10**8}.pptx"
    prs.save(str(p))
    return p


def main() -> int:
    print("=" * 70)
    print("1. 两本标杆：DC-14（书法体小字号）必须 0，且 error 应为 0")
    print("=" * 70)
    for label, path in (("新标杆 26 页", BENCH_NEW), ("旧标杆 B 22 页", BENCH_OLD)):
        if not path.is_file():
            print(f"[SKIP] {label} 不存在：{path}")
            continue
        out, _ = run_deck(path)
        check(f"{label} DC-14 = 0", count(out, "DC-14") == 0, f"命中 {count(out, 'DC-14')}")
        check(f"{label} error = 0", "error 0" in out, out.splitlines()[0] if out else "")

    print()
    print("=" * 70)
    print("2. DC-14 阴阳：书法体 16pt 该报 / 54pt 不该报 / 黑体 16pt 不该报")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        out, _ = run_deck(build(root, face="华文行楷", size=16))
        check("书法体 16pt → 报 DC-14", count(out, "DC-14") >= 1, out[:200])
        out, _ = run_deck(build(root, face="华文行楷", size=54, chars=8))
        check("书法体 54pt → 不报 DC-14", count(out, "DC-14") == 0, out[:200])
        out, _ = run_deck(build(root, face="微软雅黑", size=16))
        check("黑体 16pt → 不报 DC-14", count(out, "DC-14") == 0, out[:200])

    print()
    print("=" * 70)
    print("3. DC-13 阴阳：32pt 该报 / 24pt、40pt 不该报")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        check("32pt → 报 DC-13", count(run_deck(build(root, size=32))[0], "DC-13") >= 1)
        check("24pt → 不报 DC-13", count(run_deck(build(root, size=24))[0], "DC-13") == 0)
        check("40pt → 不报 DC-13", count(run_deck(build(root, size=40, chars=8))[0], "DC-13") == 0)

    print()
    print("=" * 70)
    print("4. DC-12 阴阳：250 字该报 / 80 字不该报")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        check("400 字 → 报 DC-12", count(run_deck(build(root, chars=400))[0], "DC-12") >= 1)
        check("80 字 → 不报 DC-12", count(run_deck(build(root, chars=80))[0], "DC-12") == 0)

    print()
    print("=" * 70)
    print("5. DC-16 阴阳：4 种彩色该报 / 1 种不该报")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        four = ["AA1111", "11AA11", "1111AA", "AAAA11"]
        check("4 种彩色 → 报 DC-16", count(run_deck(build(root, colors=four, size=22))[0], "DC-16") >= 1)
        check("1 种彩色 → 不报 DC-16", count(run_deck(build(root, colors=["AA1111"], size=22))[0], "DC-16") == 0)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
