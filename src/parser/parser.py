# -*- coding: utf-8 -*-
"""
parser.py —— PPT 模板解析引擎（静态解析层核心）

功能：
    这是 parser 模块的主入口。它基于 python-pptx 完成静态解析，
    并调用 theme / xml_extractor / media 等子模块补齐主题色板、
    切换效果、动画与媒体资源，最终输出统一的标准蓝图 Blueprint。

说明：
    本模块只提供解析 API（parse_pptx / save_blueprint），
    不承载任何“流程跑通”逻辑；流程验证见 runTest/parser_runTest.py。
    当前阶段（第一阶段）文本样式按段落聚合到元素粒度，
    逐段落细节可留待后续迭代扩展。
"""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn

from .blueprint import (
    Blueprint, ConstraintInfo, ElementRecord, FillStyle, FontStyle,
    GeomRecord, GlobalMeta, LineStyle, MasterRecord, SlideRecord, StyleRecord,
)
from .media import (
    detect_media_kind,
    export_media_shape,
    export_picture,
    media_shape_to_data_uri,
    picture_to_data_uri,
)
from .theme import extract_theme_colors, get_theme_color_list, resolve_scheme_color
from .xml_extractor import extract_animations, extract_transitions

# 模块级日志器
LOGGER = logging.getLogger(__name__)

# 单位换算：1 英寸 = 914400 EMU = 96 像素，故 1 像素 = 9525 EMU
EMU_PER_PX: int = 9525

# MSO_THEME_COLOR 枚举名 -> 主题色板键（resolve_scheme_color 使用）
# 说明：python-pptx 的 MSO_THEME_COLOR 除 dark/light 外，还有
# TEXT_1/TEXT_2（文本前景/后景色）、BACKGROUND_1/BACKGROUND_2（背景色）、
# ACCENT_1..6（强调色）、HYPERLINK/FOLLOWED_HYPERLINK（链接色）。
# 文本前景色 TEXT_1 对应主题色板 dk1（深色文本），余者同理映射。
_THEME_ENUM_TO_KEY: Dict[str, str] = {
    "dark_1": "dk1", "dark_2": "dk2",
    "light_1": "lt1", "light_2": "lt2",
    "text_1": "dk1", "text_2": "dk2",
    "background_1": "lt1", "background_2": "lt2",
    "accent_1": "accent1", "accent_2": "accent2",
    "accent_3": "accent3", "accent_4": "accent4",
    "accent_5": "accent5", "accent_6": "accent6",
    "hyperlink": "hlink", "followed_hyperlink": "folhlink",
}


def _px(emu: Optional[float]) -> Optional[float]:
    """
    将 EMU 长度转换为像素（96 DPI），保留两位小数。

    参数：
        emu (Optional[float]): EMU 数值。

    返回值：
        Optional[float]: 像素值；输入为 None 时返回 None。
    """
    if emu is None:
        return None
    return round(emu / EMU_PER_PX, 2)


def _color_to_hex(color, theme_colors: Dict[str, str]) -> Optional[str]:
    """
    将 python-pptx 的 ColorFormat 对象转换为十六进制色号。

    优先读取直接色（RGB）；若为主题色（schemeClr），则通过主题
    色板解析为真实色号。

    参数：
        color: python-pptx 的 ColorFormat 对象。
        theme_colors (Dict[str, str]): 主题色板映射。

    返回值：
        Optional[str]: 十六进制色号（#RRGGBB）；无法解析返回 None。
    """
    if color is None:
        return None
    # 直接色：color.rgb
    try:
        rgb = color.rgb
        return f"#{str(rgb)}"
    except Exception:
        pass
    # 主题色：color.theme_color
    try:
        theme_color = color.theme_color
    except Exception:
        theme_color = None
    if theme_color is None:
        return None
    raw = str(theme_color).split(".")[-1].split(" ")[0].lower()
    key = _THEME_ENUM_TO_KEY.get(raw, raw.replace("_", ""))
    return resolve_scheme_color(key, theme_colors)


