"""从 Blueprint 提取供内容生成器使用的“骨架合同”。

合同把模板中的固定设计和可替换内容分开：调用 AI 的一方只能填写 slots，
不能重新设计导航、装饰、坐标或样式。输出保持 JSON 友好，能直接放入 Skill。
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any, Dict, List

from ..parser.blueprint import Blueprint, ElementRecord
from ..parser.visual_dna import extract_visual_dna


def _value(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _plain(value: Any) -> Any:
    """把 dataclass 转为 JSON 兼容的 dict，同时保留零值。"""
    return asdict(value) if is_dataclass(value) else value


def _slot_kind(element: ElementRecord) -> str | None:
    kind = _value(element, "type", "shape")
    if kind in {"picture", "image"}:
        return "image"
    if kind == "table":
        return "table"
    if _value(element, "default_text") is not None or kind in {"placeholder", "text"}:
        return "text"
    return None


def _role(element: ElementRecord, slot_kind: str) -> str:
    geom = _value(element, "geom")
    style = _value(element, "style")
    font = _value(style, "font") if style else None
    size = _value(font, "size", 0) or 0
    y = _value(geom, "y", 0) or 0
    if slot_kind == "image":
        return "image"
    if slot_kind == "table":
        return "table"
    if size >= 28 or y < 220:
        return "title"
    return "body"


def _element_spec(element: ElementRecord) -> Dict[str, Any]:
    return {
        "id": _value(element, "id"),
        "name": _value(element, "name"),
        "type": _value(element, "type"),
        "geom": _plain(_value(element, "geom")),
        "style": _plain(_value(element, "style")),
        "rotation": _value(element, "rotation"),
        "locked": bool(_value(element, "inherited", False)
                       or not _value(element, "is_editable", True)),
    }


def build_template_contract(blueprint: Blueprint) -> Dict[str, Any]:
    """生成可直接交给生成器的模板合同。

    每页包含 ``fixed_elements``（只能原样复用）和 ``slots``（唯一允许写入内容
    的位置）。这不是渲染器；它是生成前约束和生成后验收的共同数据源。
    """
    meta = blueprint.meta
    contract: Dict[str, Any] = {
        "version": 1,
        "template": _value(meta, "template_name"),
        "canvas": {
            "width": _value(meta, "slide_width"),
            "height": _value(meta, "slide_height"),
        },
        "visual_dna": extract_visual_dna(blueprint).to_dict(),
        "master_fixed_elements": [_element_spec(el) for el in
                                  (_value(blueprint.master, "locked_elements", []) or [])],
        "pages": [],
    }
    for index, slide in enumerate(blueprint.slides):
        page: Dict[str, Any] = {
            "page_index": index,
            "layout_type": _value(slide, "layout_type", "content_slide"),
            "background": _plain(_value(slide, "background")),
            "fixed_elements": [],
            "slots": [],
        }
        for element in _value(slide, "elements", []) or []:
            slot_kind = _slot_kind(element)
            locked = bool(_value(element, "inherited", False)
                          or not _value(element, "is_editable", True))
            if locked or slot_kind is None:
                page["fixed_elements"].append(_element_spec(element))
                continue
            constraints = _plain(_value(element, "constraints")) or {}
            page["slots"].append({
                "slot_id": _value(element, "id"),
                "name": _value(element, "name"),
                "kind": slot_kind,
                "role": _role(element, slot_kind),
                "geom": _plain(_value(element, "geom")),
                "style": _plain(_value(element, "style")),
                "constraints": constraints,
                "default_content": _value(element, "default_text"),
                "instruction": "只替换此槽位内容；不得改变坐标、尺寸或样式。",
            })
        contract["pages"].append(page)
    return contract
