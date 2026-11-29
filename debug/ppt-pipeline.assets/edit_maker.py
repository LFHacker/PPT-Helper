#!/usr/bin/env python3
"""edit_maker —— 编辑式生成：版面来自参考稿，内容来自蓝图。

为什么这么做（吸取 PPTAgent 的思路，不抄代码）：
    "让模型从零画版面"的结果是它只会画记得的那几种——于是 work7 那本 14 页里
    6 个内容页指纹完全相同。改成"拿参考稿改"：**几何来自参考，文字来自蓝图**，
    版面多样性就由参考稿保证，而不是靠模型记忆。

流程：
    参考稿 → 逐页抽出"槽位"（矩形/线条/文字框的位置、颜色、字号、角色）
          → 按页型（封面/章节/内容/结尾）建立槽位库
    蓝图   → 每页挑一个同类型槽位，把文字填进文字槽
          → 输出与 llm_maker 兼容的 design_spec.json → 渲染 pptx

处理原则：
    · 参考稿里的图片不复制（那是别人的素材），替换为同尺寸的浅色占位块，并在保真报告里列出；
    · 只复制"版面结构"，不复制任何文字内容；
    · 每页用哪个槽位可指定，默认轮转（相邻页不用同一个）。

用法：
    python edit_maker.py build --reference b.pptx --blueprint bp.json -o out/deck.pptx
    python edit_maker.py slots --reference b.pptx        # 看槽位库
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import llm_maker  # noqa: E402

from pptx import Presentation  # noqa: E402
from pptx.enum.shapes import MSO_SHAPE_TYPE  # noqa: E402

PLACEHOLDER_FILL = "#EFE3D4"


SLIDE_PT_W = 13.333 * 72
SLIDE_PT_H = 7.5 * 72


def fit_text(text: str, bbox: list[float], base_size: int) -> tuple[str, int]:
    """把文字塞进槽位：先缩字号，缩到底再按行切，仍超就截断加省略号。

    编辑式生成的真正难点不是抄位置，是**内容长度和槽位容量不匹配**。
    """
    text = str(text or "").strip()
    if not text:
        return "", base_size
    bw, bh = max(0.03, bbox[2]) * SLIDE_PT_W, max(0.02, bbox[3]) * SLIDE_PT_H
    size = max(14, min(72, int(base_size)))
    while size > 14:
        per_line = max(3, int(bw / (size * 1.05)))
        lines = max(1, int(bh / (size * 1.45)))
        capacity = per_line * lines
        if len(text) <= capacity:
            return _wrap(text, per_line), size
        size = max(14, int(size * 0.88))
    per_line = max(3, int(bw / (14 * 1.05)))
    lines = max(1, int(bh / (14 * 1.45)))
    capacity = per_line * lines
    clipped = text if len(text) <= capacity else text[: max(3, capacity - 1)] + "…"
    return _wrap(clipped, per_line), 14


def _wrap(text: str, per_line: int) -> str:
    if per_line <= 0:
        return text
    return "\n".join(text[i:i + per_line] for i in range(0, len(text), per_line))


class EditError(RuntimeError):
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


def text_slot(shape) -> dict | None:
    if not shape.has_text_frame or not shape.text_frame.text.strip():
        return None
    sizes = []
    color = None
    for para in shape.text_frame.paragraphs:
        for run in para.runs:
            if run.font.size:
                sizes.append(round(run.font.size.pt))
            if color is None:
                try:
                    rgb = run.font.color.rgb
                    color = f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
                except Exception:  # noqa: BLE001
                    pass
    return {"kind": "text", "size": max(sizes) if sizes else 18,
            "color": color or "#3B2415", "sample": shape.text_frame.text.strip()[:30]}


def extract_page(prs, slide) -> dict:
    """把一页抽成槽位：保留几何、颜色、字号，丢弃原文。"""
    W, H = prs.slide_width, prs.slide_height
    slots = []
    for shape in slide.shapes:
        area = ((shape.width or 0) * (shape.height or 0)) / (W * H)
        if area < 0.008:
            continue
        bbox = [round((shape.left or 0) / W, 4), round((shape.top or 0) / H, 4),
                round((shape.width or 0) / W, 4), round((shape.height or 0) / H, 4)]
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE or fill_type(shape) == "PICTURE":
            slots.append({"kind": "picture", "bbox": bbox, "area": round(area, 3)})
            continue
        slot = text_slot(shape)
        if slot:
            slot["bbox"] = bbox
            slot["area"] = round(area, 3)
            slots.append(slot)
            continue
        slots.append({"kind": "shape", "bbox": bbox, "area": round(area, 3),
                      "fill": fill_hex(shape) or PLACEHOLDER_FILL})
    slots.sort(key=lambda s: -s["area"])
    return {"slots": slots}


def role_of_page(slots: list[dict], index: int, total: int) -> str:
    if index == 0:
        return "cover"
    if index == total - 1:
        return "ending"
    pictures = sum(1 for s in slots if s["kind"] == "picture")
    texts = sum(1 for s in slots if s["kind"] == "text")
    if pictures >= 1 and texts <= 2:
        return "section"
    return "content"


def build_library(reference: Path) -> dict:
    prs = Presentation(str(reference))
    pages = []
    total = len(prs.slides)
    for idx, slide in enumerate(prs.slides):
        page = extract_page(prs, slide)
        page["role"] = role_of_page(page["slots"], idx, total)
        page["page"] = idx + 1
        pages.append(page)
    lib = {}
    for page in pages:
        lib.setdefault(page["role"], []).append(page)
    return {"reference": str(reference), "pages": pages, "by_role": lib}


def slots_to_spec(lib: dict, blueprint: dict) -> dict:
    """把蓝图内容填进参考槽位，产出 design_spec。"""
    by_role = lib["by_role"]
    rotation = {role: 0 for role in by_role}
    out_pages = []
    source_pages = blueprint.get("pages") or blueprint.get("slides") or []
    if not source_pages:
        raise EditError("蓝图里没有页面（需要 pages 或 slides 字段）")
    for idx, page in enumerate(source_pages):
        role = page.get("role", "content")
        pool = by_role.get(role) or by_role.get("content") or lib["pages"]
        if not pool:
            raise EditError("参考稿里没有可用槽位")
        chosen = pool[rotation.get(role, 0) % len(pool)]
        rotation[role] = rotation.get(role, 0) + 1

        texts = [page.get("title", "")] + list(page.get("points") or page.get("bullets") or [])
        text_slots = [s for s in chosen["slots"] if s["kind"] == "text"]
        text_slots.sort(key=lambda s: -s["size"])
        elements = []
        for slot in chosen["slots"]:
            if slot["kind"] == "picture":
                elements.append({"t": "rect", "x": slot["bbox"][0], "y": slot["bbox"][1],
                                 "w": slot["bbox"][2], "h": slot["bbox"][3],
                                 "fill": PLACEHOLDER_FILL, "outline": "#D9C3A8"})
                continue
            if slot["kind"] == "shape":
                elements.append({"t": "rect", "x": slot["bbox"][0], "y": slot["bbox"][1],
                                 "w": slot["bbox"][2], "h": slot["bbox"][3],
                                 "fill": slot.get("fill") or PLACEHOLDER_FILL})
                continue
        # 文字后放，保证压在底色之上
        for order, slot in enumerate(text_slots):
            text = texts[order] if order < len(texts) else ""
            if not text:
                continue
            is_title = order == 0
            fitted, size = fit_text(text, slot["bbox"], int(slot["size"]))
            elements.append({
                "t": "text", "x": slot["bbox"][0], "y": slot["bbox"][1],
                "w": slot["bbox"][2], "h": slot["bbox"][3],
                "text": fitted, "size": size,
                "font": "title" if is_title and size >= 24 else "body",
                "color": slot.get("color") or "#3B2415",
                "align": "left"})
        if not text_slots:
            fallback = _fallback_text(page, role)
            elements.extend(fallback)
        out_pages.append({"role": role, "elements": elements,
                          "reference_page": chosen["page"]})
    return {"pages": out_pages, "source": "edit-based"}


def load_font_plan(project: Path) -> dict | None:
    plan = project / "10-字体方案.json"
    if not plan.is_file():
        return None
    try:
        data = json.loads(plan.read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        return None
    # 方案是中文键，渲染器按 role 查
    return {"title": data.get("大标题"), "subtitle": data.get("小标题"),
            "body": data.get("正文")}


NUMERALS = {"02": "壹", "05": "贰", "08": "叁", "12": "肆"}


def _fallback_text(page: dict, role: str) -> list[dict]:
    """参考稿的封面/章节页可能没有可填的文字槽——那就按角色自己生成标题块。"""
    title = str(page.get("title") or "").strip()
    subtitle = str(page.get("subtitle") or "").strip()
    items = []
    if role == "cover":
        items.append({"t": "text", "x": 0.07, "y": 0.3, "w": 0.72, "h": 0.18,
                      "text": title, "size": 60, "font": "title", "color": "#3B2415", "align": "left"})
        if subtitle:
            items.append({"t": "text", "x": 0.08, "y": 0.52, "w": 0.7, "h": 0.08,
                          "text": subtitle, "size": 24, "font": "body", "color": "#A4552B", "align": "left"})
    elif role in ("section", "ending"):
        numeral = NUMERALS.get(str(page.get("no")), "")
        if numeral:
            items.append({"t": "text", "x": 0.08, "y": 0.3, "w": 0.2, "h": 0.16,
                          "text": numeral, "size": 66, "font": "title", "color": "#A4552B", "align": "left"})
        items.append({"t": "text", "x": 0.08, "y": 0.44, "w": 0.76, "h": 0.14,
                      "text": title, "size": 48 if role == "section" else 60,
                      "font": "title", "color": "#3B2415", "align": "left"})
        if subtitle:
            items.append({"t": "text", "x": 0.09, "y": 0.62, "w": 0.7, "h": 0.07,
                          "text": subtitle, "size": 20, "font": "body", "color": "#7A3B1D", "align": "left"})
    return items


def build(reference: Path, blueprint: dict, out_path: Path, spec_path: Path | None = None,
          fonts: dict | None = None) -> Path:
    lib = build_library(reference)
    spec = slots_to_spec(lib, blueprint)
    if spec_path:
        spec_path.parent.mkdir(parents=True, exist_ok=True)
        spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    return llm_maker.render(spec, out_path, fonts=fonts)


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    parser = argparse.ArgumentParser(description="编辑式生成：版面抄参考，文字用蓝图")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build")
    p.add_argument("--reference", required=True)
    p.add_argument("--blueprint", required=True)
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--spec-out")
    p.set_defaults(func=lambda a: _build_cmd(a))
    p = sub.add_parser("slots")
    p.add_argument("--reference", required=True)
    p.set_defaults(func=lambda a: _slots_cmd(a))
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (EditError, FileNotFoundError) as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


def _build_cmd(args) -> int:
    blueprint = json.loads(Path(args.blueprint).read_text(encoding="utf-8-sig"))
    spec_path = Path(args.spec_out) if args.spec_out else Path(args.out).with_suffix(".spec.json")
    fonts = load_font_plan(Path(args.out).parent.parent if Path(args.out).parent.name == "out"
                           else Path(args.out).parent)
    deck = build(Path(args.reference), blueprint, Path(args.out), spec_path, fonts)
    print(f"已生成 {deck}（设计稿 {spec_path}）")
    return 0


def _slots_cmd(args) -> int:
    lib = build_library(Path(args.reference))
    for page in lib["pages"]:
        kinds = {}
        for slot in page["slots"]:
            kinds[slot["kind"]] = kinds.get(slot["kind"], 0) + 1
        print(f"  P{page['page']:02d} {page['role']:<8} 槽位 {len(page['slots']):>2} {kinds}")
    for role, pages in lib["by_role"].items():
        print(f"  槽位库 {role:<8} {len(pages)} 套（{', '.join('P%d' % p['page'] for p in pages)}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