def _classify_shape(shape) -> str:
    """
    根据 python-pptx 的形状类型枚举归类元素类型。

    参数：
        shape: python-pptx 形状对象。

    返回值：
        str: 元素类型（placeholder / picture / table / chart / group / textbox / shape...）。
    """
    st = shape.shape_type
    if st == MSO_SHAPE_TYPE.PLACEHOLDER:
        return "placeholder"
    if st == MSO_SHAPE_TYPE.PICTURE:
        return "picture"
    if st == MSO_SHAPE_TYPE.TABLE:
        return "table"
    if st == MSO_SHAPE_TYPE.CHART:
        return "chart"
    if st == MSO_SHAPE_TYPE.MEDIA:
        return "media"
    if st == MSO_SHAPE_TYPE.GROUP:
        return "group"
    if st == MSO_SHAPE_TYPE.FREEFORM:
        return "freeform"
    if st == MSO_SHAPE_TYPE.TEXT_BOX:
        return "textbox"
    return "shape"


def _is_locked_placeholder(shape) -> bool:
    """
    判断形状是否为“锁定型”占位符（页码 / 页脚 / 日期 / 页眉）。

    这类占位符内容固定，标记为不可编辑（is_locked），AI 不得修改。

    参数：
        shape: python-pptx 形状对象。

    返回值：
        bool: 是否为锁定型占位符。
    """
    try:
        pf = shape.placeholder_format
        ptype = pf.type
    except Exception:
        return False
    from pptx.enum.shapes import PP_PLACEHOLDER
    return ptype in (
        PP_PLACEHOLDER.SLIDE_NUMBER,
        PP_PLACEHOLDER.FOOTER,
        PP_PLACEHOLDER.DATE,
        PP_PLACEHOLDER.HEADER,
    )


def _run_font(run, theme_colors: Dict[str, str]) -> FontStyle:
    """
    解析单个文本 run 的字体属性。

    参数：
        run: python-pptx 的 Run 对象。
        theme_colors (Dict[str, str]): 主题色板映射。

    返回值：
        FontStyle: 该 run 的字体样式。
    """
    font = FontStyle()
    # 字体名称：优先拉丁字体，缺省时取东亚字体（a:ea）
    try:
        font.name = run.font.name
    except Exception:
        pass
    rpr = run._r.find(qn("a:rPr"))
    if rpr is not None:
        ea = rpr.find(qn("a:ea"))
        if ea is not None and ea.get("typeface") and not font.name:
            font.name = ea.get("typeface")
        # 删除线：strike 属性非 noStrike 即视为有删除线
        if rpr.get("strike") not in (None, "noStrike"):
            font.strikethrough = True
        # 字间距：spc 单位为 1/100 Pt
        spc = rpr.get("spc")
        if spc:
            try:
                font.spacing = round(float(spc) / 100, 2)
            except ValueError:
                pass
    # 字号
    try:
        size = run.font.size
        font.size = size.pt if size else None
    except Exception:
        pass
    # 颜色
    try:
        font.color = _color_to_hex(run.font.color, theme_colors)
    except Exception:
        pass
    # 加粗 / 倾斜 / 下划线
    for attr in ("bold", "italic", "underline"):
        try:
            setattr(font, attr, bool(getattr(run.font, attr)))
        except Exception:
            pass
    return font


def _parse_paragraph(paragraph, theme_colors: Dict[str, str]) -> Tuple[FontStyle, Optional[str], bool, Optional[int]]:
    """
    解析单个段落（Paragraph 粒度）的字体、对齐、项目符号信息。

    参数：
        paragraph: python-pptx 的 _Paragraph 对象。
        theme_colors (Dict[str, str]): 主题色板映射。

    返回值：
        Tuple[FontStyle, Optional[str], bool, Optional[int]]:
            (字体样式, 对齐方式, 是否有项目符号, 缩进层级 lvl)。
    """
    font = FontStyle()
    alignment = None
    # 对齐方式
    al = paragraph.alignment
    if al is not None:
        alignment = str(al).split(".")[-1].split(" ")[0].lower()
    # 项目符号与缩进层级（原生 XML pPr）
    bullet = False
    lvl = None
    ppr = paragraph._pPr
    if ppr is not None:
        if ppr.find(qn("a:buChar")) is not None or ppr.find(qn("a:buAutoNum")) is not None:
            bullet = True
        lvl_raw = ppr.get("lvl")
        if lvl_raw is not None:
            try:
                lvl = int(lvl_raw)
            except ValueError:
                lvl = None
    # 合并所有 run 的字体信息
    for run in paragraph.runs:
        rfont = _run_font(run, theme_colors)
        if font.name is None and rfont.name:
            font.name = rfont.name
        if rfont.size is not None and (font.size is None or rfont.size > font.size):
            font.size = rfont.size
        if font.color is None and rfont.color:
            font.color = rfont.color
        font.bold = font.bold or rfont.bold
        font.italic = font.italic or rfont.italic
        font.underline = font.underline or rfont.underline
        font.strikethrough = font.strikethrough or rfont.strikethrough
        if font.spacing is None and rfont.spacing is not None:
            font.spacing = rfont.spacing
    font.bullet = bullet
    font.lvl = lvl
    return font, alignment, bullet, lvl


