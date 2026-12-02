# -*- coding: utf-8 -*-
"""
theme.py —— PPT 主题色板提取模块（主题/资源处理层）

功能：
    解压 PPTX 后直接读取 ppt/theme/theme1.xml，提取默认主题色板
    （dk1 / lt1 / dk2 / lt2 / accent1~6 / hlink / folHlink 共 12 色），
    并提供 schemeClr 名称 -> 十六进制色号的解析能力，供 parser 统一使用。

说明：
    主题色板用于两处：
    1) 写入蓝图的 meta.theme_colors，作为全局画布属性；
    2) 解析形状颜色时，将 <a:schemeClr val="accent1"/> 解析为真实色号。
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional
from zipfile import ZipFile

# 模块级日志器，用于记录解析过程中的降级与警告信息
LOGGER = logging.getLogger(__name__)

# DrawingML 命名空间（主题 XML 使用）
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_A = f"{{{_A_NS}}}"

# 主题色板中需要提取的 12 个颜色键（顺序即输出顺序）
THEME_COLOR_KEYS: List[str] = [
    "dk1", "lt1", "dk2", "lt2",
    "accent1", "accent2", "accent3", "accent4", "accent5", "accent6",
    "hlink", "folHlink",
]

# 三字节十六进制色号校验正则
_HEX_RE = re.compile(r"^[0-9A-Fa-f]{6}$")


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    """
    将 RGB 数值转换为十六进制色号字符串（如 #1A2B3C）。

    参数：
        r (int): 红色分量（0~255）。
        g (int): 绿色分量（0~255）。
        b (int): 蓝色分量（0~255）。

    返回值：
        str: 形如 #RRGGBB 的色号，若分量越界则返回空字符串。
    """
    if not (0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255):
        return ""
    return f"#{r:02X}{g:02X}{b:02X}"


def _parse_color_value(child: ET.Element) -> str:
    """
    从 clrScheme 的某个颜色子节点中解析出十六进制色号。

    支持的子节点类型：
        - <a:srgbClr val="RRGGBB"/>     直接色号
        - <a:sysClr lastClr="RRGGBB"/>  系统色（取 lastClr）
        - <a:scRgbClr r=".." g=".." b=".."/> 0~100 比例色（换算为 0~255）

    参数：
        child (ET.Element): clrScheme 的颜色子节点。

    返回值：
        str: 十六进制色号（#RRGGBB），解析失败返回空字符串。
    """
    for node in child.iter():
        tag = node.tag.replace(_A, "")
        if tag == "srgbClr":
            val = node.get("val", "")
            return f"#{val.upper()}" if _HEX_RE.match(val) else ""
        if tag == "sysClr":
            last = node.get("lastClr", "")
            return f"#{last.upper()}" if _HEX_RE.match(last) else ""
        if tag == "scRgbClr":
            # scRgbClr 的分量范围是 0~100，需要换算为 0~255
            try:
                r = round(int(node.get("r", "0")) * 255 / 100)
                g = round(int(node.get("g", "0")) * 255 / 100)
                b = round(int(node.get("b", "0")) * 255 / 100)
            except ValueError:
                return ""
            return _rgb_to_hex(r, g, b)
    return ""


def extract_theme_colors(pptx_path: str) -> Dict[str, str]:
    """
    提取 PPTX 默认主题（theme1.xml）的 12 色主题色板。

    参数：
        pptx_path (str): PPTX 文件路径。

    返回值：
        Dict[str, str]: 颜色名（dk1/accent1...）到十六进制色号的映射；
            若文件缺失或解析失败，返回空字典并记录警告日志。
    """
    pptx_path = str(Path(pptx_path))
    theme_name = "ppt/theme/theme1.xml"
    try:
        with ZipFile(pptx_path) as archive:
            # 兼容 theme1.xml 缺失的场景：查找任意一个主题文件
            if theme_name not in archive.namelist():
                candidates = [n for n in archive.namelist() if n.startswith("ppt/theme/") and n.endswith(".xml")]
                if not candidates:
                    LOGGER.warning("PPTX 中未找到主题文件，主题色板为空：%s", pptx_path)
                    return {}
                theme_name = candidates[0]
            xml_bytes = archive.read(theme_name)
    except (KeyError, OSError) as exc:
        LOGGER.warning("读取主题文件失败：%s（%s）", pptx_path, exc)
        return {}

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        LOGGER.warning("解析主题 XML 失败：%s（%s）", theme_name, exc)
        return {}

    result: Dict[str, str] = {}
    # 定位 clrScheme 节点
    clr_scheme = root.find(f".//{_A}clrScheme")
    if clr_scheme is None:
        return result
    for key in THEME_COLOR_KEYS:
        child = clr_scheme.find(f"{_A}{key}")
        if child is None:
            continue
        color = _parse_color_value(child)
        if color:
            result[key] = color
    return result


def get_theme_color_list(theme_colors: Dict[str, str]) -> List[str]:
    """
    将主题色板字典按标准顺序转为色号列表。

    参数：
        theme_colors (Dict[str, str]): extract_theme_colors 的返回值。

    返回值：
        List[str]: 按 THEME_COLOR_KEYS 顺序排列的色号列表。
    """
    return [theme_colors[key] for key in THEME_COLOR_KEYS if theme_colors.get(key)]


def resolve_scheme_color(scheme_name: str, theme_colors: Dict[str, str]) -> Optional[str]:
    """
    将 <a:schemeClr val="..."/> 中的颜色名解析为十六进制色号。

    参数：
        scheme_name (str): 颜色名，如 accent1 / tx1 / bg1。
        theme_colors (Dict[str, str]): 主题色板映射。

    返回值：
        Optional[str]: 解析到的色号；若主题中不存在该颜色则返回 None。
    """
    # 常见 scheme 颜色名到主题键的别名映射
    alias = {
        "tx1": "dk1", "tx2": "dk2",
        "bg1": "lt1", "bg2": "lt2",
        "accent1": "accent1", "accent2": "accent2", "accent3": "accent3",
        "accent4": "accent4", "accent5": "accent5", "accent6": "accent6",
        "hlink": "hlink", "folHlink": "folHlink",
        "dk1": "dk1", "lt1": "lt1", "dk2": "dk2", "lt2": "lt2",
    }
    key = alias.get(scheme_name, scheme_name)
    return theme_colors.get(key)
