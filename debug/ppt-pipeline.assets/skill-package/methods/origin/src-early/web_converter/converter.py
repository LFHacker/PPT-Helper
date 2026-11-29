# -*- coding: utf-8 -*-
"""
converter.py —— 网页转 PPT 对外 API（转换编排入口）

功能：
    对外提供「网页文件夹 -> 成品 PPTX」的一站式转换编排：
        1. 校验网页目录与入口 HTML（缺失时自动判定 / 询问用户）；
        2. 在浏览器内执行转换前兼容性扫描（validator），汇总问题报告；
        3. 默认在存在致命错误（error 级）时中止转换并给出问题清单；
           传 force=True 可跳过检查强制转换（用于预览不完美但可转换的页面）；
        4. 调用 engine 完成实际转换并校验输出。

说明：
    本模块只做编排，不承载浏览器细节；转换内核见同模块 engine.py，
    兼容性扫描见同模块 validator.py，白名单约束见 whitelist.py。
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from . import engine, validator

# 输出文件夹默认名：<网页目录名>_pptx 的父目录下的「网页转PPT」文件夹
_OUTPUT_SUBDIR: str = "web2pptx-output"


def _collect_errors(report: Dict) -> str:
    """
    将扫描报告中的 error 级问题拼接为可读文本（供中止转换时提示用户）。

    参数：
        report (Dict): summarize_report 返回的汇总报告。

    返回值：
        str: 逐条列出错误问题的文本；无错误时返回空串。
    """
    lines: list = []
    for it in report.get("errors") or []:
        lines.append(f"  - [{it.get('code')}] {it.get('message')}")
    return "\n".join(lines)


def convert_web_folder(web_dir: str,
                       output_dir: Optional[str] = None,
                       entry_html: Optional[str] = None,
                       force: bool = False,
                       timeout_ms: int = 60000,
                       scan: Optional[Dict] = None) -> Dict:
    """
    【模块核心 API】把网页工程目录转换为成品 PPTX 并返回完整报告。

    流程：
        1. 校验网页目录存在且含 .html 入口（未指定时自动判定 index.html）；
        2. 启动本地服务 + 无头 Chromium，打开入口页面；
        3. 转换前扫描（validator.validate_web_page）并汇总问题报告；
        4. 默认遇 error 级问题即中止（可传 force=True 强制转换）；
        5. 调用 engine 执行转换并校验输出；
        6. 返回含扫描报告 / 输出路径 / 转换结果的完整字典。

    参数：
        web_dir (str): 网页工程目录（含 index.html 或 *.html 与 assets/）。
        output_dir (Optional[str]): 输出目录；为 None 时默认
            <web_dir 同级>/web2pptx-output/<网页目录名>.pptx。
        entry_html (Optional[str]): 入口 HTML 路径；为 None 时自动判定。
        force (bool): True 时即使扫描存在 error 级问题也继续转换
            （用于预览效果可接受但不完全合规的页面）；默认 False。
        timeout_ms (int): 各阶段等待超时（毫秒）。默认 60000。
        scan (Optional[Dict]): 调用方已经做过的扫描汇总结果（来自
            `scan_web_folder()`）。传入时**跳过重复扫描**，直接据它决策并转换，
            可把浏览器会话从 3 次降到 2 次；为 None 时本函数自行扫描。
            传入的 scan 必须与 web_dir 对应，否则决策会失准。

    返回值：
        dict: 转换结果报告，结构如下：
            {
                "ok": bool,
                "web_dir": str,
                "entry_html": str,
                "output_pptx": Optional[str],
                "slide_count": int,
                "scan": {...},        # summarize_report 汇总（含 errors/warns/fonts）
                "console_errors": [str],
                "error": Optional[str],
                "verify": Optional[dict],
            }

    异常：
        ValueError: 网页目录不存在、无入口 HTML 时抛出（提示用户修正输入）。
        RuntimeError: Playwright 不可用、bundle 缺失或转换失败时抛出。
    """
    root = Path(web_dir).resolve()
    # 1. 目录与入口校验（未指定入口时自动判定）
    if not root.is_dir():
        raise ValueError(f"网页目录不存在：{root}")
    if not entry_html:
        entry_html = engine.find_entry_html(str(root))
    if not entry_html:
        raise ValueError(
            "未找到入口 HTML：网页目录下需存在 index.html 或唯一的 .html 文件")

    # 2. 确定输出路径（默认 <web_dir 同级>/web2pptx-output/<目录名>.pptx）
    if not output_dir:
        output_dir = str(root.parent / _OUTPUT_SUBDIR)
    output_pptx = str(Path(output_dir) / f"{root.name}.pptx")

    # 3. 转换前扫描：调用方已扫描时直接复用，避免多开一次无头浏览器
    try:
        result = _scan_then_convert(root, entry_html, output_pptx, force,
                                    timeout_ms, scan)
    except RuntimeError as exc:
        # 转换阶段失败：返回带错误的报告（保留已有扫描信息）
        return {
            "ok": False,
            "web_dir": str(root),
            "entry_html": entry_html,
            "output_pptx": output_pptx,
            "slide_count": 0,
            "scan": scan or {},
            "console_errors": [],
            "error": str(exc),
            "verify": None,
        }
    return result


def scan_web_folder(web_dir: str, entry_html: Optional[str] = None,
                    timeout_ms: int = 60000) -> Dict:
    """
    【模块核心 API】只做转换前兼容性扫描，不产生任何输出文件。

    定位：
        供调用方（如 main.py）在"是否强制转换"的交互决策前获取问题清单，
        避免上层直接依赖 playwright / server / validator 等内部细节。
        扫描结果可原样传给 `convert_web_folder(..., scan=...)` 复用。

    参数：
        web_dir (str): 网页工程目录。
        entry_html (Optional[str]): 入口 HTML；为 None 时自动判定 index.html。
        timeout_ms (int): 页面加载等待超时（毫秒）。

    返回值：
        dict: {
            "web_dir": str,
            "entry_html": str,
            "scan": {...},   # summarize_report 汇总（errors / warns / fonts /
                             # uncommon_fonts / convertible / slide_count）
        }

    异常：
        ValueError: 目录不存在或无入口 HTML 时抛出。
        RuntimeError: Playwright 不可用或页面加载失败时抛出。
    """
    root = Path(web_dir).resolve()
    if not root.is_dir():
        raise ValueError(f"网页目录不存在：{root}")
    if not entry_html:
        entry_html = engine.find_entry_html(str(root))
    if not entry_html:
        raise ValueError(
            "未找到入口 HTML：网页目录下需存在 index.html 或唯一的 .html 文件")
    return {
        "web_dir": str(root),
        "entry_html": str(entry_html),
        "scan": _scan_only(root, str(entry_html), timeout_ms),
    }


def _scan_then_convert(root: Path, entry_html: str, output_pptx: str,
                       force: bool, timeout_ms: int,
                       precomputed_scan: Optional[Dict] = None) -> Dict:
    """
    完成「扫描 -> 决策 -> 转换」，返回完整结果报告。

    说明：
        扫描与转换需要各自的浏览器会话（engine 是黑盒 API），因此至少两次
        无头浏览器启动；若调用方已通过 scan_web_folder() 扫描过，
        precomputed_scan 可直接复用，避免第三次启动。

    参数：
        root (Path): 网页工程目录。
        entry_html (str): 入口 HTML 绝对路径。
        output_pptx (str): 输出 PPTX 路径。
        force (bool): 是否强制转换（跳过 error 级阻断）。
        timeout_ms (int): 等待超时（毫秒）。
        precomputed_scan (Optional[Dict]): 调用方已完成的扫描汇总；None 时自行扫描。

    返回值：
        dict: 与 convert_web_folder 一致的完整结果报告。

    异常：
        RuntimeError: 扫描异常 / 转换失败时抛出。
    """
    # 1. 扫描阶段：复用调用方扫描结果，否则独立会话执行 validator
    scan = precomputed_scan if precomputed_scan is not None else _scan_only(
        root, entry_html, timeout_ms)

    # 2. 决策：存在 error 级问题且未 force 时阻断转换
    if not scan.get("convertible") and not force:
        details = _collect_errors(scan)
        raise RuntimeError(
            "网页存在不兼容 dom-to-pptx 的问题，已中止转换：\n"
            f"{details or '（无 error 级问题，但页面为空）'}\n"
            "请让 AI 按 SKILL 规范修正后重试；若确认不影响效果，"
            "可传 force=True 强制转换。")

    # 3. 转换阶段：调用 engine 完成实际转换
    result = engine.convert_web_to_pptx(
        str(root), output_pptx, entry_html=entry_html, timeout_ms=timeout_ms)

    # 4. 组装最终报告（合并扫描信息与转换结果）
    return {
        "ok": result["ok"],
        "web_dir": str(root),
        "entry_html": result["entry_html"],
        "output_pptx": result["output_pptx"],
        "slide_count": result["slide_count"],
        "scan": scan,
        "console_errors": result["errors"],
        "error": result["error"],
        "verify": result["verify"],
    }


def _scan_only(root: Path, entry_html: str, timeout_ms: int) -> Dict:
    """
    仅执行一次转换前扫描（独立浏览器会话），返回汇总报告。

    参数：
        root (Path): 网页工程目录。
        entry_html (str): 入口 HTML 绝对路径。
        timeout_ms (int): 等待超时（毫秒）。

    返回值：
        dict: validator.summarize_report 的汇总结果（含 errors/warns/convertible）。

    异常：
        RuntimeError: Playwright 不可用或页面加载失败时抛出。
    """
    from . import server as _server
    from playwright.sync_api import sync_playwright

    httpd, port = _server.start_static_server(str(root))
    browser = None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            entry = Path(entry_html)
            page.goto(f"http://127.0.0.1:{port}/{entry.name}",
                      wait_until="load", timeout=timeout_ms)
            # 执行扫描脚本（validator 模块组装 IIFE）
            report = validator.validate_web_page(page)
            browser.close()
            browser = None
        return validator.summarize_report(report)
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        _server.stop_static_server(httpd)
