#!/usr/bin/env python3
"""update_notice 自检：v3.0 的「更新内容弹窗」及其强制机制。

要守住的三件事：
  · 更新过（status=updated）而没弹窗 → 环境自检第 14 项必须**拒绝**（不是提示）
  · 回执版本对不上当前包 → 必须拒绝（包换过，得重弹）
  · 没更新 / 开发版布局 / 全新安装 → 不许误拦（否则每次开局都红）

阴阳两面都测：该拦的拦、不该拦的不拦。
用法：python new/tests/test_update_notice.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
ASSETS = REPO / "docs" / "skills" / "ppt-pipeline.assets"
TOOL = ASSETS / "update_notice.py"
SKILL = REPO / "docs" / "skills" / "ppt-pipeline.SKILL.md"

PASSED = 0
FAILED = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED += 1
        print(f"[FAIL] {name}" + (f" —— {detail}" if detail else ""))


def build_pkg(root: Path, version: str = "3.0", status: str = "updated",
              notes: str = "v3.0：只加一个功能 —— 更新内容改成弹窗显示。\n",
              dev_layout: bool = False) -> Path:
    """造一个技能包目录（安装布局或开发布局）。"""
    if dev_layout:
        (root / "ppt-pipeline.assets").mkdir(parents=True, exist_ok=True)
        (root / "ppt-pipeline.SKILL.md").write_text(
            f'---\nname: ppt-pipeline\nmetadata:\n  version: "{version}"\n---\n', encoding="utf-8")
        return root
    (root / "skills" / "ppt-pipeline").mkdir(parents=True, exist_ok=True)
    (root / "skills" / "ppt-pipeline" / "SKILL.md").write_text(
        f'---\nname: ppt-pipeline\nmetadata:\n  version: "{version}"\n---\n', encoding="utf-8")
    (root / "version.txt").write_text(version + "\n", encoding="utf-8")
    (root / "00-自更新.json").write_text(json.dumps({
        "checked_at": "2026-11-29 16:05:00",
        "local_version": "2.9",
        "remote_version": version,
        "exit": 2 if status == "updated" else 0,
        "status": status,
        "notes": notes,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return root


def write_ack(state_root: Path, version: str, how: str = "confirm") -> Path:
    d = state_root / "ppt-helper"
    d.mkdir(parents=True, exist_ok=True)
    f = d / "update_ack.json"
    f.write_text(json.dumps({
        "schema": "ppt-pipeline.update-ack.v1",
        "version": version, "from_version": "2.9", "notes_sha256": "0" * 64,
        "notes_chars": 10, "acked_at": "2026-11-29 16:10:00",
        "how": how, "channel": "tkinter", "host": "test",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return f


def run_tool(env_la: Path, *args: str, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["LOCALAPPDATA"] = str(env_la)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PPT_NOTICE_CHANNEL", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, timeout=120)


# ---------------------------------------------------------------- 1. 包本身
def test_pack_files() -> None:
    check("脚本在包内", TOOL.is_file(), str(TOOL))
    text = TOOL.read_text(encoding="utf-8")
    check("四条显示通道都在（PyQt6/tkinter/MessageBox/浏览器）",
          "PyQt6" in text and "tkinter" in text and "MessageBoxW" in text and "webbrowser" in text)
    check("PyQt6 只是首选，不是硬依赖（没有顶格 import）",
          "\nfrom PyQt6" not in text and "\nimport PyQt6" not in text)
    check("auto 通道顺序：pyqt6 → tk", '"auto": ["pyqt6", "tk"' in text, "顺序被改过")
    check("回执放固定位置（不在包里）", "LOCALAPPDATA" in text)
    check("默认不阻塞：窗口交给独立进程", "DETACHED_PROCESS" in text and "spawn_render_child" in text)
    check("公告性质：弹出即写回执（how=shown）", '"shown"' in text)
    check("--force 重播不拿旧回执冒充（要「比刚才新」的回执）",
          "before_mtime" in text and "fresh_ack" in text)
    check("窗口位置不会被置顶切换重置（曾整窗跑到屏幕外）",
          "WindowStaysOnTopHint, False" not in text and "def _pin" in text)
    check("弹窗里不再有「本次更新内容 · 这是一条公告」这类说明行",
          "本次更新内容 ·" not in text and "这是一条公告，读完关掉" not in text)
    check("配色是用户指定的霓虹五色",
          all(c in text for c in ("#39FF14", "#00FFFF", "#FF2A2A", "#FFFF00", "#FF8533")),
          "五色没齐全")
    check("深底（五个荧光色放在白底上立不住）",
          'BG_CARD = "#0B0F0D"' in text and 'BG_PAGE = "#05070A"' in text)

    skill = SKILL.read_text(encoding="utf-8")
    check("SKILL.md 版本是 3.0", 'version: "3.0"' in skill)
    check("SKILL.md 有第 0.4 步（更新内容弹窗）", "第 0.4 步 更新内容弹窗" in skill)
    check("SKILL.md 退出码 2 要求跑 update_notice.py",
          "update_notice.py" in skill.split("## 第 0 步")[0])
    check("SKILL.md 写明「公告不是审批」", "公告，不是审批" in skill)
    check("SKILL.md 环境自检写成十四项", "十四项" in skill)


# ---------------------------------------------------------------- 2. --status
def test_status(tmp: Path) -> None:
    la = tmp / "la"
    pkg = build_pkg(tmp / "pkg_status")

    r = run_tool(la, "--root", str(pkg), "--status")
    check("没弹过窗 → --status exit 2", r.returncode == 2, f"rc={r.returncode} {r.stdout}{r.stderr}")

    write_ack(la, "3.0")
    r = run_tool(la, "--root", str(pkg), "--status")
    check("弹过窗 → --status exit 0", r.returncode == 0, f"rc={r.returncode} {r.stdout}{r.stderr}")

    write_ack(la, "2.9")
    r = run_tool(la, "--root", str(pkg), "--status")
    check("回执照旧版本 → --status exit 2", r.returncode == 2, f"rc={r.returncode}")

    r = run_tool(tmp / "la_empty", "--root", str(pkg), "--selftest")
    check("--selftest 能跑且不写回执",
          r.returncode == 0 and not (tmp / "la_empty" / "ppt-helper" / "update_ack.json").is_file(),
          f"rc={r.returncode} {r.stdout}{r.stderr}")
    check("--selftest 报告独立进程可用", '"detached"' in r.stdout, r.stdout[:200])
    check("--selftest 报告四条通道 + 最终选中哪条",
          all(f'"{c}"' in r.stdout for c in ("pyqt6", "tkinter", "ctypes")) and '"pick"' in r.stdout,
          r.stdout[:300])


# ---------------------------------------------------------------- 2b. 显示不出来 = 不许伪造回执
def test_no_channel(tmp: Path) -> None:
    la = tmp / "la_nochan"
    pkg = build_pkg(tmp / "pkg_nochan")
    r = run_tool(la, "--root", str(pkg), extra_env={"PPT_NOTICE_CHANNEL": "none"})
    check("三种通道都不可用 → exit 1", r.returncode == 1, f"rc={r.returncode} {r.stdout}{r.stderr}")
    check("显示不出来时**不写假回执**",
          not (la / "ppt-helper" / "update_ack.json").is_file(),
          "居然写了回执 —— 那就是伪造")


# ---------------------------------------------------------------- 3. 环境自检第 14 项
def test_envcheck_gate(tmp: Path) -> None:
    sys.path.insert(0, str(ASSETS))
    import envcheck  # noqa: E402

    real_pack_root = envcheck._pack_root

    def gate(pkg: Path, la: Path) -> dict:
        envcheck._pack_root = lambda: pkg          # type: ignore[assignment]
        os.environ["LOCALAPPDATA"] = str(la)
        try:
            return envcheck.check_update_notice()
        finally:
            envcheck._pack_root = real_pack_root   # type: ignore[assignment]

    # —— 该拦的
    la = tmp / "la_gate"
    pkg = build_pkg(tmp / "pkg_gate")
    it = gate(pkg, la)
    check("更新过但没弹窗 → 必需项不通过", it["required"] is True and it["ok"] is False,
          f"{it}")
    check("提示语点名 update_notice.py", "update_notice.py" in it["detail"], it["detail"])

    write_ack(la, "2.9")
    it = gate(pkg, la)
    check("回执版本对不上 → 不通过", it["ok"] is False, f"{it}")

    (la / "ppt-helper" / "update_ack.json").write_text("{坏 JSON", encoding="utf-8")
    it = gate(pkg, la)
    check("回执损坏 → 不通过", it["ok"] is False, f"{it}")

    # —— 不该拦的
    write_ack(la, "3.0")
    it = gate(pkg, la)
    check("弹过窗且版本一致 → 通过", it["ok"] is True, f"{it}")

    it = gate(build_pkg(tmp / "pkg_uptodate", status="up-to-date"), tmp / "la_up")
    check("已是最新（没有更新内容）→ 不拦", it["ok"] is True and it["required"] is False, f"{it}")

    it = gate(build_pkg(tmp / "pkg_dev", dev_layout=True), tmp / "la_dev")
    check("开发版布局 → 不拦", it["ok"] is True and it["required"] is False, f"{it}")

    pkg_nomarker = tmp / "pkg_nomarker"
    (pkg_nomarker / "skills" / "ppt-pipeline").mkdir(parents=True)
    (pkg_nomarker / "version.txt").write_text("3.0\n", encoding="utf-8")
    it = gate(pkg_nomarker, tmp / "la_nm")
    check("全新安装（没跑过第 0 步）→ 不拦",
          it["ok"] is True and it["required"] is False, f"{it}")


# ---------------------------------------------------------------- 4. 版本比较
def test_versions() -> None:
    sys.path.insert(0, str(ASSETS))
    import update_notice as un  # noqa: E402

    check("3.0 > 2.9", un.ver_tuple("3.0") > un.ver_tuple("2.9"))
    check("v3.0 == 3.0", un.ver_tuple("v3.0") == un.ver_tuple("3.0"))
    root = un.find_root()
    check("开发树能认出包根", root is not None, str(root))
    check("开发树识别为开发版布局", un.is_dev_layout(root))
    check("开发树读出版本 3.0", un.pack_version(root) == "3.0", un.pack_version(root))


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="nt_test_") as td:
        tmp = Path(td)
        backup = os.environ.get("LOCALAPPDATA")
        try:
            test_pack_files()
            test_versions()
            test_status(tmp)
            test_no_channel(tmp)
            test_envcheck_gate(tmp)
        finally:
            if backup is not None:
                os.environ["LOCALAPPDATA"] = backup
    print(f"\n{PASSED} passed, {FAILED} failed")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
