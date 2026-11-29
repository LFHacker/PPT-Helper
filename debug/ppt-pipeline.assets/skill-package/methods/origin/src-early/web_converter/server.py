# -*- coding: utf-8 -*-
"""
server.py —— 本地静态文件托管服务（网页转 PPT 的取数通道）

功能：
    提供带 CORS 头的本地 HTTP 静态服务，托管网页工程目录（index.html +
    assets/ 等），使 Playwright 加载页面时所有资源同源加载、零跨域问题。
    对外仅暴露两个 API：
        start_static_server()：启动服务，返回 (httpd, 实际端口)；
        stop_static_server()：关闭服务。

说明：
    本模块只提供托管 API，不承载转换逻辑；
    转换编排见同模块 converter.py / engine.py。
"""

from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Tuple


class _CorsRequestHandler(SimpleHTTPRequestHandler):
    """
    带 CORS 响应头的静态文件处理器。

    功能：
        在每次响应头追加 Access-Control-Allow-Origin: *，确保 dom-to-pptx
        的图片栅格/字体下载引擎可以跨域取数；同时关闭默认访问日志，
        保持终端输出干净。
    """

    def end_headers(self) -> None:
        # 允许任意来源跨域访问（本地服务仅监听 127.0.0.1，无安全风险）
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def log_message(self, *args) -> None:
        # 覆盖基类实现：静默所有访问日志
        pass


def start_static_server(serve_dir: str, port: int = 0) -> Tuple[ThreadingHTTPServer, int]:
    """
    在后台守护线程启动本地静态文件服务。

    参数：
        serve_dir (str): 被托管的网页工程目录（应含 index.html 或 *.html）。
        port (int): 监听端口；0 表示由系统分配随机空闲端口（推荐）。

    返回值：
        Tuple[ThreadingHTTPServer, int]: (服务对象, 实际监听端口)。
    """
    # 使用 functools.partial 绑定托管目录，构造每个请求的处理实例
    handler = partial(_CorsRequestHandler, directory=str(Path(serve_dir).resolve()))
    # 只监听本机回环地址，绝不对外网开放
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    # 守护线程随主进程退出而结束，避免残留占用端口
    import threading
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, httpd.server_address[1]


def stop_static_server(httpd: ThreadingHTTPServer) -> None:
    """
    关闭本地静态文件服务并释放端口。

    参数：
        httpd (ThreadingHTTPServer): start_static_server 返回的服务对象。
    """
    try:
        httpd.shutdown()
        httpd.server_close()
    except Exception:
        # 服务已停止等情况忽略即可
        pass
