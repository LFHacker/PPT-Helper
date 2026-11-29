#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_safeio —— 让脚本在中文 Windows 默认代码页（GBK）下既不崩也不乱码。

问题（2026-11-29 实测）：默认控制台 codepage=936 时，`print("✓ …")` 会抛
    UnicodeEncodeError: 'gbk' codec can't encode character '\u2713'
导致 start.py 在 0.1 就 exit 1，0.2 自更新 / 0.3 日志 永远跑不到。

做法：包一层 stdout/stderr ——
  · 编码能表示的内容原样输出（中文在 GBK 下正常显示，不会变问号）；
  · 表示不了的符号按表降级成 ASCII（✓ → [OK]、→ → -> …）；
  · 实在还有剩余无法编码的字符，用 replace 兜底，绝不抛异常。
"""
from __future__ import annotations

import sys

# 只降级"装饰性"字符；中文不在表里，GBK 本来就支持
_FALLBACK = {
    "✓": "[OK]", "✔": "[OK]", "☑": "[OK]",
    "✗": "[X]", "✘": "[X]", "☒": "[X]",
    "△": "[!]", "⚠": "[!]", "⚡": "[!]",
    "→": "->", "←": "<-", "↑": "^", "↓": "v",
    "—": "-", "–": "-", "·": "*", "…": "...",
    "≥": ">=", "≤": "<=", "≠": "!=", "×": "x", "÷": "/",
    "①": "1)", "②": "2)", "③": "3)", "④": "4)", "⑤": "5)",
    "─": "-", "│": "|", "├": "+", "└": "+", "┬": "+",
    "•": "*", "█": "#", "▌": "|",
}


class SafeStream:
    """透明包装：写之前检查能否用当前编码表示，不能就降级。"""

    def __init__(self, stream):
        self._stream = stream

    def write(self, data):
        if not isinstance(data, str):
            return self._stream.write(data)
        enc = getattr(self._stream, "encoding", None) or "utf-8"
        try:
            data.encode(enc)
            return self._stream.write(data)
        except (UnicodeEncodeError, LookupError):
            for bad, good in _FALLBACK.items():
                if bad in data:
                    data = data.replace(bad, good)
            try:
                data = data.encode(enc, "replace").decode(enc, "replace")
            except LookupError:
                data = data.encode("ascii", "replace").decode("ascii")
            return self._stream.write(data)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def __getattr__(self, name):
        return getattr(self._stream, name)


def install() -> None:
    """在脚本最早期调用：按"输出去哪"自适应编码（幂等）。

    · 终端（isatty=True）  → 保留控制台编码（GBK 下中文可读），只降级符号；
    · 被捕获/重定向（非 tty）→ 改成 UTF-8，避免 `cmd /c`、管道、日志收集时中文变乱码。
    2026-11-29 实测：v2.5 只做了前者，在 UTF-8 捕获环境里输出仍是一片乱码。
    """
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            continue
        try:
            is_tty = bool(stream.isatty()) if hasattr(stream, "isatty") else False
        except Exception:
            is_tty = False
        if not is_tty:
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
        try:
            if not isinstance(getattr(sys, name), SafeStream):
                setattr(sys, name, SafeStream(getattr(sys, name)))
        except Exception:
            pass


def console_encoding() -> str:
    try:
        return sys.stdout.encoding or "utf-8"
    except Exception:
        return "unknown"