def _parse_text_frame(text_frame, theme_colors: Dict[str, str]) -> StyleRecord:
    """
    解析整个文本框，聚合为元素级样式（取首个有信息的段落的字体与对齐）。

    参数：
        text_frame: python-pptx 的 TextFrame 对象。
        theme_colors (Dict[str, str]): 主题色板映射。

    返回值：
        StyleRecord: 聚合后的文本样式记录。
    """
    style = StyleRecord()
    max_size = 0.0
    for paragraph in text_frame.paragraphs:
        font, alignment, bullet, lvl = _parse_paragraph(paragraph, theme_colors)
        if style.font is None and (font.name or font.size or font.color):
            style.font = font
        if style.alignment is None and alignment:
            style.alignment = alignment
        if font.size is not None and font.size > max_size:
            max_size = font.size
    # 取全文最大字号作为该元素的代表性字号（用于容量约束计算）
    if style.font is not None and max_size:
        style.font.size = max_size
    return style


def _parse_fill(fill, theme_colors: Dict[str, str]) -> FillStyle:
    """
    解析形状填充（纯色 / 渐变 / 图片 / 无填充）。

    参数：
        fill: python-pptx 的 FillFormat 对象。
        theme_colors (Dict[str, str]): 主题色板映射。

    返回值：
        FillStyle: 填充样式记录。
    """
    result = FillStyle()
    try:
        from pptx.enum.dml import MSO_FILL
        ftype = fill.type
    except Exception:
        return result
    if ftype is None:
        return result
    if ftype == MSO_FILL.SOLID:
        result.type = "solid"
        color = _color_to_hex(fill.fore_color, theme_colors)
        if color:
            result.colors = [color]
    elif ftype == MSO_FILL.GRADIENT:
        result.type = "gradient"
        try:
            result.angle = fill.gradient_angle
        except Exception:
            pass
        try:
            for stop in fill.gradient_stops:
                color = _color_to_hex(stop.color, theme_colors)
                if color:
                    result.colors.append(color)
        except Exception:
            pass
    elif ftype == MSO_FILL.PICTURE:
        result.type = "picture"
    elif ftype == MSO_FILL.BACKGROUND:
        result.type = "background"
    return result


def _parse_line(shape, theme_colors: Dict[str, str]) -> Optional[LineStyle]:
    """
    解析形状线条（边框）样式。

    参数：
        shape: python-pptx 形状对象。
        theme_colors (Dict[str, str]): 主题色板映射。

    返回值：
        Optional[LineStyle]: 线条样式；无边线信息返回 None。
    """
    try:
        line = shape.line
        color = _color_to_hex(line.color, theme_colors)
        width = None
        if line.width is not None:
            # 线宽单位 EMU，1 Pt = 12700 EMU
            width = round(line.width / 12700, 2)
    except Exception:
        return None
    if color is None and width is None:
        return None
    return LineStyle(color=color, width=width)


def _has_shadow(shape) -> bool:
    """
    通过原生 XML 判断形状是否有阴影（外阴影 / 内阴影）。

    参数：
        shape: python-pptx 形状对象。

    返回值：
        bool: 是否有阴影。
    """
    try:
        sp = shape._element
        sp_pr = sp.find(qn("p:spPr"))
        if sp_pr is None:
            return False
        effect_lst = sp_pr.find(qn("a:effectLst"))
        if effect_lst is None:
            return False
        return (effect_lst.find(qn("a:outerShdw")) is not None
                or effect_lst.find(qn("a:innerShdw")) is not None)
    except Exception:
        return False


