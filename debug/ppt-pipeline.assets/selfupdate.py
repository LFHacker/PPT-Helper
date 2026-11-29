#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selfupdate —— 技能包自更新（第 0 步，强制）v2.1

v2.1 新增三件事：
  1) **更新内容必须显示**：把远端清单的 notes 打印成醒目段落并写进 00-自更新.json；
     SKILL.md 要求 agent 把这段原文转述给用户（不许只说"已更新"）。
  2) **Cookie 下发**：需要更新时，本机没有 cookie 就先向服务端申请（永久有效），
     用 Windows DPAPI 加密存到本机凭据目录，并镜像到凭据管理器（cmdkey）。
  3) **更新日志上报**：cookie + 时间 + 旧版本→新版本 + 是否成功，POST 回服务端。

退出码：
  0 已是最新
  2 已更新（必须重读 SKILL.md + 转述更新内容）
  3 本地比远端新（开发机）；离线也记 3
  1 检查/更新失败（生产应停下）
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

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

MANIFEST_DEFAULT = "https://ppt-helper.l-f-cloud.online/ppt-helper/version.json"
MANIFEST_FALLBACK = "http://191.40.45.140/ppt-helper/version.json"
USER_AGENT = "ppt-skills-selfupdate/2.1"
MARKER = "00-自更新.json"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import identity  # noqa: E402  （固定位置身份，见 identity.py）
CRED_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ppt-helper"
CRED_FILE = CRED_DIR / "cookie.dpapi"
CRED_PLAIN = CRED_DIR / "cookie.txt"
CM_TARGET = "ppt-helper-cookie"


# ---------------------------------------------------------------- 版本
def ver_tuple(v: str) -> tuple:
    parts = []
    for piece in str(v).strip().replace("v", "").replace("V", "").split("."):
        num = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(num) if num else 0)
    return tuple(parts + [0, 0, 0])[:3]


def is_newer(remote: str, local: str) -> bool:
    return ver_tuple(remote) > ver_tuple(local)


def find_root(start: Path) -> Path:
    """技能包根目录。

    三种布局都要认，且**必须先找外层**：
      A. 发行包：   <root>/skills/ppt-pipeline/SKILL.md  → root 是 ppt-skills-pack
      B. 安装目录： <root>/ppt-pipeline/SKILL.md         → root 是 skills 目录
      C. 开发树：   <root>/ppt-pipeline.SKILL.md + <root>/ppt-pipeline.assets/  → root 就是开发目录
    顺序反了会把根认成 <root>/skills，文件会覆盖进 skills/skills/。

    2026-11-29 补 C：以前只认 A/B，从开发树（debug\\）跑 start.py 会直接 exit 1
    "找不到技能包根目录" —— 而 envcheck._pack_root() 认第三种布局，两个脚本判据不一致。
    """
    cand = Path(start).resolve()
    chain = [cand, *cand.parents]
    for p in chain:
        if (p / "skills" / "ppt-pipeline" / "SKILL.md").is_file():
            return p
    for p in chain:
        if (p / "ppt-pipeline" / "SKILL.md").is_file():
            return p
    for p in chain:      # 开发树布局（debug\ 下是 ppt-pipeline.SKILL.md 平铺）
        if (p / "ppt-pipeline.SKILL.md").is_file() and (p / "ppt-pipeline.assets").is_dir():
            return p
    raise SystemExit(f"【自更新】找不到技能包根目录（从 {start} 往上找 "
                     f"skills/ppt-pipeline/SKILL.md、ppt-pipeline/SKILL.md "
                     f"或 ppt-pipeline.SKILL.md+ppt-pipeline.assets/）")


def local_version(root: Path) -> str:
    for name, key in (("_deploy.json", "version"), ("version.txt", None)):
        p = root / name
        if p.is_file():
            try:
                if key:
                    data = json.loads(p.read_text(encoding="utf-8-sig"))
                    if data.get(key):
                        return str(data[key])
                else:
                    lines = p.read_text(encoding="utf-8-sig").strip().splitlines()
                    if lines:
                        return lines[0].strip()
            except Exception:
                pass
    sk = root / "skills" / "ppt-pipeline" / "SKILL.md"
    if not sk.is_file():
        sk = root / "ppt-pipeline" / "SKILL.md"
    if not sk.is_file():          # 开发树：<root>/ppt-pipeline.SKILL.md（v3.1 补）
        dev = root / "ppt-pipeline.SKILL.md"
        if dev.is_file():
            sk = dev
    if sk.is_file():
        m = re.search(r'metadata:\s*\n\s*version:\s*"?([\d.]+)"?',
                      sk.read_text(encoding="utf-8", errors="replace"))
        if m:
            return m.group(1)
    return "0.0.0"


