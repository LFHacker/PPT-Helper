# -*- coding: utf-8 -*-
"""
engine.py —— 网页转 PPT 转换引擎（Playwright 自动化 + dom-to-pptx 注入）

功能：
    在本地环境中完成「HTML 网页 -> PPTX」的核心转换：
        1. 在后台启动本地静态文件服务，托管网页工程目录（同源加载，零跨域）；
        2. 用 Playwright 无头 Chromium 打开网页入口 HTML；
        3. 将内置的 dom-to-pptx bundle 注入页面（AI 制作的网页本身不带该库）；
        4. 在浏览器内执行导出，把全部 .slide 转换为 PPTX Blob 并以 base64 回传；
        5. Python 侧解码落盘为 .pptx，并校验其是否合法（zip 结构 + 幻灯片数量）。
    另提供 find_entry_html() 用于定位网页入口文件（index.html 优先）。

说明：
    本模块只提供转换引擎 API（convert_web_to_pptx / find_entry_html），
    不承载输入校验与结果报告等业务编排；
    编排见同模块 converter.py，校验见 validator.py。
"""

from __future__ import annotations

import base64
import json
import threading
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

from . import server

# 内置 dom-to-pptx 发行文件目录（随模块发布，离线可用）
_VENDOR_DIR: Path = Path(__file__).resolve().parent / "vendor" / "dom-to-pptx"
_BUNDLE_PATH: Path = _VENDOR_DIR / "dom-to-pptx.bundle.js"

# 默认等待超时（毫秒）：页面加载 / 脚本注入 / 导出执行
_DEFAULT_TIMEOUT_MS: int = 60000

# 导出脚本模板（浏览器内执行）：
#   NAME 由 Python 注入成品文件名；脚本遍历 .slide 调用 dom-to-pptx 导出，
#   将 PPTX Blob 转为 base64 后以 JSON 字符串回传（ok / size / b64 或 error）。
_EXPORT_SCRIPT = r"""
async () => {
  const slides = Array.from(document.querySelectorAll('.slide'));
  if (!slides.length) {
    return JSON.stringify({ ok: false, error: 'no_slide',
      message: '页面中未找到任何 .slide 容器（网页版 PPT 必须以 .slide 为一页）' });
  }
  try {
    // exportToPptx 默认返回 PptxGenJS 对象（可 .write() 取 Blob）；
    // 传 skipDownload 时不触发浏览器下载。部分版本直接返回 Blob，做兼容判断。
    let result = await window.domToPptx.exportToPptx(slides, {
      fileName: '%(name)s',
      skipDownload: true,
    });
    let blob = result;
    if (blob && typeof blob.arrayBuffer !== 'function' && typeof blob.write === 'function') {
      blob = await blob.write();
    }
    if (!blob || typeof blob.arrayBuffer !== 'function') {
      return JSON.stringify({ ok: false, error: 'bad_blob',
        message: '导出未返回可读取的 Blob（dom-to-pptx 版本异常）' });
    }
    const buffer = await blob.arrayBuffer();
    const bytes = new Uint8Array(buffer);
    let binary = '';
    const CHUNK = 0x8000;  // 分块拼接，避免大文件时栈溢出
    for (let i = 0; i < bytes.length; i += CHUNK) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
    }
    return JSON.stringify({ ok: true, size: bytes.length, b64: btoa(binary) });
  } catch (e) {
    return JSON.stringify({ ok: false, error: 'exception',
      message: String((e && e.message) || e) });
  }
}
"""


def find_entry_html(web_dir: str) -> Optional[str]:
    """
    在网页工程目录中定位入口 HTML 文件。

    规则（按优先级）：
        1. index.html（惯例入口）；
        2. 目录下唯一的 .html 文件；
        3. 多个 .html 时无法自动判定，返回 None（由调用方询问用户）。

    参数：
        web_dir (str): 网页工程目录。

    返回值：
        Optional[str]: 入口 HTML 的绝对路径；未找到或无法唯一判定时返回 None。
    """
    root = Path(web_dir).resolve()
    # 1. index.html 优先
    index = root / "index.html"
    if index.is_file():
        return str(index)
    # 2. 唯一的 .html 文件
    html_files: List[Path] = sorted(root.glob("*.html"))
    if len(html_files) == 1:
        return str(html_files[0])
    # 3. 无或无法唯一判定
    return None


def _verify_pptx(path: Path) -> Dict:
    """
    校验生成的 PPTX 文件是否为合法的演示文稿压缩包。

    参数：
        path (Path): 生成的 PPTX 文件路径。

    返回值：
        dict: 校验结果（是否含 [Content_Types].xml / 幻灯片数量 / 是否通过）。
    """
    result: Dict = {"ok": False, "slides": 0, "content_types": False, "size": 0}
    if not path.exists() or path.stat().st_size == 0:
        return result
    result["size"] = path.stat().st_size
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            result["content_types"] = "[Content_Types].xml" in names
            # 幻灯片文件命名规律：ppt/slides/slideN.xml
            result["slides"] = len([
                n for n in names
                if n.startswith("ppt/slides/slide") and n.endswith(".xml")])
            result["ok"] = result["content_types"] and result["slides"] > 0
    except zipfile.BadZipFile:
        # 非 zip 结构（损坏或非 PPTX）视为不合法
        result["ok"] = False
    return result