def _compute_constraints(width_emu: Optional[float], height_emu: Optional[float],
                         font_size: Optional[float]) -> Optional[ConstraintInfo]:
    """
    计算文字容量约束（核心防溢出机制）。

    估算公式（依据项目方案）：
        max_chars ≈ (宽度px / 字号pt) * 1.2
        max_lines ≈ 高度px / (字号pt * 1.5)

    参数：
        width_emu (Optional[float]): 文本框宽度（EMU）。
        height_emu (Optional[float]): 文本框高度（EMU）。
        font_size (Optional[float]): 字号（Pt）。

    返回值：
        Optional[ConstraintInfo]: 容量约束；缺少必要信息返回 None。
    """
    # 空值或非正值显式检查（避免把 0.0 误判为缺失）
    if width_emu is None or font_size is None or width_emu <= 0 or font_size <= 0:
        return None
    width_px = _px(width_emu) or 0
    height_px = _px(height_emu) or 0
    # 字号由 Pt 统一换算为像素（1pt = 96/72 px），保证与尺寸同单位后再估算容量
    font_px = font_size * 96.0 / 72.0
    max_chars = int((width_px / font_px) * 1.2)
    max_lines = max(1, int(height_px / (font_px * 1.5)))
    return ConstraintInfo(max_chars=max_chars, max_lines=max_lines)


def _parse_element(shape, theme_colors: Dict[str, str], assets: Dict[str, str],
                   slide_index: int, inherited: bool = False,
                   out_dir: Optional[Path] = None) -> List[ElementRecord]:
    """
    递归解析单个形状（含分组），生成元素记录并收集媒体资源。

    参数：
        shape: python-pptx 形状对象。
        theme_colors (Dict[str, str]): 主题色板映射。
        assets (Dict[str, str]): 全局媒体资源字典，解析到的媒体会写入。
        slide_index (int): 当前幻灯片序号（用于生成唯一的资源键）。
        inherited (bool): 是否为母版/版式继承元素（母版元素为 True）。
        out_dir (Optional[Path]): 该 PPT 的输出根目录。提供时媒体实体文件
            会导出到其 assets 子目录（global_assets 记录相对路径）；为 None
            时退回 Base64 内嵌（自包含蓝图）。

    返回值：
        List[ElementRecord]: 该形状（及分组内所有子形状）的元素记录列表。
    """
    shape_id = f"shape_{shape.shape_id}"
    elem_type = _classify_shape(shape)
    geom = GeomRecord(x=_px(shape.left), y=_px(shape.top),
                      width=_px(shape.width), height=_px(shape.height))

    # 记录自选图形类型与旋转角度（供骨架确定性重建；读取失败保持 None）
    auto_shape_type = None
    try:
        if shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and shape.auto_shape_type is not None:
            auto_shape_type = str(shape.auto_shape_type).split(" ")[0].split(".")[-1]
    except Exception:
        pass
    rotation = None
    try:
        rotation = float(shape.rotation)
    except Exception:
        pass

    style = None
    default_text = None
    constraints = None
    table = None
    image_ref = None
    media_ref = None
    media_kind = None

    # 文本解析
    has_text = False
    try:
        has_text = shape.has_text_frame
    except Exception:
        pass
    if has_text:
        try:
            style = _parse_text_frame(shape.text_frame, theme_colors)
            default_text = shape.text or None
        except Exception:
            pass

    # 图片/图标：导出实体文件到 assets（无 out_dir 时退回 Base64 内嵌）
    if elem_type == "picture":
        asset_key = f"asset_{slide_index}_{shape.shape_id}"
        if out_dir is not None:
            result = export_picture(shape, out_dir, assets, asset_key)
            if result:
                kind, _rel = result
                image_ref = asset_key
                media_kind = kind
        else:
            data_uri = picture_to_data_uri(shape)
            if data_uri:
                assets[asset_key] = data_uri
                image_ref = asset_key
                try:
                    media_kind = detect_media_kind(
                        shape.image.content_type, getattr(shape.image, "filename", None))
                except Exception:
                    media_kind = "image"

    # 视频/音频：导出媒体文件本体到 assets（无 out_dir 时退回 Base64 内嵌）
    if elem_type == "media":
        if out_dir is not None:
            asset_key = f"media_{slide_index}_{shape.shape_id}"
            result = export_media_shape(shape, out_dir, assets, asset_key)
            if result:
                kind, _rel = result
                media_ref = asset_key
                media_kind = kind
        else:
            media_result = media_shape_to_data_uri(shape)
            if media_result:
                file_name, data_uri = media_result
                asset_key = f"media_{slide_index}_{shape.shape_id}_{file_name}"
                assets[asset_key] = data_uri
                media_ref = asset_key
                media_kind = detect_media_kind(None, file_name)

    # 表格：提取行列数与单元格文本
    if elem_type == "table" and shape.has_table:
        try:
            tbl = shape.table
            cells = [[cell.text for cell in row.cells] for row in tbl.rows]
            table = {"rows": len(tbl.rows), "cols": len(tbl.columns), "cells": cells}
        except Exception:
            table = {"rows": None, "cols": None, "cells": []}

    # 可编辑性判定
    is_editable = bool(has_text) and not _is_locked_placeholder(shape)
    if elem_type == "table":
        is_editable = True
    if elem_type in ("picture", "chart", "media"):
        is_editable = False

    # 聚合样式（填充 / 线条 / 阴影）
    if style is None:
        style = StyleRecord()
    try:
        style.fill = _parse_fill(shape.fill, theme_colors)
    except Exception:
        pass
    try:
        style.line = _parse_line(shape, theme_colors)
    except Exception:
        pass
    style.shadow = _has_shadow(shape)

    # 容量约束
    if has_text and style.font is not None:
        constraints = _compute_constraints(shape.width, shape.height, style.font.size)

    record = ElementRecord(
        id=shape_id, name=shape.name, type=elem_type, is_editable=is_editable,
        geom=geom, style=style, constraints=constraints,
        auto_shape_type=auto_shape_type, rotation=rotation,
        default_text=default_text, image_ref=image_ref, media_ref=media_ref,
        media_kind=media_kind, inherited=inherited, table=table,
    )
    results = [record]
    # 分组：递归解析子形状（透传 out_dir 以导出分组内媒体）
    if elem_type == "group":
        try:
            for child in shape.shapes:
                results.extend(_parse_element(child, theme_colors, assets, slide_index,
                                              inherited, out_dir))
        except Exception:
            pass
    return results


