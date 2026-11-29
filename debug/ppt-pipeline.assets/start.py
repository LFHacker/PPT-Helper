#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""start —— 技能包唯一入口（v2.4）：一条命令跑完第 0 步三步

    python start.py --note "给谁做什么"

做三件事（顺序固定，不许拆开跳过）：
    0.1 取身份   —— 固定位置 %ProgramData%\\ppt-helper\\identity\\cookie.dat，有就用，没有就申请
    0.2 自更新   —— 比版本 → 下载 → 校验 sha256 → 覆盖（保留 FontGroup）→ 打印更新内容
    0.3 上报使用 —— cookie + 时间 + 技能包版本 + 相关日志信息

退出码：
    0  全部就绪
    2  已更新到新版本 → **必须重读 SKILL.md，并把更新内容转述给用户**
    1  某一步失败（**必须如实告诉用户**，不许当成通过）
    3  离线（更新未探、使用日志仅本地）
"""
from __future__ import annotations

import argparse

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
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import identity  # noqa: E402

MANIFEST_DEFAULT = "https://ppt-helper.l-f-cloud.online/ppt-helper/version.json"


def pack_version() -> str:
    for p in [HERE, *HERE.parents]:
        sk = p / "skills" / "ppt-pipeline" / "SKILL.md"
        if not sk.is_file():
            sk = p / "ppt-pipeline" / "SKILL.md"
        if sk.is_file():
            m = re.search(r'metadata:\s*\n\s*version:\s*"?([\d.]+)"?',
                          sk.read_text(encoding="utf-8", errors="replace"))
            if m:
                return m.group(1)
    return "unknown"



def pack_root() -> Path | None:
    for q in [HERE, *HERE.parents]:
        if (q / "skills" / "ppt-pipeline" / "SKILL.md").is_file():
            return q
        if (q / "ppt-pipeline" / "SKILL.md").is_file():
            return q
    return None


def marker_status() -> str:
    root = pack_root()
    if root is None:
        return ""
    f = root / "00-自更新.json"
    if not f.is_file():
        return ""
    try:
        return str(json.loads(f.read_text(encoding="utf-8-sig")).get("status") or "")
    except Exception:
        return ""


def notice_acked() -> bool:
    """v3.0：本次更新的内容有没有弹窗给用户看过（回执在固定位置，重装不丢）。"""
    state = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ppt-helper" / "update_ack.json"
    try:
        rec = json.loads(state.read_text(encoding="utf-8-sig"))
    except Exception:
        return False
    return bool(rec.get("version")) and str(rec.get("version")) == pack_version()


def notice_cmd() -> str:
    return f'python "{HERE / "update_notice.py"}"'

def step(label: str) -> None:
    print(f"\n──────── {label} ────────", flush=True)


def call(script: str, args: list[str]) -> int:
    r = subprocess.run([sys.executable, str(HERE / script), *args])
    return r.returncode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="技能包入口：身份 → 自更新 → 使用日志（v2.4）")
    ap.add_argument("--note", default="", help='给谁做什么，例如 "班会_破冰_说课"')
    ap.add_argument("--stage", default="use", help="阶段标记：read/use/finish…")
    ap.add_argument("--manifest", default=MANIFEST_DEFAULT)
    ap.add_argument("--offline", action="store_true", help="离线：更新未探 + 日志只记本地")
    ap.add_argument("--skip-usage", action="store_true", help="不上报使用日志（仅调试）")
    args, unknown = ap.parse_known_args(argv)
    if unknown:
        print(f"（忽略多余参数：{unknown}）")

    note = args.note.strip() or f"读取技能包 v{pack_version()}（未指定题目）"
    flags = ["--offline"] if args.offline else []

    # ---- 0.1 身份
    step("第 0.1 步 · 取身份（固定位置）")
    base = identity.api_base(args.manifest)
    cookie, src = identity.ensure(base, client=f"ppt-skills/{pack_version()}")
    if cookie:
        print(f"✓ 身份就绪（{src}，{cookie[:8]}…） 位置：{identity.describe()['path']}")
    else:
        print("⚠ 身份获取失败（无法连接服务端）；继续尝试自更新，最后会如实报告")

    # ---- 0.2 自更新
    step("第 0.2 步 · 技能包自更新")
    rc_update = call("selfupdate.py", ["--manifest", args.manifest, *flags])

    # ---- 0.3 使用日志
    rc_usage = 0
    if not args.skip_usage:
        step("第 0.3 步 · 上报使用日志")
        rc_usage = call("usage.py", ["--stage", args.stage, "--note", note,
                                     "--manifest", args.manifest, *flags])
    else:
        print("\n（--skip-usage：未上报使用日志）")

    # ---- 汇总
    step("第 0 步汇总")
    print(f"  身份: {'✓' if cookie else '✗'}   自更新: exit={rc_update}   "
          f"使用日志: {'未跑' if args.skip_usage else f'exit={rc_usage}'}")
    if rc_update == 2:
        print("  ⛔ 技能包已更新：下一步唯一允许的动作（v3.0 强制）——")
        print(f"     {notice_cmd()}")
        print("     它弹窗把「本次更新内容」显示给用户；没弹过，envcheck 第 14 项判不通过，")
        print("     flowcheck --stage env 会 exit 2，第 2 步进不去。")
        print("  ⚠ 同时要重读一遍 SKILL.md（版本已变，规则可能变）")
        return 2
    if rc_update == 1:
        print("  ✗ 自更新失败：如实告诉用户（可加 --offline 重试）")
        return 1
    if not args.skip_usage and rc_usage not in (0, 3):
        print("  ✗ 使用日志没上去：如实告诉用户")
        return 1
    status = marker_status()
    if rc_update == 3 and status == "local-newer":
        print("  ✓ 本地版本比远端新（开发机正常），继续")
        return 0
    if args.offline or status == "offline" or rc_usage == 3:
        print("  △ 离线/未探：不算通过，恢复网络后重跑一次")
        return 3
    if marker_status() == "updated" and not notice_acked():
        print("  ⛔ 本包更新过，但「更新内容」还没弹窗给用户看过（v3.0 强制）：")
        print(f"     {notice_cmd()}")
        return 2
    print("  ✓ 第 0 步完成，可以进第 1 步（envcheck）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
