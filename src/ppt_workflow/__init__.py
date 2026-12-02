# -*- coding: utf-8 -*-
"""
ppt_workflow —— 用户层面「接收 → 分析 → 输出 Skill」模块

功能：
    面向用户提供 PPT 处理的统一入口：
        - 输入接收：CLI 直接输入路径 / 图形化文件管理器选择文件
          （见 input_selector.py）；
        - 处理编排：单份 PPT → 解析分析 → 输出 Skill
          （见 workflow.py）。

说明：
    本模块只提供功能 API，不承载流程跑通与用户交互；
    交互入口见项目根目录 main.py，流程跑通见
    runTest/ppt_workflow_runTest.py。
"""

from __future__ import annotations

from .input_selector import (
    INPUT_MODE_CLI,
    INPUT_MODE_GUI,
    select_ppt_path,
    select_ppt_path_cli,
    select_ppt_path_gui,
)
from .workflow import (
    get_default_skill_output_dir,
    process_ppt_to_skill,
    process_ppt_to_web_skill,
)

__all__ = [
    "INPUT_MODE_CLI",
    "INPUT_MODE_GUI",
    "select_ppt_path",
    "select_ppt_path_cli",
    "select_ppt_path_gui",
    "get_default_skill_output_dir",
    "process_ppt_to_skill",
    "process_ppt_to_web_skill",
]
