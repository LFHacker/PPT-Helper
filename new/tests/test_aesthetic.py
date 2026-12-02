#!/usr/bin/env python3
"""score 自检：归一口径 / 封顶 / 标注管道 / 报告。

已知答案（本轮实测）：
  · 标杆 B 自己 = 100（归一口径的必然结果）
  · v2（12pt 正文那版）= 60（触发"正文过小"封顶）
  · 12pt 合成稿必须封顶 60，并给出 caps 说明

用法：python new/tests/test_aesthetic.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
AES_DIR = HERE.parent / "aesthetic"
TOOL = AES_DIR / "score.py"
REPO = HERE.parent.parent
BENCH = REPO / "new" / "inputs" / "B-朋友做的-价值判断和价值选择.pptx"
V2 = REPO / "work4" / "out" / "工匠精神说课_16页.pptx"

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


def load():
    spec = importlib.util.spec_from_file_location("score", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["score"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    merged = dict(os.environ)
    if env:
        merged.update(env)
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=merged)


def make_small_deck(path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    for _ in range(2):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        title = slide.shapes.add_textbox(Inches(0.8), Inches(0.6), Inches(11), Inches(1.2))
        r = title.text_frame.paragraphs[0].add_run()
        r.text = "标题"
        r.font.size = Pt(40)
        body = slide.shapes.add_textbox(Inches(0.8), Inches(2.2), Inches(11), Inches(4))
        r2 = body.text_frame.paragraphs[0].add_run()
        r2.text = "正文" * 20
        r2.font.size = Pt(12)
    prs.save(str(path))


def main() -> int:
    m = load()
    print("=" * 70)
    print("1. 归一口径：标杆必须 100")
    print("=" * 70)
    check("bench_raw.json 存在（归一依据）", (AES_DIR / "bench_raw.json").is_file())
    if BENCH.is_file() and (AES_DIR / "bench_raw.json").is_file():
        renders = REPO / "new" / "out" / "渲染" / "B"
        result = m.rate(BENCH, renders if renders.is_dir() else None, "*.PNG")
        check("标杆 B = 100", result["score"] == 100.0, str(result["score"]))
        check("标注了饱和（≥95 需人工复核）", result.get("saturated") is True, str(result.get("saturated")))
        check("分数上限不超过 100", result["score"] <= 100)

    print()
    print("=" * 70)
    print("2. 差稿必须被扣分并封顶")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        small = Path(tmp) / "small.pptx"
        make_small_deck(small)
        result = m.rate(small, None)
        check("12pt 正文 → 封顶 60", result["score"] <= 60.0, str(result["score"]))
        check("caps 里有正文过小", any("正文" in c for c in result["caps"]), str(result["caps"]))
        check("给出最弱三项", len(result["top_issues"]) == 3, str(result["top_issues"]))

    if V2.is_file():
        result = m.rate(V2, None)
        check("v2 实测 < 85（会被打回）", result["score"] < 85, str(result["score"]))

    print()
    print("=" * 70)
    print("3. 标注管道（训练集雏形）")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        labels = Path(tmp) / "labels.jsonl"
        small = Path(tmp) / "small.pptx"
        make_small_deck(small)
        env = {"DSH_AESTHETIC_LABELS": str(labels)}
        r = run("label", str(small), "--scores", "3,2,3,2,3", "--verdict", "打回",
                "--notes", "测试样本", env=env)
        check("label 记录成功", r.returncode == 0, r.stdout + r.stderr)
        rows = [json.loads(line) for line in labels.read_text(encoding="utf-8").splitlines() if line.strip()]
        check("写出 1 行", len(rows) == 1, str(len(rows)))
        human = rows[0].get("human", {})
        need = {"visual_lead", "hierarchy", "alignment", "restraint", "completeness"}
        check("含 human 五项", need.issubset(human.keys()), str(human))
        check("含特征", "features" in rows[0] and "shrink_hits" not in rows[0]["features"],
              str(list(rows[0].get("features", {}))[:5]))
        check("含规则分", isinstance(rows[0].get("score"), (int, float)))

        r = run("label", str(small), "--scores", "3,2,3", env=env)
        check("分数个数不对 → exit 2", r.returncode == 2, r.stdout)
        r = run("label", str(small), "--scores", "6,2,3,2,3", env=env)
        check("越界分数 → exit 2", r.returncode == 2, r.stdout)

    print()
    print("=" * 70)
    print("4. 评审表与 CLI")
    print("=" * 70)
    r = run("rubric")
    check("rubric 打印 5 问", r.returncode == 0 and "视觉主角" in r.stdout, r.stdout[:200])
    check("rubric 说明与规则分的关系", "规则分" in r.stdout, r.stdout[:300])
    r = run("rate", str(HERE / "不存在.pptx"))
    check("文件不存在 → exit 2", r.returncode == 2)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