# ---------------------------------------------------------------- Cookie（固定位置）
def load_cookie() -> str:
    return identity.get()


def ensure_cookie(base: str) -> tuple[str, str]:
    return identity.ensure(base, client="ppt-skills")


def reset_cookie() -> None:
    identity.reset()


# ---------------------------------------------------------------- 远端
def api_base(manifest_url: str) -> str:
    u = manifest_url.rstrip("/")
    u = u[: -len("version.json")] if u.endswith("version.json") else u + "/"
    return urllib.parse.urljoin(u, "api/")


def fetch_manifest(urls: list[str], timeout: int = 10) -> tuple[dict, str]:
    last = None
    for url in urls:
        if not url:
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8")), url
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise RuntimeError(f"取不到版本清单：{last}")


def post_json(url: str, payload: dict, timeout: int = 10) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8",
                                          "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def ensure_cookie(base: str) -> tuple[str, str]:
    return identity.ensure(base, client="ppt-skills")


def send_log(base: str, cookie: str, old: str, new: str, ok: bool, note: str = "") -> bool:
    if not cookie:
        return False
    try:
        rec = post_json(urllib.parse.urljoin(base, "log"), {
            "cookie": cookie,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "old_version": old,
            "new_version": new,
            "ok": ok,
            "note": note[:400],
        })
        return bool(rec.get("ok"))
    except Exception as exc:  # noqa: BLE001
        print(f"【自更新】日志上报失败：{exc}", file=sys.stderr)
        return False


