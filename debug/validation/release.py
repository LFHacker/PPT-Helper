# -*- coding: utf-8 -*-
r"""release —— 开发版（debug）→ 发行版（服务器）的唯一发版入口。

2026-11-29 用户定的新规矩：
    · 开发版只在 C:\0.Computer\ppt-helper\debug，改这里就够；
    · **默认不推送、不写本地 release**：不加 --push 只做打包 + 计划（dry-run）；
    · 加 --push（= 用户已同意发版）才真正上传；
    · 服务器回读的 sha256 与本地产物一致后，才同步一份到 C:\0.Computer\ppt-helper\release，
      这样 release\ 永远等于"线上那一份"，不会出现本地重建的半成品。

不装到本机（%DSH_HOME%\skills 由客户端自己 selfupdate 拉最新版）。

用法：
    python validation\release.py           # 打包 + 看计划（不联网、不写 release）
    python validation\release.py --push    # 经用户同意后：上传 → 校验 → 同步 release
    python validation\release.py --no-build --push   # 复用上次 _build 的产物
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

ROOT = Path(__file__).resolve().parent.parent          # …\ppt-helper\debug
PARENT = ROOT.parent                                   # …\ppt-helper
BUILD = ROOT / "_build"
ZIP = BUILD / "ppt-skills-pack_latest.zip"
PACK = BUILD / "ppt-skills-pack"
RELEASE = PARENT / "release"                           # 发行版落点（与线上同源）
NOTES_FILE = ROOT / "NEW-RELEASE.txt"
# 线上清单，用来核对"公告是不是忘了换成这次的"
LIVE_MANIFEST = "https://ppt-helper.l-f-cloud.online/ppt-helper/version.json"

HOST = "191.40.45.140"
KEY = Path.home() / ".ssh" / "order_ecs"
# ⚠️ 域名是 l-f-cloud（横线）。2026-11-29 曾误写成 l-f.cloud（点），
# `mkdir -p` 把这个错目录建出来、文件也传进去了，"回读 sha 一致"是真的，
# 但 nginx 服务的是横线那份 —— 线上没变。别再手敲这个路径。
PUB = "/www/wwwroot/ppt-helper.l-f-cloud.online/ppt-helper"
SSH = ["ssh", "-i", str(KEY), "-o", "BatchMode=yes",
       "-o", "StrictHostKeyChecking=no", "-o", "ConnectTimeout=25", f"root@{HOST}"]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pack_version() -> str:
    sk = ROOT / "ppt-pipeline.SKILL.md"
    m = re.search(r'metadata:\s*\n\s*version:\s*"?([\d.]+)"?', sk.read_text(encoding="utf-8"))
    if not m:
        sys.exit(f"读不到版本号：{sk}")
    return m.group(1)


def read_notes() -> str:
    if not NOTES_FILE.is_file():
        sys.exit(f"缺更新公告原文：{NOTES_FILE}\n"
                 f"  更新公告由**用户本人撰写**（2026-11-29 用户明确要求），AI 不代笔、不改写。\n"
                 f"  请让用户给出这次的公告原文，再发版。")
    text = NOTES_FILE.read_text(encoding="utf-8").strip()
    if not text:
        sys.exit(f"{NOTES_FILE} 是空的")
    return text


def live_notes() -> str:
    """线上那份公告正文（拿不到就返回空串，当作"无法比对"）。"""
    import urllib.request
    try:
        with urllib.request.urlopen(LIVE_MANIFEST, timeout=12) as resp:  # noqa: S310
            return str((json.loads(resp.read().decode("utf-8")).get("notes") or "")).strip()
    except Exception:  # noqa: BLE001
        return ""


def check_meta() -> tuple[str, str]:
    """从包里找 CHECK-<版本>.txt，取出校验口令。没有就留空（客户端并不依赖它）。"""
    ver = pack_version()
    cf = PACK / "skills" / "ppt-pipeline" / "assets" / f"CHECK-{ver}.txt"
    if not cf.is_file():
        return "", ""
    m = re.search(r"TOKEN\s*=\s*(\S+)", cf.read_text(encoding="utf-8-sig"))
    rel = f"skills/ppt-pipeline/assets/CHECK-{ver}.txt"
    return rel, (m.group(1) if m else "")


def build() -> None:
    print("── 1/4 打包（只在 debug\\_build 里产生，不碰 release）")
    r = subprocess.run([sys.executable, str(ROOT / "validation" / "build_skills_pack.py")])
    if r.returncode != 0:
        sys.exit("打包失败")
    if not ZIP.is_file():
        sys.exit(f"打包没有产出：{ZIP}")


def ssh(cmd: str, timeout: int = 180) -> str:
    r = subprocess.run([*SSH, cmd], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0:
        raise RuntimeError(f"远端命令失败（{r.returncode}）：{cmd}\n{out}")
    return out.strip()


def scp(local: Path, remote: str, timeout: int = 1800) -> None:
    r = subprocess.run(["scp", "-i", str(KEY), "-o", "BatchMode=yes",
                        "-o", "StrictHostKeyChecking=no", str(local), f"root@{HOST}:{remote}"],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"scp 失败：{r.stdout}{r.stderr}")


def sync_release() -> None:
    """把"线上已经生效的那一份"落到本地 release\\（先删旧、再整体复制）。"""
    RELEASE.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ZIP, RELEASE / ZIP.name)
    dst = RELEASE / "ppt-skills-pack"
    if dst.is_dir():
        shutil.rmtree(dst)
    shutil.copytree(PACK, dst)
    # 快照必须是"线上那一份"的纯拷贝：运行残留一律清掉
    # （2026-11-29 实测：在这目录里跑过脚本，混进了 00-自更新.json 与两个 .pyc，
    #   文件数 383 → 386，看起来像多发了东西）
    for junk in dst.rglob("__pycache__"):
        shutil.rmtree(junk, ignore_errors=True)
    for name in ("00-自更新.json", "_deploy.json"):
        f = dst / name
        if f.is_file():
            f.unlink()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="开发版 → 发行版（默认 dry-run，--push 才上传）")
    ap.add_argument("--push", action="store_true", help="真的上传到服务器（= 用户已同意发版）")
    ap.add_argument("--no-build", action="store_true", help="跳过打包，复用 _build 里的产物")
    args = ap.parse_args(argv)

    if not args.no_build:
        build()

    ver = pack_version()
    notes = read_notes()
    check_file, check_token = check_meta()
    digest = sha256(ZIP)
    size_mb = round(ZIP.stat().st_size / 1048576, 2)
    files = len([p for p in PACK.rglob("*") if p.is_file()]) if PACK.is_dir() else 0

    # 公告由用户本人写（2026-11-29 用户要求）：内容与线上一致 = 忘了换这次的。
    stale_notes = False
    live = live_notes()
    if live and live.strip() == notes.strip():
        stale_notes = True
        print("\n⛔ 公告内容和线上那份**一模一样** —— 你是不是没写这次的？")
        print("   更新公告由用户本人撰写，AI 不代笔、不沿用上一次。")

    print("\n── 2/4 产物")
    print(f"   版本      : {ver}")
    print(f"   包体      : {size_mb} MB / {files} 个文件")
    print(f"   sha256    : {digest}")
    print(f"   公告字数  : {len(notes)}" + ("  ⚠ 与线上相同" if stale_notes else ""))
    print(f"   check_file: {check_file or '（无）'}")

    print("\n── 3/4 计划")
    print(f"   上传      : {ZIP.name} → {PUB}/ppt-skills-pack.zip")
    print(f"   同步 release: {RELEASE}  （仅在校验一致后）")

    if not args.push:
        print("\n── 4/4 未上传：这是 dry-run")
        print("   要发版请确认后加 --push（用户同意发版时才会用）")
        return 0

    if stale_notes:
        print("\n✗ 拒绝上传：公告内容与线上完全一致。", file=sys.stderr)
        print("  请让用户改好 NEW-RELEASE.txt（写这次的更新内容）后再 --push。", file=sys.stderr)
        return 1

    print("\n── 4/4 上传")
    manifest = {
        "name": "ppt-skills-pack",
        "version": ver,
        "package": "ppt-skills-pack.zip",
        "sha256": digest,
        "size_mb": size_mb,
        "released_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "notes": notes,
        "self_update": True,
        "cookie": True,
        "usage_log": True,
        "entry": "skills/ppt-pipeline/assets/start.py",
        "includes_fonts": 7,
    }
    if check_file:
        manifest["check_file"] = check_file
        manifest["check_token"] = check_token

    t0 = time.time()
    scp(ZIP, "/tmp/ppt-skills-pack.zip")
    print(f"   上传完成 {time.time()-t0:.0f}s")
    with tempfile.TemporaryDirectory() as td:
        vj = Path(td) / "version.json"
        vj.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        scp(vj, "/tmp/version.json")

    ssh(f"mkdir -p {PUB} && mv -f /tmp/ppt-skills-pack.zip {PUB}/ppt-skills-pack.zip"
        f" && mv -f /tmp/version.json {PUB}/version.json")
    ssh("systemctl reload nginx")
    remote = ssh(f"sha256sum {PUB}/ppt-skills-pack.zip | cut -d' ' -f1")
    print(f"   远端 sha256: {remote}")
    if remote != digest:
        print("   ✗ 远端与本地不一致：**不同步 release**，请检查上传", file=sys.stderr)
        return 1
    print("   ✓ 远端一致")

    # 回读**前端真正拿到的那份** version.json（不是 PUB 里的文件）。
    # 2026-11-29 教训：PUB 写错一个字符时，"回读 sha 一致"照样通过，
    # 因为读到的是自己刚写进去的错目录；只有走域名才算数。
    line = ssh("curl -s https://ppt-helper.l-f-cloud.online/ppt-helper/version.json "
               "| python3 -c \"import json,sys;d=json.load(sys.stdin);"
               "print(d['version'], d['sha256'], len(d.get('notes') or ''))\"")
    print(f"   线上清单  : {line}")
    parts = line.split()
    served_ver = parts[0] if parts else ""
    served_sha = parts[1] if len(parts) > 1 else ""
    if served_ver != ver or served_sha != digest:
        print(f"   ✗ 域名拿到的不是这一次（要 v{ver}/{digest[:16]}，"
              f"实际 v{served_ver}/{served_sha[:16]}）—— 多半是 PUB 指错了目录。"
              f"**不同步 release**", file=sys.stderr)
        return 1

    sync_release()
    print(f"   ✓ 已同步到 {RELEASE}（与线上同源）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
