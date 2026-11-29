# -*- coding: utf-8 -*-
"""
web_converter —— 网页转 PPT 模块（新方案：AI 制作网页 -> dom-to-pptx 转 PPT）

功能：
    将「AI 依据模板制作的高保真网页（HTML/CSS/JS）」转换为原生可编辑的 PPTX：
        - whitelist.py      转换白名单：允许的动画/切换 class、禁止的 CSS/标签/资源
        - safe_template.py  安全 HTML 模板：AI 制作网页的起始骨架
        - server.py         本地静态文件托管（同源加载，零跨域）
        - validator.py      转换前兼容性扫描（浏览器内执行）
        - engine.py         转换内核（Playwright + dom-to-pptx 注入与导出）
        - converter.py      对外编排 API（扫描 -> 决策 -> 转换 -> 报告）

说明：
    本模块只提供转换相关 API，不承载流程跑通；
    流程验证见 runTest/web_converter_runTest.py。
"""

from __future__ import annotations

from .converter import convert_web_folder, scan_web_folder
from .engine import convert_web_to_pptx, find_entry_html
from .safe_template import SAFE_HTML_TEMPLATE
from .validator import (
    build_scan_script, summarize_report, uncommon_fonts, validate_web_page,
)
from . import whitelist

__all__ = [
    "convert_web_folder",
    "convert_web_to_pptx",
    "find_entry_html",
    "scan_web_folder",
    "SAFE_HTML_TEMPLATE",
    "build_scan_script",
    "summarize_report",
    "uncommon_fonts",
    "validate_web_page",
    "whitelist",
]
