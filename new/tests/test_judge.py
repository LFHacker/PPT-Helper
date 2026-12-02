#!/usr/bin/env python3
"""judge 自检：视觉评审器（拼图 / 提示词 / 记录 / 门禁 / 汇总）。

守四件事：
  · 没评审 → exit 3（不许当成"通过"，否则等于没装门禁）
  · 均分低或有页 <3 → exit 2，且必须带页码
  · 记录时分数个数/范围不对要拒绝
  · 汇总能按稿聚合、能指出最弱三页

用法：python new/tests/test_judge.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "vision" / "judge.py"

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


def make_pages(folder: Path, count: int = 4) -> None:
    from PIL import Image
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(1, count + 1):
        img = Image.new("RGB", (640, 360), (245, 240, 232))
        img.save(folder / f"page_{i:02d}.png")


def make_deck(path: Path, pages: int = 4) -> None:
    """造一个真的 pptx：视觉记录必须绑定成稿指纹，假路径（文件不存在）过不了 gate。"""
    from pptx import Presentation
    prs = Presentation()
    for _ in range(pages):
        prs.slides.add_slide(prs.slide_layouts[6])
    prs.save(str(path))


def write_labels(path: Path, deck: Path, means: list[float]) -> None:
    import hashlib
    if not deck.is_file():
        make_deck(deck, pages=len(means))
    sha = hashlib.sha256(deck.read_bytes()).hexdigest()
    rows = []
    for idx, mean in enumerate(means, 1):
        # 构造 5 项分数，使均分等于给定值
        base = int(mean)
        rest = round((mean - base) * 5)
        scores = [base] * (5 - rest) + [min(5, base + 1)] * rest
        rows.append({"ts": "t", "deck": str(deck), "deck_sha256": sha,
                     "deck_pages": len(means), "page": f"P{idx:02d}",
                     "scores": {"lead": 3, "hierarchy": 3, "breathing": 3, "restraint": 3, "value": 3},
                     "mean": round(sum(scores) / 5, 2), "evidence": "e", "issues": ["右侧空"],
                     "reviewer": "test"})
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")


def main() -> int:
    load_spec = importlib.util.spec_from_file_location("judge", TOOL)
    module = importlib.util.module_from_spec(load_spec)
    sys.modules["judge"] = module
    load_spec.loader.exec_module(module)  # type: ignore[union-attr]

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        pages = root / "renders"
        make_pages(pages)

        print("=" * 70)
        print("1. 拼联系表")
        print("=" * 70)
        sheet = root / "sheet.png"
        r = run("sheet", str(pages), "-o", str(sheet), "--pattern", "page_*.png")
        check("sheet 成功", r.returncode == 0 and sheet.is_file(), r.stdout + r.stderr)
        check("提示了下一步", "read_image" in r.stdout or "视觉模型" in r.stdout, r.stdout)
        r = run("sheet", str(root / "不存在"), "-o", str(sheet))
        check("目录不存在 → exit 2", r.returncode == 2, r.stdout)

        print()
        print("=" * 70)
        print("2. 提示词")
        print("=" * 70)
        prompt = root / "prompt.md"
        r = run("prompt", "-o", str(prompt), "--pages", "16")
        text = prompt.read_text(encoding="utf-8") if prompt.is_file() else ""
        check("prompt 生成", r.returncode == 0 and "视觉主角" in text, text[:80])
        check("禁止空话的规则在里面", "没有坐标的话" in text or "不许说" in text)

        print()
        print("=" * 70)
        print("3. 记录与校验")
        print("=" * 70)
        labels = root / "labels.jsonl"
        r = run("record", "--deck", "a.pptx", "--page", "P03", "--scores", "2,3,2,3,3",
                "--issues", "右侧空|底部色块无关联", "--evidence", "左列三行", "-o", str(labels))
        check("record 成功", r.returncode == 0 and labels.is_file(), r.stdout)
        row = json.loads(labels.read_text(encoding="utf-8").splitlines()[0])
        check("均分算对（2.6）", row["mean"] == 2.6, str(row["mean"]))
        check("issues 拆成两条", len(row["issues"]) == 2, str(row["issues"]))
        r = run("record", "--deck", "a", "--page", "P1", "--scores", "2,3", "-o", str(labels))
        check("分数个数不对 → exit 2", r.returncode == 2, r.stdout)
        r = run("record", "--deck", "a", "--page", "P1", "--scores", "9,3,3,3,3", "-o", str(labels))
        check("越界分数 → exit 2", r.returncode == 2, r.stdout)

        print()
        print("=" * 70)
        print("4. 门禁（三种情况）")
        print("=" * 70)
        missing = root / "missing.jsonl"
        r = run("gate", "--deck", "a.pptx", "--labels", str(missing))
        check("没评审 → exit 3（不能当通过）", r.returncode == 3, r.stdout + r.stderr)

        good_deck = root / "good.pptx"
        good = root / "good.jsonl"
        write_labels(good, good_deck, [4.4, 4.2, 4.0, 4.6])
        r = run("gate", "--deck", str(good_deck), "--labels", str(good))
        check("全 ≥4 → exit 0", r.returncode == 0, r.stdout + r.stderr)

        bad_deck = root / "bad.pptx"
        bad = root / "bad.jsonl"
        write_labels(bad, bad_deck, [4.4, 2.6, 4.0, 4.2])
        r = run("gate", "--deck", str(bad_deck), "--labels", str(bad))
        check("有页 <3 → exit 2", r.returncode == 2, r.stdout)
        check("报错带页码", "第02页" in r.stderr, r.stderr)

        low_deck = root / "low.pptx"
        low = root / "low.jsonl"
        write_labels(low, low_deck, [3.2, 3.4, 3.0, 3.6])
        r = run("gate", "--deck", str(low_deck), "--labels", str(low))
        check("均分 <4 → exit 2", r.returncode == 2, r.stderr)

        r = run("gate", "--deck", str(root / "别的稿.pptx"), "--labels", str(good))
        check("别的稿的记录不算数 → exit 3", r.returncode == 3, r.stdout + r.stderr)

        # 新契约：记录必须绑定成稿指纹 —— 成稿改了，旧记录作废
        make_deck(good_deck, pages=5)
        r = run("gate", "--deck", str(good_deck), "--labels", str(good))
        check("成稿改过 → 旧记录作废（exit 3）", r.returncode == 3, r.stdout + r.stderr)

        print()
        print("=" * 70)
        print("5. 汇总报告")
        print("=" * 70)
        r = run("report", "--labels", str(good))
        check("report 出均分与结论", "均分" in r.stdout and ("可交付" in r.stdout or "需修" in r.stdout), r.stdout)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
