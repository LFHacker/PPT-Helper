#!/usr/bin/env python3
"""ai_smell 自检：像素通道 + 结构通道。

已知答案（本项目实测基准）：
  · 标杆 B：留白 51.6 / 彩色 29.0 / 强彩 19.1 / 饱和 62 / 簇 2 / 一致度 95.5 → 命中 0
  · 我们的产出：留白 30.4 / 饱和 100 → 命中"留白率""强彩饱和度"
  · 普通 C2：一致度 83.3 → 命中"一致度"
本测试用合成图验证判据方向，不依赖那些原始文件（换机器也能跑）。

用法：python new/tests/test_ai_smell.py
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL_DIR = HERE.parent / "aismell"
TOOL = TOOL_DIR / "ai_smell.py"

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


def load_tool():
    spec = importlib.util.spec_from_file_location("ai_smell", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["ai_smell"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def make_page(path: Path, color, size=(900, 506)):
    from PIL import Image
    Image.new("RGB", size, color).save(path)


def main() -> int:
    m = load_tool()

    print("=" * 70)
    print("1. 纯白页：留白接近 100%、没有强彩")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for i in range(3):
            make_page(folder / f"p{i}.png", (255, 255, 255))
        deck, pages = m.analyze_pixels(folder)
        check("纯白页留白 ≈100", deck["blank_pct"] >= 99, str(deck))
        check("纯白页强彩 ≈0", deck["strong_pct"] <= 1, str(deck))
        check("纯白页没有色相簇", deck["clusters"] == 0, str(deck))

    print()
    print("=" * 70)
    print("2. 纯红页：强彩拉满、饱和度 100（AI 味的典型数值）")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for i in range(3):
            make_page(folder / f"p{i}.png", (255, 0, 0))
        deck, _ = m.analyze_pixels(folder)
        check("纯色页强彩 ≈100", deck["strong_pct"] >= 95, str(deck))
        check("纯色页饱和度 ≈100", deck["sat_median"] >= 95, str(deck))
        check("纯色页留白 ≈0", deck["blank_pct"] <= 1, str(deck))

    print()
    print("=" * 70)
    print("3. 色相一致度：同一色相高，跨色相低")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for i in range(4):
            make_page(folder / f"red{i}.png", (230, 80, 40))
            make_page(folder / f"orange{i}.png", (240, 140, 30))
        deck, _ = m.analyze_pixels(folder)
        check("暖色系同族 → 一致度高（≥90）", deck["consistency"] >= 90, str(deck))

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for i in range(3):
            make_page(folder / f"red{i}.png", (230, 30, 30))
            make_page(folder / f"blue{i}.png", (30, 60, 230))
        deck, _ = analyze_mixed = m.analyze_pixels(folder)
        check("红蓝各半 → 一致度约 50%", 40 <= deck["consistency"] <= 60, str(deck))

    print()
    print("=" * 70)
    print("4. 命中判定与出口码")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for i in range(3):
            make_page(folder / f"p{i}.png", (255, 255, 255))
        deck, _ = m.analyze_pixels(folder)
        # 纯白页留白 100% > 75% 上限 → 应命中"留白率"
        hits = [rule["name"] for key, rule in m.PIXEL_RULES.items()
                if not (rule["range"][0] <= deck[key] <= rule["range"][1])]
        check("纯白稿命中留白率", "留白率" in hits, str(hits))
        r = run("pixels", str(folder))
        check("有命中 → exit 3", r.returncode == 3, str(r.returncode))
        check("报告里写出命中项", "像素通道命中" in r.stdout, r.stdout[:200])

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        # 造一份"接近标杆"的：留白多、彩色中等、饱和不拉满
        from PIL import Image, ImageDraw
        for i in range(3):
            img = Image.new("RGB", (900, 506), (252, 250, 247))
            draw = ImageDraw.Draw(img)
            draw.rectangle([60, 60, 500, 300], fill=(214, 150, 96))
            draw.rectangle([540, 60, 840, 200], fill=(232, 200, 160))
            img.save(folder / f"p{i}.png")
        deck, _ = m.analyze_pixels(folder)
        check("接近标杆的稿 → 一致度高", deck["consistency"] >= 90, str(deck))
        check("接近标杆的稿 → 留白在合理区间", 40 <= deck["blank_pct"] <= 75, str(deck))

    print()
    print("=" * 70)
    print("5. 结构通道：阈值表可读、报告能跑")
    print("=" * 70)
    r = run("rules")
    check("rules 能打印阈值", r.returncode == 0 and "AI-01" in r.stdout, r.stdout[:200])
    check("阈值里标了依据", "她" in r.stdout, r.stdout[:200])
    r = run("pixels", str(HERE / "不存在"))
    check("目录不存在 → exit 2", r.returncode == 2)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
