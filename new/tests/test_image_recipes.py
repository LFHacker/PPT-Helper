#!/usr/bin/env python3
"""配方门禁自检（IMAGE-R1/R2/R3）：点卡片、单图页、使用率。

背景：`imagefind necessity` 只管"该不该有图"，不管"怎么摆"。
`imageplan.py` 生成配方（background_full / point_cards / split_side / no_photo），
`imagefind check` 按配方验收 —— 本文件验证这层验收真的会拦。

用法：python new/tests/test_image_recipes.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
IMF = REPO / "new" / "imagefind" / "imagefind.py"
PLANNER = REPO / "docs" / "skills" / "ppt-pipeline.assets" / "imageplan.py"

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


def run_case(tmp: Path, items: list[dict], sources: list[dict]) -> tuple[int, str]:
    (tmp / "images").mkdir(exist_ok=True)
    (tmp / "plan.json").write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
    for s in sources:
        p = tmp / "images" / s["filename"]
        if not p.is_file():
            p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
    (tmp / "images" / "image_sources.json").write_text(
        json.dumps({"items": sources}, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run([sys.executable, str(IMF), "check", "--plan", str(tmp / "plan.json"),
                        "--images", str(tmp / "images")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def photo(slide: str, name: str) -> dict:
    return {"slide": slide, "filename": name, "provider": "wikimedia",
            "license_name": "CC0", "license_tier": "no-attribution"}


def icon(slide: str, name: str) -> dict:
    return {"slide": slide, "filename": name, "provider": "icon/local",
            "license_name": "内置图标", "license_tier": "no-attribution"}


def main() -> int:
    print("=" * 66)
    print("1. 配方生成器：预算要收敛（不能算出几十个图位）")
    print("=" * 66)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        blueprint = {"slides": []}
        blueprint["slides"].append({"no": "01", "role": "cover", "title": "封面", "bullets": []})
        for i in range(2, 15):
            blueprint["slides"].append({
                "no": f"{i:02d}", "role": "content", "title": f"内容页{i}",
                "bullets": ["密", "山", "马", "火"] if i % 3 == 0 else [f"第{i}个要点的一段说明文字"],
            })
        bp = root / "bp.json"
        bp.write_text(json.dumps(blueprint, ensure_ascii=False), encoding="utf-8")
        out = root / "plan.json"
        r = subprocess.run([sys.executable, str(PLANNER), "plan", "--blueprint", str(bp),
                            "--out", str(out)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        check("imageplan 跑通", r.returncode == 0, r.stdout + r.stderr)
        if out.is_file():
            items = json.loads(out.read_text(encoding="utf-8"))["items"]
            slots = sum(i["image_slots"] for i in items)
            content = [i for i in items if i["recipe"] != "background_full"]
            cards = [i for i in content if i["recipe"] == "point_cards"]
            check("图位总量受控（≤ 页数×2）", slots <= len(items) * 2, f"{slots} 个图位")
            check("点卡片不超过内容页 1/3", len(cards) <= max(1, len(content) // 3),
                  f"{len(cards)} / {len(content)}")
            with_img = [i for i in content if i["needs_image"]]
            rate = len(with_img) / len(content) if content else 0
            check("内容页图页率落在 35%~60%（±5%）", 0.30 <= rate <= 0.65, f"{rate:.0%}")

    print()
    print("=" * 66)
    print("2. 点卡片：2/3 点位必须落实（照片或图标）")
    print("=" * 66)
    with tempfile.TemporaryDirectory() as tmp:
        code, out = run_case(Path(tmp), [{"slide": "01", "recipe": "point_cards",
                                          "image_slots": 4, "needs_image": True}],
                             [photo("01", "a.jpg")])
        check("4 点位只落实 1 个 → error", code == 2 and "点卡片" in out, out)
    with tempfile.TemporaryDirectory() as tmp:
        code, out = run_case(Path(tmp), [{"slide": "01", "recipe": "point_cards",
                                          "image_slots": 4, "needs_image": True}],
                             [photo("01", "a.jpg"), photo("01", "b.jpg"), icon("01", "c.png")])
        check("照片 + 图标凑够 3/4 → 不再报点卡片", "点卡片" not in out, out)

    print()
    print("=" * 66)
    print("3. 单图页空着必须报；使用率两头都要提示")
    print("=" * 66)
    with tempfile.TemporaryDirectory() as tmp:
        code, out = run_case(Path(tmp), [{"slide": "02", "recipe": "split_side",
                                          "image_slots": 1, "needs_image": True}], [])
        check("split_side 没落实 → error", code == 2 and "split_side" in out, out)
        check("配图率 0% → 提示偏低", "偏低" in out, out)
    with tempfile.TemporaryDirectory() as tmp:
        items = [{"slide": f"{i:02d}", "recipe": "split_side", "image_slots": 1,
                  "needs_image": True} for i in range(1, 5)]
        code, out = run_case(Path(tmp), items, [photo(f"{i:02d}", f"{i}.jpg") for i in range(1, 5)])
        check("配图率 100% → 提示偏高", "偏高" in out, out)

    print()
    print("=" * 66)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 66)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
