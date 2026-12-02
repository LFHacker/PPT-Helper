# -*- coding: utf-8 -*-
"""
input_selector.py —— 用户 PPT 输入接收模块

功能：
    为用户提供两种输入 PPT 的方式：
        1. CLI 直接输入路径：用户直接输入 PPT 文件路径，程序校验其合法性；
        2. 图形化文件管理器：弹出系统文件选择对话框，用户可视化点选 PPT 文件。
    两种方式最终都返回一个校验通过的 PPT 文件绝对路径（Path 对象）。

说明：
    本模块只提供输入接收与路径校验 API，不承载后续解析 / 生成流程；
    后续「接收 → 分析 → 输出 Skill」的编排见同模块 workflow.py。
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

# 输入方式枚举（常量全大写）
INPUT_MODE_CLI: str = "cli"  # 命令行直接输入路径
INPUT_MODE_GUI: str = "gui"  # 图形化文件管理器选择文件

# 支持的文件后缀（统一小写比较，大小写不敏感）
_SUPPORTED_SUFFIX: tuple = (".pptx",)

# 图形化文件对话框的标题与文件类型过滤器说明
_DIALOG_TITLE: str = "请选择 PPT 模板文件"
_DIALOG_FILETYPES: tuple = (
    ("PowerPoint 演示文稿", "*.pptx"),
    ("所有文件", "*.*"),
)


def validate_pptx_path(path: Path) -> Path:
    """
    校验用户给定的路径是否为可用的 PPTX 文件。

    校验规则：
        1. 路径必须存在；
        2. 必须是文件（而非目录）；
        3. 后缀必须为 .pptx（大小写不敏感）。

    参数：
        path (Path): 用户输入 / 选择的文件路径。

    返回值：
        Path: 校验通过的绝对路径（resolve 后的完整路径）。

    异常：
        ValueError: 路径不存在、不是文件或后缀不受支持时抛出，供调用方提示用户。
    """
    # 1. 路径存在性校验
    if not path.exists():
        raise ValueError(f"路径不存在：{path}")
    # 2. 文件（而非目录）校验
    if not path.is_file():
        raise ValueError(f"目标不是文件：{path}")
    # 3. 后缀校验（统一小写比较）
    if path.suffix.lower() not in _SUPPORTED_SUFFIX:
        raise ValueError(f"不支持的文件类型：{path.suffix or '无后缀'}（仅支持 {'/'.join(_SUPPORTED_SUFFIX)}）")
    # 返回绝对路径，便于后续模块统一处理
    return path.resolve()


def select_ppt_path_cli(raw_input: Optional[str]) -> Path:
    """
    CLI 方式接收用户输入的 PPT 路径并校验。

    参数：
        raw_input (Optional[str]): 用户输入的路径字符串；为 None 或空时
            视为用户放弃输入，抛出异常提示。

    返回值：
        Path: 校验通过的 PPT 文件绝对路径。

    异常：
        ValueError: 输入为空或路径不合法时抛出。
    """
    # 空输入处理：用户未提供路径，视为无效
    if not raw_input or not str(raw_input).strip():
        raise ValueError("未输入任何路径，已取消。")
    # 去除首尾空白后调用公共校验
    return validate_pptx_path(Path(str(raw_input).strip()))


def select_ppt_path_gui() -> Path:
    """
    图形化文件管理器方式接收用户选择的 PPT 路径。

    说明：
        基于 tkinter.filedialog 弹出系统文件选择对话框；
        若当前环境不支持图形界面（tkinter 初始化失败），抛出异常提示用户改用 CLI。

    参数：
        无。

    返回值：
        Path: 校验通过的 PPT 文件绝对路径。

    异常：
        ValueError: 用户取消选择或环境不支持图形界面时抛出。
    """
    try:
        # 延迟导入 tkinter：仅在 GUI 方式下才依赖，CLI 方式不加载
        import tkinter as tk
        from tkinter import filedialog
    except Exception as exc:
        raise ValueError(f"当前环境不支持图形化界面（{exc}），请改用 CLI 方式输入路径。") from exc
    try:
        # 隐藏根窗口，仅显示文件选择对话框
        root = tk.Tk()
        root.withdraw()
        # 弹出文件选择对话框（title 指定标题，filetypes 指定可筛选的扩展名）
        file_path = filedialog.askopenfilename(
            title=_DIALOG_TITLE, filetypes=_DIALOG_FILETYPES)
        root.destroy()
    except Exception as exc:
        raise ValueError(f"图形化文件选择失败（{exc}），请改用 CLI 方式输入路径。") from exc
    # 用户点了取消（返回空字符串），视为放弃
    if not file_path:
        raise ValueError("未选择任何文件，已取消。")
    # 对话框已按扩展名过滤，此处仍走公共校验保证路径可用
    return validate_pptx_path(Path(file_path))


def select_ppt_path(mode: str, raw_input: Optional[str] = None) -> Path:
    """
    按指定方式接收用户 PPT 路径（输入方式分发入口）。

    参数：
        mode (str): 输入方式，取 INPUT_MODE_CLI 或 INPUT_MODE_GUI。
        raw_input (Optional[str]): CLI 方式下用户输入的路径字符串；
            GUI 方式下忽略该参数。

    返回值：
        Path: 校验通过的 PPT 文件绝对路径。

    异常：
        ValueError: 输入方式未知或路径不合法时抛出。
    """
    # 按模式分发到对应实现
    if mode == INPUT_MODE_CLI:
        return select_ppt_path_cli(raw_input)
    if mode == INPUT_MODE_GUI:
        return select_ppt_path_gui()
    raise ValueError(f"未知的输入方式：{mode}（可选：{INPUT_MODE_CLI} / {INPUT_MODE_GUI}）")
