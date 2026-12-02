# -*- coding: utf-8 -*-
"""
reporter.py —— PPT 分析报告生成模块

功能：
    将解析得到的 Blueprint 蓝图转换为人类可读的 Markdown 分析报告。
    报告以「页 -> 元素」为粒度，逐元素列出几何、字体、字号、颜色、
    填充、线条、阴影、容量约束、动画、切换效果等全方位数据，
    便于用户直接核对 PPT 被解析出了哪些内容。

说明：
    本模块只提供报告生成 API（generate_report），不承载流程逻辑；
    流程跑通见 runTest/parser_runTest.py。
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from .blueprint import AnimationRecord, Blueprint, ElementRecord, SlideRecord

# 模块级日志器
LOGGER = logging.getLogger(__name__)

# 元素类型枚举名 -> 中文描述（报告可读性）
_TYPE_CN: dict = {
    "placeholder": "占位符",
    "picture": "图片",
    "media": "媒体",
    "table": "表格",
    "chart": "图表",
    "group": "分组",
    "freeform": "自选图形",
    "textbox": "文本框",
    "shape": "形状",
}

# 填充类型枚举名 -> 中文描述
_FILL_CN: dict = {
    "solid": "纯色",
    "gradient": "渐变",
    "picture": "图片填充",
    "background": "背景",
    "none": "无",
}

# 媒体类型标识 -> 中文描述（报告可读性）
_MEDIA_KIND_CN: dict = {
    "video": "视频",
    "audio": "音频",
    "image": "图片",
    "icon": "图标",
}

# 文本内容在报告中的显示截断长度（避免报告因长文本过于臃肿）
_TEXT_LIMIT: int = 300


def _fmt_element_type(elem_type: str) -> str:
    """
    将元素类型英文标识转换为中文描述。

    参数：
        elem_type (str): 元素类型（如 placeholder / textbox）。

    返回值：
        str: 中文描述；未收录的类型原样返回。
    """
    return _TYPE_CN.get(elem_type, elem_type)


def _fmt_font(el: ElementRecord) -> str:
    """
    格式化元素文本字体信息为一行描述。

    参数：
        el (ElementRecord): 元素记录。

    返回值：
        str: 字体信息描述；无字体信息返回“无”。
    """
    font = el.style.font if el.style is not None else None
    if font is None:
        return "无"
    parts = [f"字体:{font.name or '默认'}"]
    if font.size is not None:
        parts.append(f"字号:{font.size}pt")
    if font.color:
        parts.append(f"颜色:{font.color}")
    parts.append("加粗" if font.bold else "常规")
    if font.italic:
        parts.append("斜体")
    if font.underline:
        parts.append("下划线")
    if font.strikethrough:
        parts.append("删除线")
    if font.spacing is not None:
        parts.append(f"字间距:{font.spacing}pt")
    if font.bullet:
        parts.append(f"项目符号(层级{font.lvl if font.lvl is not None else 0})")
    return "，".join(parts)


def _fmt_fill(el: ElementRecord) -> str:
    """
    格式化元素填充信息。

    参数：
        el (ElementRecord): 元素记录。

    返回值：
        str: 填充描述。
    """
    fill = el.style.fill if el.style is not None else None
    if fill is None or fill.type == "none":
        return "无填充"
    desc = _FILL_CN.get(fill.type, fill.type)
    if fill.colors:
        desc += f"，颜色:{','.join(fill.colors)}"
    if fill.angle is not None:
        desc += f"，渐变角度:{fill.angle}°"
    return desc


def _fmt_line(el: ElementRecord) -> str:
    """
    格式化元素线条（边框）信息。

    参数：
        el (ElementRecord): 元素记录。

    返回值：
        str: 线条描述；无边线返回“无”。
    """
    line = el.style.line if el.style is not None else None
    if line is None:
        return "无"
    desc = ""
    if line.color:
        desc += f"颜色:{line.color}"
    if line.width is not None:
        desc += ("" if not desc else "，") + f"线宽:{line.width}pt"
    return desc or "无"


def _fmt_shadow(el: ElementRecord) -> str:
    """
    格式化元素阴影信息。

    参数：
        el (ElementRecord): 元素记录。

    返回值：
        str: “有”或“无”。
    """
    if el.style is not None and el.style.shadow:
        return "有"
    return "无"


def _fmt_text(el: ElementRecord) -> str:
    """
    格式化元素默认文本内容（超长截断并换行转义）。

    参数：
        el (ElementRecord): 元素记录。

    返回值：
        str: 文本内容；无文本返回“无”。
    """
    if not el.default_text:
        return "无"
    # 将换行符转义为 \n，保证报告单行可读
    text = el.default_text.replace("\n", "\\n")
    if len(text) > _TEXT_LIMIT:
        return text[:_TEXT_LIMIT] + f"…（共{len(el.default_text)}字符，已截断）"
    return text


def _fmt_animation(anim: AnimationRecord) -> str:
    """
    格式化单条动画记录为可读描述（效果名与触发方式中英双语展示）。

    参数：
        anim (AnimationRecord): 动画记录。

    返回值：
        str: 动画描述文本。
    """
    parts = [f"作用于:{anim.target_id or '未知'}"]
    # 效果名：中文（英文），未收录中文时仅显示英文
    effect_display = anim.effect
    if anim.effect_cn:
        effect_display = f"{anim.effect_cn}（{anim.effect}）"
    parts.append(f"效果:{effect_display}")
    # 触发方式：中文（英文）
    if anim.trigger:
        trigger_display = anim.trigger
        if anim.trigger_cn:
            trigger_display = f"{anim.trigger_cn}（{anim.trigger}）"
        parts.append(f"触发:{trigger_display}")
    if anim.duration_ms is not None:
        parts.append(f"时长:{anim.duration_ms}ms")
    if anim.delay_ms:
        parts.append(f"延迟:{anim.delay_ms}ms")
    if anim.direction:
        parts.append(f"方向:{anim.direction}")
    return "，".join(parts)


def _fmt_asset_location(asset_key: Optional[str],
                        assets: Optional[Dict[str, str]]) -> str:
    """
    将资源键解析为报告可读的存放位置描述。

    说明：
        global_assets 中值为 "data:" 前缀的是 Base64 内嵌（自包含蓝图）；
        否则为相对输出根目录的 assets 路径（实体文件导出模式）。

    参数：
        asset_key (Optional[str]): 资源键（对应 global_assets 的键）。
        assets (Optional[Dict[str, str]]): 全局媒体资源字典。

    返回值：
        str: 存放位置描述；键不存在或字典为空返回“未知”。
    """
    if not asset_key or not assets:
        return "未知"
    value = assets.get(asset_key, "")
    if value.startswith("data:"):
        return "Base64 内嵌于蓝图 global_assets"
    return f"`{value}`（assets 实体文件，可复用）"


def _fmt_element(el: ElementRecord, index: int,
                 animations: Optional[List[AnimationRecord]] = None,
                 assets: Optional[Dict[str, str]] = None) -> str:
    """
    将单个元素记录格式化为 Markdown 小节文本。

    说明：
        元素自身的动画、媒体（视频/音频/图片/图标）信息直接内联在元素
        信息中展示，不再单独提取为页面级区块。

    参数：
        el (ElementRecord): 元素记录。
        index (int): 元素序号（从 1 开始）。
        animations (Optional[List[AnimationRecord]]): 当前页动画列表，
            用于按 target_id 匹配属于该元素的动画并内联展示。
        assets (Optional[Dict[str, str]]): 全局媒体资源字典（global_assets）。

    返回值：
        str: 元素的 Markdown 描述文本。
    """
    lines: List[str] = []
    # 元素标题：序号 + 类型 + 名称
    lines.append(f"### 元素 {index} [{_fmt_element_type(el.type)}] {el.name or el.id}")
    lines.append("")
    # 基础信息
    lines.append(f"- **ID**: `{el.id}`")
    lines.append(f"- **类型**: {_fmt_element_type(el.type)}（{el.type}）")
    lines.append(f"- **可编辑**: {'是' if el.is_editable else '否'}")
    lines.append(f"- **继承自母版**: {'是' if el.inherited else '否'}")
    # 几何信息
    g = el.geom
    if g is not None:
        lines.append(f"- **几何**: x={g.x}px, y={g.y}px, 宽={g.width}px, 高={g.height}px")
    # 文本样式
    lines.append(f"- **字体**: {_fmt_font(el)}")
    if el.style is not None and el.style.alignment:
        lines.append(f"- **对齐**: {el.style.alignment}")
    # 填充 / 线条 / 阴影
    lines.append(f"- **填充**: {_fmt_fill(el)}")
    lines.append(f"- **线条**: {_fmt_line(el)}")
    lines.append(f"- **阴影**: {_fmt_shadow(el)}")
    # 容量约束
    if el.constraints is not None:
        lines.append(f"- **容量约束**: 最大字符数={el.constraints.max_chars}，最大行数={el.constraints.max_lines}")
    # 默认文本
    lines.append(f"- **默认文本**: {_fmt_text(el)}")
    # 媒体信息（类型 + 资源位置）内联展示
    if el.media_kind:
        lines.append(f"- **媒体类型**: {_MEDIA_KIND_CN.get(el.media_kind, el.media_kind)}")
    if el.image_ref:
        lines.append(f"- **图片资源**: `{el.image_ref}`（{_fmt_asset_location(el.image_ref, assets)}）")
    if el.media_ref:
        lines.append(f"- **媒体资源**: `{el.media_ref}`（{_fmt_asset_location(el.media_ref, assets)}）")
    # 动画信息（按 target_id 匹配本元素，内联展示）
    el_animations: List[AnimationRecord] = [
        anim for anim in (animations or []) if anim.target_id == el.id
    ]
    if el_animations:
        lines.append("- **是否有动画**: 是")
        lines.append("- **动画详情**:")
        for anim in el_animations:
            lines.append(f"  - {_fmt_animation(anim)}")
    else:
        lines.append("- **是否有动画**: 否")
    # 表格结构
    if el.table is not None:
        lines.append(f"- **表格**: {el.table.get('rows')}行 × {el.table.get('cols')}列")
    lines.append("")
    return "\n".join(lines)


def _fmt_slide(slide: SlideRecord, page_no: int,
               assets: Optional[Dict[str, str]] = None) -> str:
    """
    将单页幻灯片记录格式化为 Markdown 章节文本。

    参数：
        slide (SlideRecord): 幻灯片记录。
        page_no (int): 页码（从 1 开始，报告展示用）。
        assets (Optional[Dict[str, str]]): 全局媒体资源字典（global_assets）。

    返回值：
        str: 该页的 Markdown 描述文本。
    """
    lines: List[str] = []
    lines.append(f"## 第 {page_no} 页（slide_id={slide.slide_id}）")
    lines.append("")
    lines.append(f"- **布局类型**: `{slide.layout_type}`")
    # 背景信息
    if slide.background:
        bg = slide.background
        desc = _FILL_CN.get(bg.get("type", ""), bg.get("type", "无"))
        if bg.get("colors"):
            desc += f"，颜色:{','.join(bg['colors'])}"
        lines.append(f"- **背景**: {desc}")
    else:
        lines.append("- **背景**: 无（继承默认）")
    # 切换效果（页面级，直接内联在本页信息处，不单独提取为页尾区块）
    if slide.transition is not None:
        tr = slide.transition
        parts = [f"类型:{tr.type or '无'}"]
        if tr.direction:
            parts.append(f"方向:{tr.direction}")
        if tr.duration_ms is not None:
            parts.append(f"时长:{tr.duration_ms}ms")
        if tr.advance_on_click is not None:
            parts.append(f"点击翻页:{'是' if tr.advance_on_click else '否'}")
        if tr.advance_after_ms is not None:
            parts.append(f"自动翻页:{tr.advance_after_ms}ms")
        lines.append(f"- **切换效果**: {'，'.join(parts)}")
    else:
        lines.append("- **切换效果**: 无")
    lines.append("")
    # 元素列表（动画、媒体信息随各元素内联展示）
    lines.append(f"- **元素数量**: {len(slide.elements)} 个")
    lines.append("")
    for idx, el in enumerate(slide.elements, start=1):
        lines.append(_fmt_element(el, idx, slide.animations, assets))
    return "\n".join(lines)


def generate_report(blueprint: Blueprint, report_path: str) -> str:
    """
    【模块核心 API】将蓝图生成人类可读的 Markdown 分析报告。

    参数：
        blueprint (Blueprint): 解析得到的模板蓝图。
        report_path (str): 报告文件输出路径（.md）。

    返回值：
        str: 实际写入的报告文件路径。
    """
    lines: List[str] = []
    # 报告标题与元信息
    meta = blueprint.meta
    template_name = meta.template_name if meta is not None else "未知模板"
    lines.append(f"# PPT 分析报告：{template_name}")
    lines.append("")
    lines.append(f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    # 全局概览
    lines.append("## 全局概览")
    lines.append("")
    if meta is not None:
        lines.append(f"- **页面尺寸**: {meta.slide_width}px × {meta.slide_height}px")
        if meta.theme_colors:
            lines.append(f"- **主题色板**: {', '.join(meta.theme_colors)}")
    total_elements = sum(len(s.elements) for s in blueprint.slides)
    lines.append(f"- **总页数**: {len(blueprint.slides)} 页")
    lines.append(f"- **元素总数**: {total_elements} 个")
    lines.append(f"- **媒体资源数**: {len(blueprint.global_assets)} 个")
    # 母版锁定元素（media 信息同样内联展示）
    if blueprint.master is not None and blueprint.master.locked_elements:
        lines.append("")
        lines.append("## 母版锁定元素（Logo / 页码 / 页脚，AI 不可修改）")
        lines.append("")
        for idx, el in enumerate(blueprint.master.locked_elements, start=1):
            lines.append(_fmt_element(el, idx, None, blueprint.global_assets))
    lines.append("")
    # 逐页详述（传入全局媒体资源字典，供媒体信息内联展示）
    for page_no, slide in enumerate(blueprint.slides, start=1):
        lines.append(_fmt_slide(slide, page_no, blueprint.global_assets))
    # 写入文件
    out = Path(report_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    LOGGER.info("分析报告已生成：%s", out)
    return str(out)
