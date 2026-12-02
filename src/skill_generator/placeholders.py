# -*- coding: utf-8 -*-
"""
placeholders.py —— 占位符分配与元素读取的**唯一实现**（内容隔离基础件）

功能：
    1. 定义内容隔离占位符常量（【标题】/【副标题】/【正文】）；
    2. 提供 `get_attr()`：兼容 dataclass 与 dict 两种元素形态的统读入口
       （蓝图经 `Blueprint.to_dict()` / `from_json()` 后元素可能是 dict）；
    3. 提供 `assign_placeholders()`：按字号降序把「可编辑文本元素」映射到
       标题 / 副标题 / 正文占位符。

为什么独立成模块：
    此前同一套占位符分配逻辑在 `generator.py`（写 layout_spec.json）与
    `skill_md.py`（写 SKILL.md 表格）各实现了一份，且筛选条件不一致
    （后者未过滤空文本元素），导致**同一元素在规格 JSON 与 SKILL.md 中
    显示的角色可能不同**，AI 依据 SKILL.md 填内容时会错位。
    现在两份产物共用本模块，保证「规格 JSON 的 default_text」与
    「SKILL.md 占位示例列」严格一致。

契约（调用方须遵守）：
    - 元素顺序即排名次序的依据：同字号元素按传入顺序稳定排序，
      因此调用方必须传入**同一顺序**的元素序列（蓝图原生顺序）。
    - `assign_placeholders()` 只为可编辑元素返回条目；未命中时调用方
      一律回退 `PLACEHOLDER_BODY`（与骨架脚本的兜底行为一致）。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List

# 内容隔离占位符（防止 AI 照搬源模板示例文字）
PLACEHOLDER_TITLE: str = "【标题】"
PLACEHOLDER_SUBTITLE: str = "【副标题】"
PLACEHOLDER_BODY: str = "【正文】"

# 全部占位符（供残留检查等场景遍历使用）
ALL_PLACEHOLDERS: tuple = (PLACEHOLDER_TITLE, PLACEHOLDER_SUBTITLE, PLACEHOLDER_BODY)


def get_attr(obj: Any, key: str, default: Any = None) -> Any:
    """
    兼容读取属性：数据对象可能以 dataclass 或 dict 两种形态存在
    （from_json 反序列化后 geom / style / constraints 为 dict）。

    参数：
        obj: dataclass 对象或 dict（可为 None）。
        key (str): 属性名或键名。
        default: 属性不存在时返回的缺省值（默认 None）。

    返回值：
        对应值；obj 为 None 或键不存在时返回 default。
    """
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def element_font_size(element: Any) -> float:
    """
    读取元素代表字号（Pt），用于占位符排名。

    参数：
        element: 元素记录（ElementRecord 或 dict）。

    返回值：
        float: 字号（Pt）；无样式或未设置字号时返回 0.0（排到最后）。
    """
    style = get_attr(element, "style") or {}
    font = get_attr(style, "font") or {}
    return float(get_attr(font, "size") or 0)


def iter_elements(slide: Any) -> List[Any]:
    """
    取出单页的元素列表（兼容 SlideRecord 与 dict 两种形态）。

    参数：
        slide: 幻灯片记录（SlideRecord 或 dict）。

    返回值：
        List: 元素列表；无元素时返回空列表。
    """
    if isinstance(slide, dict):
        return list(slide.get("elements") or [])
    return list(getattr(slide, "elements", None) or [])


def assign_placeholders(slide_or_elements: Any) -> Dict[str, str]:
    """
    【核心】为该页可编辑文本元素分配占位符（【标题】/【副标题】/【正文】）。

    规则（与骨架脚本 build_pptx.py 的写入行为一一对应）：
        1. 候选集 = `is_editable` 为真**且** `default_text` 非空的元素；
        2. 候选按字号降序排列：最大 → 【标题】，次大 → 【副标题】，
           其余候选 → 【正文】；
        3. 可编辑但无文本的元素同样返回【正文】（骨架脚本写入时会回退正文），
           保证 SKILL.md 与 layout_spec.json 对每个元素都给出一致角色。

    参数：
        slide_or_elements: 幻灯片记录（SlideRecord / dict），
            或直接传入元素列表（List[ElementRecord] / List[dict]）。

    返回值：
        Dict[str, str]: 元素 id -> 占位符文本（仅含可编辑元素）。
    """
    # 1. 归一化输入：允许传幻灯片或元素列表
    if isinstance(slide_or_elements, (list, tuple)):
        elements: Iterable[Any] = slide_or_elements
    else:
        elements = iter_elements(slide_or_elements)

    mapping: Dict[str, str] = {}
    ranked: List[Any] = []
    for element in elements:
        # 仅可编辑元素参与（默认 True，与解析层语义一致）
        if not get_attr(element, "is_editable", True):
            continue
        element_id = get_attr(element, "id")
        if not element_id:
            continue
        # 无文本的可编辑元素不参与排名，直接给正文角色
        if not get_attr(element, "default_text"):
            mapping[element_id] = PLACEHOLDER_BODY
            continue
        ranked.append(element)

    # 2. 按字号降序稳定排序（同字号保持蓝图原始顺序）
    ranked.sort(key=element_font_size, reverse=True)
    for index, element in enumerate(ranked):
        element_id = get_attr(element, "id")
        if index == 0:
            mapping[element_id] = PLACEHOLDER_TITLE
        elif index == 1:
            mapping[element_id] = PLACEHOLDER_SUBTITLE
        else:
            mapping[element_id] = PLACEHOLDER_BODY
    return mapping
