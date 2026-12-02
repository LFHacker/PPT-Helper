# -*- coding: utf-8 -*-
"""
visual_dna.py —— 模板视觉风格 DNA 提取（让程序"感知"PPT 的气质）

功能：
    从模板 Blueprint 中自动提炼「视觉风格 DNA」，把一份 PPT 的
    "气质" 量化为结构化数据，供网页版 SKILL.md 作为强约束下发给 AI：
        - 主色板（出现频率最高的颜色）；
        - 渐变使用（哪些色标组合 + 角度被反复使用）；
        - 阴影使用（多少元素带阴影，立体化程度）；
        - 字体体系（主要字体、加粗占比、字号梯度）；
        - 文字密度（每页平均字数，衡量"字多字少"）；
        - 简约度（每页平均元素数，衡量"版面色块密度"）。

定位：
    这是"活的、有灵魂的智能引擎"的一环：程序不再死板地把模板元素
    逐条搬运进 Skill，而是先"读懂"这份 PPT 的风格偏好（渐变/阴影/
    字体分级/留白/简约），再把这些偏好写进 Skill，让任何 AI agent
    制作网页时都能复刻出同一气质，而非依赖人工总结。

说明：
    本模块只做"统计提炼 + 序列化"，不涉及 SKILL.md 文本组装
    （文本组装在 skill_generator.web_skill_md）。数据源自
    Blueprint（src.parser.blueprint），由解析流程保证已提取
    FillStyle（渐变 colors/angle）与 StyleRecord.shadow。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple

from .blueprint import Blueprint, ElementRecord


# 归并字号梯度的容差（Pt）：差值小于该值视为同一档字号
_FONT_SIZE_TOLERANCE: float = 1.5
# 顶部取色数量（主色板保留的颜色数）
_TOP_COLORS: int = 6
# 顶部取字体数量（字体体系保留的字体数）
_TOP_FONTS: int = 4
# 顶部取渐变数量（去重后保留的渐变样式数）
_TOP_GRADIENTS: int = 6
# 颜色频率阈值：出现次数低于该值的颜色不计入主色板（过滤噪点）
_COLOR_MIN_COUNT: int = 1
# 字号上限（Pt）：超过该值的字号视为超大装饰字（如 PART 01 巨型数字），
# 不进入"字号梯度"，避免污染正常层级参考
_FONT_SIZE_MAX: float = 96.0
# 内部主题字体占位符前缀（如 +mn-ea / +mn-lt），非真实字体名，需过滤
_THEME_FONT_PREFIX: str = "+"


@dataclass
class VisualDNA:
    """
    视觉风格 DNA 数据模型。

    功能：聚合模板 PPT 的风格量化指标，供 SKILL.md 渲染成
    强约束指导；可序列化为 dict / JSON。
    """
    slide_count: int = 0                                # 模板页数
    dominant_colors: List[Dict[str, Any]] = field(default_factory=list)  # 主色板 [{color,count}]
    gradients: List[Dict[str, Any]] = field(default_factory=list)  # 渐变样式 [{colors,angle,count}]
    shadow_count: int = 0                               # 带阴影的元素数
    shadow_ratio: float = 0.0                           # 阴影元素占比（0~1）
    shadow_examples: List[str] = field(default_factory=list)  # 阴影元素名示例（前若干条）
    fonts: List[Dict[str, Any]] = field(default_factory=list)  # 字体体系 [{name,count,bold_count}]
    font_size_scale: List[float] = field(default_factory=list)  # 字号梯度（升序，Pt）
    bold_ratio: float = 0.0                             # 加粗文本占比（0~1）
    avg_chars_per_slide: float = 0.0                    # 每页平均文字量（字符）
    max_chars_per_slide: int = 0                        # 单页最大文字量（字符）
    avg_elements_per_slide: float = 0.0                 # 每页平均元素数（简约度指标）

    def to_dict(self) -> Dict[str, Any]:
        """
        将视觉 DNA 序列化为 dict。

        返回值：
            Dict[str, Any]: 可 json.dumps 的字典。
        """
        return asdict(self)

    def to_json(self, indent: int = 2) -> str:
        """
        将视觉 DNA 序列化为 JSON 字符串。

        参数：
            indent (int): 缩进空格数，默认 2。

        返回值：
            str: JSON 字符串。
        """
        import json
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


def _iter_elements(blueprint: Blueprint):
    """
    遍历蓝图中的全部元素（母版锁定元素 + 各页元素）。

    参数：
        blueprint (Blueprint): 模板蓝图。

    返回值：
        生成器: 依次产出 ElementRecord 元素。
    """
    if blueprint.master is not None:
        yield from blueprint.master.locked_elements
    for slide in blueprint.slides:
        yield from slide.elements


def _grad_key(colors: List[str], angle: Optional[float]) -> Tuple[Tuple[str, ...], Optional[float]]:
    """
    生成渐变的去重键（色标序列 + 角度）。

    参数：
        colors (List[str]): 渐变填充色标列表。
        angle (Optional[float]): 渐变方向角度。

    返回值：
        Tuple[Tuple[str, ...], Optional[float]]: 去重键。
    """
    return (tuple(colors), round(angle) if angle is not None else None)


def extract_visual_dna(blueprint: Blueprint) -> VisualDNA:
    """
    【模块核心 API】从模板蓝图提取视觉风格 DNA。

    说明：
        遍历全部元素统计颜色 / 渐变 / 阴影 / 字体 / 字号 / 文字量 /
        元素数，按阈值过滤噪点后汇总为 VisualDNA。各统计口径：
            - 颜色：取 solid 与 gradient 全部色标，按出现频率排序；
            - 渐变：按 (色标序列, 角度) 去重，统计复用次数；
            - 阴影：统计 style.shadow 为 True 的元素及其占比；
            - 字体：按字体名统计出现次数与加粗次数；
            - 字号：收集全部字号并归并近似档，升序输出梯度；
            - 文字量：default_text 的字符总数按页平均；
            - 元素数：每页元素数按页平均。

    参数：
        blueprint (Blueprint): 模板蓝图。

    返回值：
        VisualDNA: 视觉风格 DNA 数据。
    """
    dna = VisualDNA(slide_count=len(blueprint.slides))
    # 统计容器
    color_counter: Counter = Counter()                  # 颜色 -> 次数
    grad_counter: Counter = Counter()                   # 渐变键 -> 次数
    grad_examples: Dict[Tuple, str] = {}                # 渐变键 -> 首个元素名（作示例）
    shadow_names: List[str] = []                        # 带阴影的元素名
    font_counter: Counter = Counter()                   # 字体名 -> 次数
    bold_counter: Counter = Counter()                   # 字体名 -> 加粗次数
    size_counter: Counter = Counter()                   # 字号 -> 次数
    total_chars: int = 0                                # 全部文字字符数
    total_slides = max(1, len(blueprint.slides))        # 分母（防除零）

    for el in _iter_elements(blueprint):
        # ---- 填充（solid / gradient 的颜色与渐变样式） ----
        fill = el.style.fill if el.style is not None else None
        if fill is not None:
            for color in fill.colors:
                if color:
                    color_counter[color] += 1
            if fill.type == "gradient" and fill.colors:
                key = _grad_key(fill.colors, fill.angle)
                grad_counter[key] += 1
                grad_examples.setdefault(
                    key, el.name or f"第{len(grad_examples) + 1}处渐变")
        # ---- 阴影 ----
        if el.style is not None and el.style.shadow:
            shadow_names.append(el.name or "（未命名元素）")
        # ---- 字体 / 字号 / 加粗 ----
        font = el.style.font if el.style is not None else None
        if font is not None:
            name = (font.name or "").strip()
            # 过滤 PPT 内部主题字体占位符（+mn-ea / +mn-lt 等非真实字体名）
            if name and not name.startswith(_THEME_FONT_PREFIX):
                font_counter[name] += 1
                if font.bold:
                    bold_counter[name] += 1
            # 只统计正常字号（超大装饰字不进梯度，避免污染层级参考）
            if font.size and 0 < font.size <= _FONT_SIZE_MAX:
                size_counter[font.size] += 1
        # ---- 文字量 ----
        if el.default_text:
            total_chars += len(el.default_text)

    # ---- 主色板（按频率降序取前 N 色） ----
    for color, count in color_counter.most_common(_TOP_COLORS):
        if count >= _COLOR_MIN_COUNT:
            dna.dominant_colors.append({"color": color, "count": count})

    # ---- 渐变样式（按复用次数降序） ----
    for key, count in grad_counter.most_common(_TOP_GRADIENTS):
        colors, angle = key
        dna.gradients.append({
            "colors": list(colors),
            "angle": angle,
            "count": count,
            "example": grad_examples.get(key, ""),
        })

    # ---- 阴影 ----
    total_elements = sum(1 for _ in _iter_elements(blueprint))
    dna.shadow_count = len(shadow_names)
    dna.shadow_ratio = (dna.shadow_count / total_elements) if total_elements else 0.0
    dna.shadow_examples = shadow_names[:5]

    # ---- 字体体系 ----
    for name, count in font_counter.most_common(_TOP_FONTS):
        dna.fonts.append({
            "name": name,
            "count": count,
            "bold_count": bold_counter.get(name, 0),
        })

    # ---- 字号梯度（归并近似档，升序） ----
    merged_sizes: List[float] = []
    for size, _count in sorted(size_counter.items()):
        size = float(size)
        # 若与已归并的最近一档接近则跳过（视为同档）
        if merged_sizes and abs(merged_sizes[-1] - size) <= _FONT_SIZE_TOLERANCE:
            continue
        merged_sizes.append(size)
    dna.font_size_scale = merged_sizes

    # ---- 文字密度 ----
    per_slide_chars = [0] * len(blueprint.slides)
    for idx, slide in enumerate(blueprint.slides):
        per_slide_chars[idx] = sum(
            len(el.default_text or "") for el in slide.elements)
    if per_slide_chars:
        dna.avg_chars_per_slide = round(
            sum(per_slide_chars) / len(per_slide_chars), 1)
        dna.max_chars_per_slide = max(per_slide_chars)

    # ---- 简约度 ----
    element_counts = [len(slide.elements) for slide in blueprint.slides]
    if element_counts:
        dna.avg_elements_per_slide = round(
            sum(element_counts) / len(element_counts), 1)

    # ---- 加粗占比 ----
    total_font_marks = sum(font_counter.values())
    total_bold = sum(bold_counter.values())
    dna.bold_ratio = (total_bold / total_font_marks) if total_font_marks else 0.0

    # 清除无效字段（无数据时置 None，保证 JSON 干净）
    if not dna.font_size_scale:
        dna.font_size_scale = []
    return dna
