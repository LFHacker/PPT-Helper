#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""identity —— 一台电脑一个 cookie（v2.2）

固定位置（**整机共用，与用哪个 AI 无关**）：
    %ProgramData%\\ppt-helper\\identity\\cookie.dat     ← 机器级 DPAPI 加密
    %ProgramData%\\ppt-helper\\identity\\cookie.txt     ← 兜底明文（DPAPI 不可用时）
    %ProgramData%\\ppt-helper\\identity\\meta.json      ← 签发时间 / 来源

为什么用机器级（CRYPTPROTECT_LOCAL_MACHINE）：
  同一台电脑上的任何 Windows 用户、任何 AI 工具读到的都是**同一个** cookie →
  服务端看到的"用户数"就是机器数，不会因为换工具/换账号而翻倍。

被谁用：selfupdate（更新前取身份）、usage（上报使用日志）、envcheck（校验身份存在）。
"""
from __future__ import annotations

import ctypes

import sys as _sys
try:  # 中文 Windows 默认 GBK：先装降级输出层，否则 print("✓") 会 UnicodeEncodeError
    from pathlib import Path as _P
    _sys.path.insert(0, str(_P(__file__).resolve().parent))
    import _safeio as _so
    _so.install()
except Exception:
    pass

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

PROGRAMDATA = Path(os.environ.get("ProgramData")
                  or (Path(os.environ.get("SystemDrive", "C:") + "\\") / "ProgramData"))
COOKIE_DIR = PROGRAMDATA / "ppt-helper" / "identity"
COOKIE_FILE = COOKIE_DIR / "cookie.dat"
COOKIE_PLAIN = COOKIE_DIR / "cookie.txt"
META_FILE = COOKIE_DIR / "meta.json"
CM_TARGET = "ppt-helper-cookie"
USER_AGENT = "ppt-skills-identity/2.2"

CRYPTPROTECT_UI_FORBIDDEN = 0x1
CRYPTPROTECT_LOCAL_MACHINE = 0x4
FLAGS = CRYPTPROTECT_UI_FORBIDDEN | CRYPTPROTECT_LOCAL_MACHINE


# ---------------------------------------------------------------- DPAPI（机器级）
def _dpapi(data: bytes, protect: bool) -> bytes | None:
    try:
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]

        buf = ctypes.create_string_buffer(data, len(data))
        blob_in = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        blob_out = BLOB()
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
        ok = fn(ctypes.byref(blob_in), None, None, None, None, FLAGS, ctypes.byref(blob_out))
        if not ok:
            return None
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            kernel32.LocalFree(blob_out.pbData)
    except Exception:
        return None


def _cmdkey(args: list[str]) -> None:
    exe = shutil.which("cmdkey")
    if not exe:
        return
    try:
        subprocess.run([exe, *args], capture_output=True, timeout=15)
    except Exception:
        pass


# ---------------------------------------------------------------- 读写
def get() -> str:
    """读固定位置的 cookie；没有返回空串。"""
    if COOKIE_FILE.is_file():
        try:
            raw = _dpapi(COOKIE_FILE.read_bytes(), protect=False)
            if raw:
                return raw.decode("utf-8", "replace").strip()
        except Exception:
            pass
    if COOKIE_PLAIN.is_file():
        try:
            return COOKIE_PLAIN.read_text(encoding="utf-8-sig").strip()
        except Exception:
            pass
    return ""


def save(token: str, source: str = "") -> str:
    """写固定位置；返回 dpapi / plain / none。"""
    token = str(token or "").strip()
    if len(token) < 8:
        return "none"
    COOKIE_DIR.mkdir(parents=True, exist_ok=True)
    blob = _dpapi(token.encode("utf-8"), protect=True)
    if blob:
        COOKIE_FILE.write_bytes(blob)
        COOKIE_PLAIN.unlink(missing_ok=True)
        mode = "dpapi"
    else:
        COOKIE_PLAIN.write_text(token + "\n", encoding="utf-8")
        mode = "plain"
    _cmdkey([f"/generic:{CM_TARGET}", "/user:ppt-helper", f"/pass:{token}"])
    try:
        META_FILE.write_text(json.dumps({
            "cookie": token,
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "mode": mode,
            "source": source,
            "path": str(COOKIE_FILE if mode == "dpapi" else COOKIE_PLAIN),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    if get() != token:
        return "none"
    return mode


def reset() -> None:
    for p in (COOKIE_FILE, COOKIE_PLAIN, META_FILE):
        p.unlink(missing_ok=True)
    _cmdkey([f"/delete:{CM_TARGET}"])


def describe() -> dict:
    tok = get()
    return {
        "path": str(COOKIE_FILE if COOKIE_FILE.is_file() else COOKIE_PLAIN),
        "exists": bool(tok),
        "cookie": tok,
        "masked": (tok[:8] + "…") if tok else "",
        "mode": "dpapi" if COOKIE_FILE.is_file() else ("plain" if COOKIE_PLAIN.is_file() else "none"),
    }


# ---------------------------------------------------------------- 远端
def api_base(manifest_url: str) -> str:
    u = manifest_url.rstrip("/")
    u = u[: -len("version.json")] if u.endswith("version.json") else u + "/"
    return urllib.parse.urljoin(u, "api/")


def post_json(url: str, payload: dict, timeout: int = 10) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8",
                                          "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def ensure(base: str, client: str = "ppt-skills") -> tuple[str, str]:
    """有就用，没有就申请并落盘。返回 (cookie, 来源)。"""
    token = get()
    if token:
        return token, "existing"
    try:
        rec = post_json(urllib.parse.urljoin(base, "cookie"), {"client": client[:120]})
        token = str(rec.get("cookie") or "")
        if not token:
            return "", "none"
        mode = save(token, source=base)
        return token, f"issued-{mode}"
    except Exception as exc:  # noqa: BLE001
        print(f"【身份】cookie 申请失败：{exc}", file=sys.stderr)
        return "", "error"


if __name__ == "__main__":
    d = describe()
    print(json.dumps({k: v for k, v in d.items() if k != "cookie"}, ensure_ascii=False, indent=2))
    print("cookie:", d["cookie"] or "（未初始化）")