def _detect_layout_type(slide, index: int) -> str:
    """
    识别页面布局类型（标题页 / 内容页 / 其他）。

    优先使用幻灯片版式名称；名称缺失时按首屏为标题页的启发式规则。

    参数：
        slide: python-pptx 的 Slide 对象。
        index (int): 幻灯片序号。

    返回值：
        str: 布局类型标识（如 title_slide / content_slide）。
    """
    name = ""
    try:
        layout = slide.slide_layout
        if layout is not None and layout.name:
            name = str(layout.name).strip()
    except Exception:
        pass
    if not name:
        return "title_slide" if index == 0 else "content_slide"
    lowered = name.lower()
    if "title" in lowered:
        return "title_slide"
    if "content" in lowered or "内容" in name:
        return "content_slide"
    # 其余名称 slug 化（非法字符替换为下划线）
    slug = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "_", name).strip("_")
    return slug or "content_slide"


def _parse_background(slide, theme_colors: Dict[str, str]) -> Optional[Dict]:
    """
    解析幻灯片背景（纯色 / 渐变 / 图片 / 无）。

    参数：
        slide: python-pptx 的 Slide 对象。
        theme_colors (Dict[str, str]): 主题色板映射。

    返回值：
        Optional[Dict]: 背景信息字典 {type, colors, angle}；无背景返回 None。
    """
    try:
        fill = slide.background.fill
        parsed = _parse_fill(fill, theme_colors)
    except Exception:
        return None
    if parsed.type == "none":
        return None
    return {"type": parsed.type, "colors": parsed.colors, "angle": parsed.angle}