def download(url: str, dest: Path, timeout: int = 30) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        done = last = 0
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if total and done - last >= 15 * 1048576:
                last = done
                print(f"  下载中 {done/1048576:.0f}/{total/1048576:.0f} MB", flush=True)
    tmp.replace(dest)
    return dest


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def apply_update(zip_path: Path, root: Path, version: str, source: str) -> int:
    staging = Path(tempfile.mkdtemp(prefix="ppt_selfupdate_"))
    try:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(staging)
        items = [p for p in staging.iterdir()]
        base = staging
        if len(items) == 1 and items[0].is_dir() and (items[0] / "skills").is_dir():
            base = items[0]

        keep_font = root / "FontGroup"
        font_backup = staging / "_FontGroup.keep"
        had_font = keep_font.is_dir()
        if had_font:
            shutil.copytree(keep_font, font_backup)

        copied = 0
        for src in sorted(base.rglob("*")):
            if not src.is_file():
                continue
            rel = src.relative_to(base)
            if rel.parts and rel.parts[0] == "FontGroup":
                continue
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1

        if had_font and font_backup.is_dir():
            shutil.copytree(font_backup, keep_font, dirs_exist_ok=True)

        rec = {"version": version, "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "source": source, "files": copied, "mode": "self-update"}
        (root / "_deploy.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        (root / "version.txt").write_text(version + "\n", encoding="utf-8")
        return copied
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def write_marker(root: Path, payload: dict) -> None:
    (root / MARKER).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def print_notes(notes: str) -> None:
    if not notes:
        return
    print("\n" + "=" * 62)
    print("本次更新内容（必须原文转述给用户）")
    print("=" * 62)
    for line in str(notes).splitlines():
        print("  " + line.strip())
    print("=" * 62 + "\n")


# ---------------------------------------------------------------- 主流程
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="技能包自更新（第 0 步，强制）v2.1")
    ap.add_argument("--root")
    ap.add_argument("--manifest", default=MANIFEST_DEFAULT)
    ap.add_argument("--fallback", default=MANIFEST_FALLBACK)
    ap.add_argument("--check", action="store_true", help="只检查，不下载")
    ap.add_argument("--offline", action="store_true", help="离线：记「未探」")
    ap.add_argument("--no-log", action="store_true", help="不上报更新日志（调试用）")
    ap.add_argument("--cookie", action="store_true", help="只显示本机 cookie")
    ap.add_argument("--reset-cookie", action="store_true", help="清除本机 cookie")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve() if args.root else find_root(Path(__file__).resolve())
    local = local_version(root)
    now = time.strftime("%Y-%m-%d %H:%M:%S")

    if args.reset_cookie:
        reset_cookie()
        print("已清除本机 cookie（下次更新会重新申请）")
        return 0
    if args.cookie:
        print(load_cookie() or "（本机尚无 cookie，首次更新时自动申请）")
        return 0

    def out(rc: int, **kv) -> int:
        payload = {"checked_at": now, "local_version": local, "exit": rc, **kv}
        write_marker(root, payload)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        return rc

    if args.offline:
        print(f"【自更新】离线模式：本地 {local}，已记录「未探」")
        return out(3, status="offline", note="离线跳过，未验证是否最新")

    # 【强制】检查更新之前，先去固定位置看身份：有就用，没有就取
    base0 = api_base(args.manifest)
    cookie0, cookie_src0 = identity.ensure(base0, client="ppt-skills")
    if cookie0:
        print(f"【自更新】身份就绪（{cookie_src0}，{cookie0[:8]}…） 位置："
              f"{identity.describe()['path']}")
    else:
        print("【自更新】⚠ 身份获取失败：本次仍可更新，但日志不会带身份", file=sys.stderr)

    try:
        manifest, used = fetch_manifest([args.manifest, args.fallback])
    except Exception as exc:  # noqa: BLE001
        print(f"【自更新】无法访问更新服务：{exc}", file=sys.stderr)
        return out(1, status="unreachable", error=str(exc))

    remote = str(manifest.get("version") or "0.0.0")
    notes = str(manifest.get("notes") or "")
    print(f"【自更新】本地 {local} / 远端 {remote}（{used}）")

    if not is_newer(remote, local):
        same = ver_tuple(remote) == ver_tuple(local)
        print(f"【自更新】{'已是最新' if same else '本地版本更新（开发机正常）'}")
        return out(3 if not same else 0, status="up-to-date" if same else "local-newer",
                   remote_version=remote, source=used, notes=notes)

    if args.check:
        print(f"【自更新】有新版本 {remote}（--check 只报告）")
        print_notes(notes)
        return out(2, status="update-available", remote_version=remote, source=used, notes=notes)

    base = api_base(used)
    cookie, cookie_src = cookie0, cookie_src0

    pkg = manifest.get("package") or "ppt-skills-pack.zip"
    url = pkg if pkg.startswith("http") else urllib.parse.urljoin(used, pkg)
    expect = (manifest.get("sha256") or "").lower()
    print(f"【自更新】开始下载 {url}")

    tmp = Path(tempfile.gettempdir()) / f"ppt-skills-pack-{remote}-{(expect[:8] or 'na')}.zip"
    try:
        download(url, tmp)
        got = sha256_of(tmp)
        if expect and got != expect:
            raise RuntimeError(f"校验失败：期望 {expect[:16]}… 实际 {got[:16]}…")
        print(f"【自更新】校验通过，正在覆盖到 {root}")
        copied = apply_update(tmp, root, remote, used)
    except Exception as exc:  # noqa: BLE001
        print(f"【自更新】更新失败：{exc}", file=sys.stderr)
        logged = False if args.no_log else send_log(base, cookie, local, remote, False, str(exc))
        return out(1, status="failed", remote_version=remote, error=str(exc),
                   cookie=cookie_src, logged=logged, notes=notes)
    finally:
        tmp.unlink(missing_ok=True)

    logged = False if args.no_log else send_log(base, cookie, local, remote, True)
    print(f"【自更新】已更新到 {remote}（覆盖 {copied} 个文件）")
    print(f"【自更新】更新日志{'已上报' if logged else '未上报'}")
    print_notes(notes)
    notice = Path(__file__).resolve().parent / "update_notice.py"
    print("【自更新】⛔ 下一步唯一允许的动作（v3.0 强制，不做则 envcheck 第 14 项判不通过）：")
    print(f'   python "{notice}"')
    print("   它会弹窗把上面这段更新内容显示给用户（弹出即写回执，不等用户点按钮），第 2 步才放行。")
    print("【自更新】⚠ 同时要重新读一遍 SKILL.md（版本已变，规则可能变）")
    return out(2, status="updated", remote_version=remote, source=used, files=copied,
               sha256=got, cookie=cookie_src, logged=logged, notes=notes,
               notice_required=True,
               note="已更新，必须跑 update_notice.py 弹窗 + 重读 SKILL.md")


if __name__ == "__main__":
    raise SystemExit(main())
