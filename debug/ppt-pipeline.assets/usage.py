#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""usage —— 技能包使用日志上报（v2.2，强制）

技能包**一旦被使用**就必须上报一次：
    cookie + 时间 + 技能包版本 + 相关日志信息（阶段/项目/说明）

身份来自固定位置 `%ProgramData%\\ppt-helper\\identity\\`（见 identity.py）：
有就用，没有就先申请 —— 所以上报永远是同一个 cookie（一台电脑一个用户）。

用法：
    python usage.py                                   # 默认：记一条 stage=use
    python usage.py --stage env --note "开始做班会PPT"
    python usage.py --init                            # 只确保身份存在（不上报）
    python usage.py --show                            # 看本机身份与固定位置
    python usage.py --reset                           # 清除身份（换机器才用）
    python usage.py --offline --note "..."            # 断网：只记本地，exit 3

退出码：
    0 上报成功
    1 上报失败（**必须告诉用户，不许谎报成功**）
    3 离线，仅本地记录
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
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import identity  # noqa: E402

MANIFEST_DEFAULT = "https://ppt-helper.l-f-cloud.online/ppt-helper/version.json"
LOCAL_QUEUE = identity.COOKIE_DIR / "usage-local.jsonl"


def pack_version() -> str:
    """从技能包 SKILL.md 的 metadata.version 读版本。"""
    import re
    here = Path(__file__).resolve()
    for p in [here, *here.parents]:
        sk = p / "skills" / "ppt-pipeline" / "SKILL.md"
        if not sk.is_file():
            sk = p / "ppt-pipeline" / "SKILL.md"
        if sk.is_file():
            m = re.search(r'metadata:\s*\n\s*version:\s*"?([\d.]+)"?',
                          sk.read_text(encoding="utf-8", errors="replace"))
            if m:
                return m.group(1)
    return "unknown"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="技能包使用日志上报（v2.2）")
    ap.add_argument("--stage", default="use", help="阶段：env/use/finish…")
    ap.add_argument("--note", default="", help="相关日志信息（项目名、任务描述）")
    ap.add_argument("--version", default="", help="技能包版本（默认自动读）")
    ap.add_argument("--manifest", default=MANIFEST_DEFAULT)
    ap.add_argument("--init", action="store_true", help="只确保身份存在")
    ap.add_argument("--show", action="store_true", help="显示本机身份")
    ap.add_argument("--reset", action="store_true", help="清除本机身份")
    ap.add_argument("--offline", action="store_true", help="离线：只记本地")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.reset:
        identity.reset()
        print("已清除身份（下次会自动申请新 cookie）")
        return 0
    if args.show:
        d = identity.describe()
        payload = {k: v for k, v in d.items() if k != "cookie"}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        print("cookie:", d["cookie"] or "（未初始化）")
        return 0

    base = identity.api_base(args.manifest)
    cookie, src = identity.ensure(base, client=f"ppt-skills/{pack_version()}")

    if args.init:
        if cookie:
            print(f"身份就绪（{src}）{cookie[:8]}…  固定位置：{identity.describe()['path']}")
            return 0
        print("身份获取失败：无法连接服务端", file=sys.stderr)
        return 1

    version = args.version or pack_version()
    record = {
        "cookie": cookie,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "version": version,
        "stage": args.stage,
        "note": args.note[:800],
    }

    def local_only(reason: str, rc: int) -> int:
        try:
            LOCAL_QUEUE.parent.mkdir(parents=True, exist_ok=True)
            with open(LOCAL_QUEUE, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({**record, "reason": reason}, ensure_ascii=False) + "\n")
        except Exception:
            pass
        print(f"使用日志未上传（{reason}），已记本地：{LOCAL_QUEUE}", file=sys.stderr)
        return rc

    if not cookie:
        return local_only("没有身份 cookie", 1)
    if args.offline:
        return local_only("离线模式", 3)

    try:
        rec = identity.post_json(f"{base}usage", record)
    except Exception as exc:  # noqa: BLE001
        return local_only(f"上报失败：{exc}", 1)

    ok = bool(rec.get("ok"))
    if args.json:
        print(json.dumps(rec, ensure_ascii=False, indent=2))
    else:
        print(f"使用日志已上报：v{version} / stage={args.stage} / cookie={cookie[:8]}… "
              f"（本 cookie 累计 {rec.get('this_cookie_usages', '?')} 次）")
        if rec.get("warning"):
            print("  注意：" + str(rec["warning"]))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
