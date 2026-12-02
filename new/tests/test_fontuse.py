#!/usr/bin/env python3
"""fontuse 自检：标题必须用内置书法体。

已知答案（校准依据）：
  · 标杆 B：标题用「汉标榜样毛笔楷体」（非内置）→ 只提示，**不能判 error**（标杆必须过）
  · 普通学生稿 C1：标题用「微软雅黑」→ 必须 error
  · v3：标题用「马善政毛笔楷书」→ 0 命中

用法：python new/tests/test_fontuse.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
TOOL = REPO / "new" / "fonts" / "fonttool.py"
BENCH = REPO / "new" / "inputs" / "B-朋友做的-价值判断和价值选择.pptx"
C1 = REPO / "new" / "inputs" / "C1-张超-工匠精神.pptx"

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


def make_deck(path: Path, title_font: str | None) -> None:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(0.8), Inches(0.6), Inches(11), Inches(1.2))
    run_ = box.text_frame.paragraphs[0].add_run()
    run_.text = "测试标题"
    run_.font.size = Pt(48)
    if title_font:
        run_.font.name = title_font
    body = slide.shapes.add_textbox(Inches(0.8), Inches(2.5), Inches(11), Inches(3))
    r2 = body.text_frame.paragraphs[0].add_run()
    r2.text = "正文内容"
    r2.font.size = Pt(20)
    r2.font.name = "微软雅黑"
    prs.save(str(path))


def main() -> int:
    print("=" * 70)
    print("1. 校准：标杆必须过（自带字体只提示）")
    print("=" * 70)
    if BENCH.is_file():
        r = run("check-deck", str(BENCH))
        check("标杆 exit 0", r.returncode == 0, r.stdout + r.stderr)
        check("标杆有 FONT-03 提示", "FONT-03" in r.stdout, r.stdout[:200])
        check("标杆无 FONT-02 error", "FONT-02" not in r.stdout, r.stdout[:200])

    print()
    print("=" * 70)
    print("2. 默认字体必须被拦")
    print("=" * 70)
    if C1.is_file():
        r = run("check-deck", str(C1))
        check("默认字体稿 exit 2", r.returncode == 2, r.stdout[-160:])
        check("报了 FONT-02", "FONT-02" in r.stdout, r.stdout[:160])

    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "bad.pptx"
        make_deck(bad, "微软雅黑")
        r = run("check-deck", str(bad))
        check("合成默认字体稿 exit 2", r.returncode == 2, r.stdout)

        blank = Path(tmp) / "blank.pptx"
        make_deck(blank, None)
        r = run("check-deck", str(blank))
        check("标题没写字体 exit 2（FONT-01）", r.returncode == 2 and "FONT-01" in r.stdout, r.stdout)

        good = Path(tmp) / "good.pptx"
        make_deck(good, "马善政毛笔楷书")
        r = run("check-deck", str(good))
        check("内置书法体 exit 0", r.returncode == 0, r.stdout)

        alias = Path(tmp) / "alias.pptx"
        make_deck(alias, "STXingkai")
        r = run("check-deck", str(alias))
        check("别名（STXingkai）也认", r.returncode == 0, r.stdout)

        other = Path(tmp) / "other.pptx"
        make_deck(other, "汉标榜样毛笔楷体")
        r = run("check-deck", str(other))
        check("非内置但非默认 → exit 0 + FONT-03", r.returncode == 0 and "FONT-03" in r.stdout, r.stdout)

    print()
    print("=" * 70)
    print("3. 九款可做标题的字体都能认")
    print("=" * 70)
    allowed = ["马善政毛笔楷书", "志莽行书", "柳建毛草", "方正北魏楷书GBK",
               "华康魏碑W", "华康行楷体W5", "华文新魏", "华文行楷", "站酷小薇"]
    with tempfile.TemporaryDirectory() as tmp:
        misses = []
        for name in allowed:
            path = Path(tmp) / f"{abs(hash(name))}.pptx"
            make_deck(path, name)
            if run("check-deck", str(path)).returncode != 0:
                misses.append(name)
        check(f"{len(allowed)} 款全部通过", not misses, f"不认：{misses}")

    print()
    print("=" * 70)
    print("4. 字体方案：开工前必须定三档、只用七款")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        plan = Path(tmp) / "10-字体方案.json"
        r = run("plan", "init", "-o", str(plan))
        check("plan init 生成文件", r.returncode == 0 and plan.is_file(), r.stdout)
        import json as _json
        data = _json.loads(plan.read_text(encoding="utf-8"))
        check("模板含三档", all(k in data for k in ("大标题", "小标题", "正文")), str(list(data)))
        check("大标题是 title_ok 款", data["大标题"] in
              ("方正北魏楷书GBK", "华康魏碑W", "华康行楷体W5", "华文新魏", "华文行楷"), data["大标题"])

        good = Path(tmp) / "good.pptx"
        make_deck(good, data["大标题"])
        r = run("plan", "check", "--plan", str(plan), "--deck", str(good))
        check("方案合规 + 大标题一致 → exit 0", r.returncode == 0, r.stdout)

        bad = Path(tmp) / "bad.pptx"
        make_deck(bad, "宋体")   # 七款外、且不在正文白名单
        r = run("plan", "check", "--plan", str(plan), "--deck", str(bad))
        check("用了方案外字体 → exit 2（FONT-11）", r.returncode == 2 and "FONT-11" in r.stdout, r.stdout)

        wrong_title = Path(tmp) / "wt.pptx"
        make_deck(wrong_title, "华文行楷" if data["大标题"] != "华文行楷" else "华文新魏")
        r = run("plan", "check", "--plan", str(plan), "--deck", str(wrong_title))
        check("大标题与方案不一致 → exit 2（FONT-10）", r.returncode == 2 and "FONT-10" in r.stdout, r.stdout)

        outsider = _json.loads(plan.read_text(encoding="utf-8"))
        outsider["大标题"] = "马善政毛笔楷书"   # 不在七款里
        outsider_path = Path(tmp) / "outsider.json"
        outsider_path.write_text(_json.dumps(outsider, ensure_ascii=False), encoding="utf-8")
        r = run("plan", "check", "--plan", str(outsider_path))
        check("方案用了七款外的字体 → exit 2（FONT-09）", r.returncode == 2 and "FONT-09" in r.stdout, r.stdout)

        fake = _json.loads(plan.read_text(encoding="utf-8"))
        fake["大标题"] = "方正楷体GBK"          # 七款内但做不了标题
        fake_path = Path(tmp) / "fake.json"
        fake_path.write_text(_json.dumps(fake, ensure_ascii=False), encoding="utf-8")
        r = run("plan", "check", "--plan", str(fake_path))
        check("大标题选了 accent_only 款 → exit 2", r.returncode == 2 and "不能做标题" in r.stdout, r.stdout)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