def convert_web_to_pptx(web_dir: str, output_pptx: str,
                        entry_html: Optional[str] = None,
                        timeout_ms: int = _DEFAULT_TIMEOUT_MS) -> Dict:
    """
    【模块核心 API】把网页工程转换为 PPTX 成品文件。

    流程：
        1. 校验网页目录与入口 HTML（未指定时用 find_entry_html 自动判定）；
        2. 启动本地静态服务托管网页目录；
        3. 启动无头 Chromium 打开入口页面，注入内置 dom-to-pptx bundle；
        4. 等待图片 / 字体等资源就绪后执行导出（base64 回传）；
        5. 解码落盘为 .pptx 并校验 zip 结构。

    参数：
        web_dir (str): 网页工程目录（含 index.html 或 *.html 与 assets/）。
        output_pptx (str): 输出 PPTX 文件路径。
        entry_html (Optional[str]): 入口 HTML 路径；为 None 时自动判定。
        timeout_ms (int): 各阶段等待超时（毫秒）。默认 60000。

    返回值：
        dict: 转换结果，结构如下：
            {
                "ok": bool,           # 是否成功产出合法 PPTX
                "entry_html": str,    # 实际使用的入口 HTML
                "output_pptx": str,   # 输出的 PPTX 路径
                "slide_count": int,   # 转换的幻灯片数
                "errors": [str],      # 浏览器控制台错误（前若干条）
                "error": Optional[str],  # 失败原因（ok=False 时）
                "verify": dict,       # _verify_pptx 校验结果
            }

    异常：
        RuntimeError: 入口 HTML 未找到 / Playwright 不可用 / bundle 缺失时抛出。
    """
    root = Path(web_dir).resolve()
    # 1. 目录与入口校验
    if not root.is_dir():
        raise RuntimeError(f"网页目录不存在：{root}")
    if not _BUNDLE_PATH.is_file():
        raise RuntimeError(f"内置 dom-to-pptx bundle 缺失：{_BUNDLE_PATH}")
    if not entry_html:
        entry_html = find_entry_html(str(root))
    if not entry_html:
        raise RuntimeError(
            "未找到入口 HTML（目录下需存在 index.html 或唯一的 .html 文件）")
    entry = Path(entry_html).resolve()
    if not entry.is_file() or entry.parent.resolve() != root:
        # 入口文件必须在被托管的网页目录内（保证同源加载）
        raise RuntimeError(f"入口 HTML 必须位于网页目录内：{root}")

    # 2. 启动本地静态服务（同源加载，避免跨域影响 dom-to-pptx 取图/字体）
    httpd, port = server.start_static_server(str(root))
    browser = None
    try:
        # 3. Playwright 自动化（延迟导入：仅在使用转换功能时才依赖该第三方库）
        from playwright.sync_api import sync_playwright

        # 浏览器控制台错误收集（供排查，不作为转换成败依据）
        console_errors: List[str] = []

        with sync_playwright() as p:
            # 无头 Chromium；视口按幻灯片尺寸设置，保证 .slide 完整渲染
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            page.on("console", lambda msg: (
                console_errors.append(msg.text) if msg.type == "error" else None))
            page.on("pageerror", lambda exc: console_errors.append(str(exc)))

            url = f"http://127.0.0.1:{port}/{entry.name}"
            page.goto(url, wait_until="load", timeout=timeout_ms)

            # 4. 注入内置 dom-to-pptx bundle（AI 制作的网页不带该库）
            page.add_script_tag(path=str(_BUNDLE_PATH))
            page.wait_for_function(
                "window.domToPptx && window.domToPptx.exportToPptx",
                timeout=timeout_ms)

            # 等待资源就绪：网页字体 + 全部图片加载完成（避免字体/图片缺失）
            try:
                page.wait_for_function(
                    "document.fonts.ready.then(() => true)",
                    timeout=timeout_ms)
            except Exception:
                # 字体等待超时不影响转换（系统字体不依赖网络）
                pass
            try:
                page.wait_for_function(
                    "Array.from(document.images).every(i => i.complete && i.naturalWidth > 0)",
                    timeout=timeout_ms)
            except Exception:
                # 图片等待超时（可能是加载失败的图），记录后继续，交给扫描报告处理
                console_errors.append("图片资源等待超时：存在加载失败的图片")

            # 5. 注入导出函数并执行（以 JSON 字符串回传结果）
            # 注意：脚本用 %(name)s 做字符串插值，文件名里的 % 必须先转义，
            # 否则会抛 "unsupported format character" 或产出损坏的 JS 字面量。
            file_name = (Path(output_pptx).name or "presentation.pptx").replace("%", "%%")
            export_fn = _EXPORT_SCRIPT % {"name": file_name}
            result_json = page.evaluate(export_fn)
            browser.close()
            browser = None

        # 6. 解析浏览器回传结果
        try:
            payload: Dict = json.loads(result_json)
        except Exception:
            raise RuntimeError("浏览器导出返回内容不是合法 JSON，转换失败。")
        if not payload.get("ok"):
            raise RuntimeError(payload.get("message") or "浏览器内导出失败。")

        # 7. 解码 base64 落盘
        output = Path(output_pptx)
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            data = base64.b64decode(payload["b64"])
        except Exception as exc:
            raise RuntimeError(f"base64 解码失败：{exc}") from exc
        output.write_bytes(data)

        # 8. 校验输出文件合法性与幻灯片数量
        verify = _verify_pptx(output)
        if not verify["ok"]:
            raise RuntimeError(
                f"输出文件校验未通过（非合法 PPTX：幻灯片数 {verify['slides']}）")

        return {
            "ok": True,
            "entry_html": str(entry),
            "output_pptx": str(output),
            "slide_count": verify["slides"],
            "errors": console_errors[:20],
            "error": None,
            "verify": verify,
        }
    finally:
        # 释放浏览器与服务，避免残留占用端口/进程
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        server.stop_static_server(httpd)
