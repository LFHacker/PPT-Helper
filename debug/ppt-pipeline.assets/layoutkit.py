#!/usr/bin/env python3
"""layoutkit —— 把一份好稿子的版面拆成"可复用配方"，并给出设计参数实测值。

为什么做这个：
「无模板 = 让模型自由发挥」是本项目最贵的一次错误。模型自由发挥时，只会用
最省事的构图（标题 + 细线 + 文字块），所以不管加多少约束，出来的都是同一张脸。
真解法是：**把标杆稿的版面变成可检索的配方**（槽位坐标、字号、图片比例、装饰件），
无模板时"检索同类页 → 按配方填"，而不是发明版面。

三个子命令：
    extract <参考稿.pptx> -o layout_recipes.json   拆配方
    stats   <参考稿.pptx>                          量出可执行的设计参数（字号阶梯/满版图比例/装饰密度）
    pick    --relation cause --role content        按内容关系检索配方

配方字段（坐标全部归一化到 0~1，与画布尺寸无关）：
    role       cover / section / content / ending
    structure  full-bleed / hero-left / hero-right / text-only …
    slots[]    {kind, bbox, font_px, chars, align}
    palette    该页主色（最多 3 个）
    decor      小面积装饰件数量（视觉母题）
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

HERE = Path(__file__).resolve().parent
DEFAULT_LIB = HERE / "layout_recipes.json"

# 结构 → 适合承载的内容关系（取自 logic_rules 的结构词表）
STRUCTURE_RELATIONS = {
    "full-bleed": ["open", "conclude"],
    "hero-left": ["evidence", "example", "deepen"],
    "hero-right": ["evidence", "example"],
    "text-only": ["parallel", "conclude"],
    "two-column": ["contrast"],
    "timeline": ["deepen", "cause"],
    "flow": ["cause", "deepen"],
}


class LayoutError(RuntimeError):
    """可预期失败"""


def fill_type(shape) -> str:
    try:
        return str(shape.fill.type).split(".")[-1].upper() if shape.fill.type is not None else "NONE"
    except Exception:  # noqa: BLE001
        return "NONE"


def fill_hex(shape) -> str | None:
    try:
        if shape.fill.type is None:
            return None
        rgb = shape.fill.fore_color.rgb
        return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
    except Exception:  # noqa: BLE001
        return None


def text_info(shape):
    """返回 (字数, 最大字号, 对齐方式)。"""
    chars, sizes = 0, []
    align = ""
    try:
        chars = len(shape.text_frame.text.strip())
        for paragraph in shape.text_frame.paragraphs:
            if paragraph.alignment is not None and not align:
                align = str(paragraph.alignment).split(".")[-1].lower()
            for run in paragraph.runs:
                if run.font.size:
                    sizes.append(round(run.font.size.pt))
    except Exception:  # noqa: BLE001
        pass
    return chars, (max(sizes) if sizes else 0), align


def normalize(shape, width, height) -> list[float]:
    """归一化到 0~1 并裁掉出血（真实稿常有大图超出画布）。"""
    x = (shape.left or 0) / width
    y = (shape.top or 0) / height
    w = (shape.width or 0) / width
    h = (shape.height or 0) / height
    x, y = max(0.0, min(x, 1.0)), max(0.0, min(y, 1.0))
    w, h = max(0.0, min(w, 1.0 - x)), max(0.0, min(h, 1.0 - y))
    return [round(x, 3), round(y, 3), round(w, 3), round(h, 3)]


def classify_slide(slide, width, height) -> dict:
    slots: list[dict] = []
    palette: list[str] = []
    decor = 0
    total_area = width * height

    for shape in slide.shapes:
        bbox = normalize(shape, width, height)
        area_ratio = max(bbox[2], 0) * max(bbox[3], 0)
        if area_ratio < 0.015:
            decor += 1
            continue
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE or fill_type(shape) == "PICTURE":
            slots.append({"kind": "image", "bbox": bbox, "area": round(area_ratio, 3)})
            continue
        if shape.has_text_frame and shape.text_frame.text.strip():
            chars, font_px, align = text_info(shape)
            slots.append({"kind": "text", "bbox": bbox, "area": round(area_ratio, 3),
                          "font_px": font_px, "chars": chars, "align": align})
            continue
        hex_color = fill_hex(shape)
        if hex_color and hex_color not in palette:
            palette.append(hex_color)
        slots.append({"kind": "block", "bbox": bbox, "area": round(area_ratio, 3)})

    slots.sort(key=lambda s: s["area"], reverse=True)

    # 结构判定
    images = [s for s in slots if s["kind"] == "image"]
    biggest = images[0] if images else (slots[0] if slots else None)
    structure = "text-only"
    if biggest:
        x, y, w, h = biggest["bbox"]
        if biggest["kind"] == "image" and w * h >= 0.80:
            structure = "full-bleed"
        elif biggest["kind"] == "image" and w * h >= 0.12:
            structure = "hero-left" if (x + w / 2) < 0.5 else "hero-right"
    texts = [s for s in slots if s["kind"] == "text"]
    if structure.startswith("hero") and len(texts) >= 2:
        # 判断文字在主视觉的另一侧
        hero = biggest
        hero_cx = hero["bbox"][0] + hero["bbox"][2] / 2
        text_cx = sum(t["bbox"][0] + t["bbox"][2] / 2 for t in texts) / len(texts)
        if (hero_cx < 0.5) == (text_cx < 0.5):
            structure = "text-overlay" if structure == "full-bleed" else structure

    chars_total = sum(t.get("chars", 0) for t in texts)
    fonts = sorted({t.get("font_px", 0) for t in texts if t.get("font_px")}, reverse=True)
    return {
        "structure": structure,
        "slots": slots[:10],
        "palette": palette[:3],
        "decor": decor,
        "chars": chars_total,
        "fonts": fonts,
    }


def guess_role(index: int, total: int, info: dict) -> str:
    if index == 1:
        return "cover"
    if index == total:
        return "ending"
    if info["structure"] == "full-bleed" or (info["chars"] < 40 and info["structure"] != "text-only"):
        return "section"
    return "content"


def extract(path: Path) -> dict:
    prs = Presentation(str(path))
    width, height = prs.slide_width, prs.slide_height
    recipes = []
    for i, slide in enumerate(prs.slides, 1):
        info = classify_slide(slide, width, height)
        recipes.append({
            "id": f"R{i:02d}",
            "source_slide": i,
            "role": guess_role(i, len(prs.slides), info),
            **info,
        })
    return {
        "_note": "从参考稿拆出的版面配方。坐标归一化 0~1；无模板时按此填槽，不许自由发挥。",
        "source": str(path),
        "slides": len(prs.slides),
        "recipes": recipes,
    }


def cmd_extract(args: argparse.Namespace) -> int:
    path = Path(args.reference)
    if not path.is_file():
        raise LayoutError(f"参考稿不存在：{path}")
    lib = extract(path)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(lib, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已拆出 {len(lib['recipes'])} 页配方 -> {out}")
    for r in lib["recipes"]:
        fonts = "/".join(str(f) for f in r["fonts"][:4]) or "-"
        print(f"  {r['id']} {r['role']:<8}{r['structure']:<12}槽位 {len(r['slots']):>2} "
              f"字数 {r['chars']:>3} 字号 {fonts:<16} 装饰 {r['decor']}")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    lib = extract(Path(args.reference))
    recipes = lib["recipes"]
    total = len(recipes)
    full = sum(1 for r in recipes if r["structure"] == "full-bleed")
    hero = sum(1 for r in recipes if r["structure"].startswith("hero"))
    text_only = sum(1 for r in recipes if r["structure"] == "text-only")
    fonts = [f for r in recipes for f in r["fonts"]]
    decor = [r["decor"] for r in recipes]
    chars = [r["chars"] for r in recipes if r["role"] == "content"]

    print("=" * 76)
    print(f"{Path(args.reference).name}　{total} 页的实测设计参数")
    print("=" * 76)
    print(f"满版图页        {full} 页（{full / total:.0%}）—— 用来打断文字流，是节奏不是装饰")
    print(f"主视觉页        {hero} 页（{hero / total:.0%}）")
    print(f"纯文字页        {text_only} 页（{text_only / total:.0%}）")
    print(f"每页装饰件      中位 {statistics.median(decor):.0f} 个，范围 {min(decor)}~{max(decor)}")
    if chars:
        print(f"内容页上屏字数  中位 {statistics.median(chars):.0f}，范围 {min(chars)}~{max(chars)}")
    if fonts:
        uniq = sorted(set(fonts), reverse=True)
        print(f"全篇字号         {uniq}")
        gaps = [round(a / b, 2) for a, b in zip(uniq, uniq[1:]) if b]
        print(f"相邻字号级差     中位 {statistics.median(gaps):.2f}×  （最小 {min(gaps)}× 最大 {max(gaps)}×）")
        print(f"正文最小字号     {min(uniq)}pt —— 小于这个就要怀疑在硬塞")
    para = HERE / "design_params.json"
    params = {
        "source": Path(args.reference).name,
        "pages": total,
        "full_bleed_pages": full,
        "full_bleed_ratio": round(full / total, 3),
        "hero_pages": hero,
        "text_only_pages": text_only,
        "decor_median": statistics.median(decor),
        "content_chars_median": statistics.median(chars) if chars else 0,
        "content_chars_range": [min(chars), max(chars)] if chars else [],
        "font_ladder": uniq if fonts else [],
        "font_gap_median": round(statistics.median(gaps), 2) if fonts and len(fonts) > 1 else 0,
        "min_body_font_px": min(uniq) if fonts else 0,
    }
    para.write_text(json.dumps(params, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n已写 {para}")
    return 0


def load_lib(path: Path) -> dict:
    if not path.is_file():
        raise LayoutError(f"配方库不存在：{path}（先跑 extract）")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def cmd_pick(args: argparse.Namespace) -> int:
    lib = load_lib(Path(args.library) if args.library else DEFAULT_LIB)
    candidates = lib["recipes"]
    if args.role:
        pool = [r for r in candidates if r["role"] == args.role]
        candidates = pool or candidates
    if args.relation:
        want = STRUCTURE_RELATIONS
        liked = {k for k, rels in want.items() if args.relation in rels}
        candidates = [r for r in candidates if r["structure"] in liked] or candidates
    if not candidates:
        raise LayoutError("没有匹配的配方")
    top = candidates[: args.count]
    if args.json:
        print(json.dumps(top, ensure_ascii=False, indent=2))
        return 0
    print(f"匹配 {len(candidates)} 条，取前 {len(top)}：\n")
    for r in top:
        fonts = "/".join(str(f) for f in r["fonts"][:4]) or "-"
        print(f"{r['id']} {r['role']} / {r['structure']}　槽位 {len(r['slots'])}　字号 {fonts}")
        for slot in r["slots"][:6]:
            kind = slot["kind"]
            x, y, w, h = slot["bbox"]
            extra = ""
            if kind == "text":
                extra = f"  字号{slot.get('font_px')}pt 字数{slot.get('chars')}"
            print(f"    {kind:<6} x={x:.2f} y={y:.2f} w={w:.2f} h={h:.2f}{extra}")
        print()
    print("用法：选一条 recipe，把它的 slots 当骨架填内容；坐标按画布等比换算。")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="版式配方库：把好稿拆成可复用配方")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("extract", help="从参考稿拆配方")
    p.add_argument("reference")
    p.add_argument("-o", "--out", default=str(DEFAULT_LIB))
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("stats", help="量出可执行的设计参数")
    p.add_argument("reference")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("pick", help="按角色/关系检索配方")
    p.add_argument("--role", choices=["cover", "section", "content", "ending"])
    p.add_argument("--relation", help="open/evidence/deepen/cause/contrast/turn/parallel/conclude")
    p.add_argument("--count", type=int, default=3)
    p.add_argument("--library")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pick)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except LayoutError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
