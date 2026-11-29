# -*- coding: utf-8 -*-
"""
skill_generator —— 模式一（Skill 生成）模块

功能：
    根据模板分析引擎产出的 Blueprint 蓝图，动态生成一套可导入 AI 平台
    （Claude Code / Cursor 等）的 Skill 文件夹，包含：
        - SKILL.md                核心指令（版式规范 / 占位符规则 / 颜色字体约束）
        - scripts/build_pptx.py   骨架脚本：按 layout_spec.json 从零搭建版式一致的骨架
        - scripts/validate.py     校验脚本：检查成品 PPTX 是否符合模板约束
        - assets/template.pptx    原始模板文件（风格参考，非填充底稿）
        - references/layout_spec.json  详细布局规格（蓝图 JSON）
    （受控弹性开启时另有 scripts/extend_layout.py：确定性增删可扩展容器条目）
    新方案（网页版 Skill）额外支持：
        - generate_web_skill     生成「网页版 Skill」：指导 AI 制作网页
          （HTML/CSS/JS），再由程序用 dom-to-pptx 转换为原生 PPT；
          其配套脚本为 scripts/validate_web.py（无 build_pptx.py/validate.py）。

说明：
    本模块只提供生成 API（generate_skill / generate_skill_from_pptx /
    generate_web_skill / generate_web_skill_from_pptx），
    不承载流程逻辑；流程跑通见 runTest/skill_generator_runTest.py。
    占位符分配的唯一实现在 placeholders.py（generator 与 skill_md 共用）。
"""

from __future__ import annotations

from .generator import (
    generate_skill,
    generate_skill_from_pptx,
    generate_web_skill,
    generate_web_skill_from_pptx,
)
from .web_skill_md import build_web_skill_md

__all__ = [
    "generate_skill",
    "generate_skill_from_pptx",
    "generate_web_skill",
    "generate_web_skill_from_pptx",
    "build_web_skill_md",
]