def _extract_master_locked(prs, theme_colors: Dict[str, str],
                           assets: Dict[str, str],
                           out_dir: Optional[Path] = None) -> MasterRecord:
    """
    提取母版中的锁定元素（Logo / 页码 / 页脚等）。

    母版元素标记为 is_locked（AI 不可修改），统一放入 MasterRecord。

    参数：
        prs: python-pptx 的 Presentation 对象。
        theme_colors (Dict[str, str]): 主题色板映射。
        assets (Dict[str, str]): 全局媒体资源字典（母版图片也会写入）。
        out_dir (Optional[Path]): 该 PPT 的输出根目录（透传给元素解析）。

    返回值：
        MasterRecord: 母版锁定元素记录。
    """
    elements: List[ElementRecord] = []
    try:
        master = prs.slide_masters[0]
    except Exception:
        return MasterRecord()
    for shape in master.shapes:
        try:
            elements.extend(_parse_element(shape, theme_colors, assets, -1,
                                           inherited=True, out_dir=out_dir))
        except Exception as exc:
            LOGGER.warning("解析母版元素失败：%s（%s）", shape.name, exc)
    return MasterRecord(locked_elements=elements)


def parse_pptx(pptx_path: str, out_dir: Optional[str] = None) -> Blueprint:
    """
    【模块核心 API】解析 PPTX 模板，输出标准蓝图 Blueprint。

    参数：
        pptx_path (str): PPTX 文件路径。
        out_dir (Optional[str]): 输出根目录。提供时媒体（图片/图标/视频/音频）
            实体文件导出到 <out_dir>/assets/{类型子目录}，global_assets 记录
            相对路径；为 None 时媒体以 Base64 数据 URI 内嵌（自包含蓝图）。

    返回值：
        Blueprint: 解析得到的模板蓝图（含 meta / global_assets / master / slides）。
    """
    path = Path(pptx_path)
    prs = Presentation(str(path))
    # 主题色板（全局画布属性）
    theme_colors = extract_theme_colors(str(path))
    # 全局媒体资源容器
    assets: Dict[str, str] = {}
    # 解析输出根目录（None 表示不导出实体，退回 Base64 内嵌）
    out_path = Path(out_dir) if out_dir else None
    # 全局元数据
    meta = GlobalMeta(
        template_name=path.stem,
        slide_width=_px(prs.slide_width),
        slide_height=_px(prs.slide_height),
        theme_colors=get_theme_color_list(theme_colors),
    )
    # 母版锁定元素
    master = _extract_master_locked(prs, theme_colors, assets, out_path)
    # 逐页解析
    slides: List[SlideRecord] = []
    for index, slide in enumerate(prs.slides):
        record = SlideRecord(
            slide_id=index,
            layout_type=_detect_layout_type(slide, index),
            background=_parse_background(slide, theme_colors),
            transition=extract_transitions(slide._element),
            animations=extract_animations(slide._element),
        )
        for shape in slide.shapes:
            try:
                record.elements.extend(_parse_element(shape, theme_colors, assets,
                                                      index, out_dir=out_path))
            except Exception as exc:
                LOGGER.warning("解析第 %d 页元素失败：%s（%s）", index, shape.name, exc)
        slides.append(record)
    return Blueprint(meta=meta, global_assets=assets, master=master, slides=slides)


def save_blueprint(blueprint: Blueprint, out_path: str) -> str:
    """
    【模块核心 API】将蓝图序列化为 JSON 文件保存到指定路径。

    参数：
        blueprint (Blueprint): 待保存的蓝图对象。
        out_path (str): 输出 JSON 文件路径。

    返回值：
        str: 实际写入的文件路径。
    """
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(blueprint.to_json(), encoding="utf-8")
    return str(out)


def get_default_output_dir() -> Path:
    """
    计算解析产物的默认输出目录（后期可允许用户通过界面覆盖）。

    规则：
        - 打包环境（PyInstaller 等，sys.frozen 为 True）：取可执行文件所在
          目录下的 ppt-parser，即“软件安装路径/ppt-parser”；
        - 开发环境：取项目根目录下的 ppt-parser（本文件位于
          src/parser/parser.py，向上三级即为项目根目录）。

    返回值：
        Path: 默认输出目录（不存在时会由调用方负责创建）。
    """
    if getattr(sys, "frozen", False):
        # 打包后的 exe 所在目录
        base_dir = Path(sys.executable).resolve().parent
    else:
        # 开发环境：src/parser/parser.py -> 项目根目录
        base_dir = Path(__file__).resolve().parent.parent.parent
    return base_dir / "ppt-parser"
