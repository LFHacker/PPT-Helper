#!/usr/bin/env python3
"""envcheck —— 开工前的环境自检，产出 `00-环境自检.json`，供 flowcheck 环境关核验。

为什么要有这道关（2026-11-25 用户明确要求：**环境检查不许跳过**）：
  以前"第 1 步 环境自检"只是流程里的一段文字，跑没跑没人知道；
  缺 ppt-master、缺字体、断网、PowerPoint 装不上，都要做到一半才发现。
  现在把自检变成**留证据的动作**：跑完写文件，`flowcheck --stage env` 读它，
  而且会拿记录里的 ppt-master 版本跟**当前安装的**对一遍 —— 防止拿旧记录冒充。

用法：
    python envcheck.py --project <项目目录>            # 全部检查（含联网）
    python envcheck.py --project <项目> --offline      # 断网环境：跳过需要网络的项
    python envcheck.py --project <项目> --json         # 只打印 JSON
退出码：0 全过 / 2 有必需项没过 / 1 用法错误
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
import platform
import re
import shutil
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DSH_HOME = Path(os.environ.get("DSH_HOME") or (Path.home() / ".dsh"))
CONFIG = Path(__file__).resolve().parent / "pack-config.json"


def _config() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def _pm_enabled() -> bool:
    """ppt-master 开关：环境变量 PPT_PM > pack-config.json > 默认开启。

    2026-11-29：原先硬编码 False（停用），导致"明明启用了却报停用"。
    现在改成配置项，默认开启，改配置即可切换，不用动代码。
    """
    env = os.environ.get("PPT_PM", "").strip().lower()
    if env in ("0", "off", "false", "no"):
        return False
    if env in ("1", "on", "true", "yes"):
        return True
    return bool(_config().get("ppt_master", {}).get("enabled", True))


PM_ENABLED = _pm_enabled()
PM = DSH_HOME / "skills" / "ppt-master"
IMAGE_API = (os.environ.get("DSH_IMAGE_API")
             or "https://api-rescollection.l-f-cloud.online").rstrip("/")
OUT_NAME = "00-环境自检.json"


class EnvError(RuntimeError):
    pass


def item(key: str, label: str, ok: bool, detail: str = "", required: bool = True) -> dict:
    return {"key": key, "label": label, "ok": bool(ok), "detail": detail,
            "required": required}


def check_ppt_master() -> tuple[dict, str]:
    """ppt-master 是否可用（开关见 pack-config.json 的 ppt_master.enabled，默认启用）。

    2026-11-29 起：开关配置化，**启用时它是必需项**——没装就判不通过，按 §1.1.1 装。
    启用后仍必须做字体与图片收尾（它的默认字形是思源宋体，不在七款内）。
    """
    skill = PM / "SKILL.md"
    if PM_ENABLED and not skill.is_file():
        return item("ppt_master", "ppt-master 已安装", False,
                    f"缺 {skill} —— 按 SKILL.md §1.1 装最新版（不是跳过）"), ""
    if not PM_ENABLED:
        detail = (f"未使用（停用中）：{skill.parent}" if skill.is_file()
                  else "未安装（停用中，无需安装）")
        return item("ppt_master", "ppt-master（已停用）", True, detail, required=False), ""
    text = skill.read_text(encoding="utf-8", errors="replace")[:4000]
    m = re.search(r"^\s*version:\s*\"?([\d.]+)\"?", text, flags=re.M)
    version = m.group(1) if m else ""
    files = sum(1 for _ in PM.rglob("*") if _.is_file())
    ok = bool(version) and files > 100
    detail = f"v{version or '?'}，{files} 个文件" + ("" if files > 100 else "（疑似没拷全）")
    return item("ppt_master", "ppt-master 已安装", ok, detail), version


def check_latest(version: str, online: bool) -> dict:
    if not PM_ENABLED:
        return item("ppt_master_latest", "ppt-master（已停用）", True, "不查上游版本",
                    required=False)
    return _check_latest_online(version, online)


def _check_latest_online(version: str, online: bool) -> dict:
    if not online:
        return item("ppt_master_latest", "ppt-master 是最新版", True,
                    f"离线模式未查（记录版本 v{version or '?'}）", required=False)
    try:
        out = urllib.request.urlopen(  # noqa: S310
            "https://api.github.com/repos/hugohe3/ppt-master/tags", timeout=15).read()
        tags = [t.get("name", "") for t in json.loads(out.decode("utf-8", "ignore"))]
        nums = [t.lstrip("v") for t in tags if re.fullmatch(r"v?\d+\.\d+\.\d+", t)]
        latest = max(nums, key=lambda s: [int(x) for x in s.split(".")]) if nums else ""
        ok = bool(latest) and (not version or [int(x) for x in version.split(".")]
                               >= [int(x) for x in latest.split(".")])
        return item("ppt_master_latest", "ppt-master 是最新版", ok,
                    f"已装 v{version or '?'} / 上游 v{latest or '?'}")
    except Exception as exc:  # noqa: BLE001
        return item("ppt_master_latest", "ppt-master 是最新版", True,
                    f"查不到上游（{exc}），以已装版本继续", required=False)


# 运行时**真正**用到的第三方模块 → pip 包名。
# 2026-11-29 实测教训：以前只查 pptx/PIL/yaml，于是新机 pip 装完这三样后
#   · ai_smell.py pixels 崩在 numpy
#   · contentgate.py 读 .docx 静默跳过（假绿）
#   · yaml 反而没有任何脚本 import —— 查了个没人用的，漏了两个必用的。
DEPS_REQUIRED = (
    ("pptx", "python-pptx"),    # 19 个脚本
    ("PIL", "Pillow"),          # 8 个脚本
    ("numpy", "numpy"),         # ai_smell.py 像素判据
    ("docx", "python-docx"),    # contentgate.py 读 .docx 材料
    ("cv2", "opencv-python"),   # imagetool.py：抠图/透视/修补/CLAHE 全靠它（v3.7 起）
    ("lxml", "lxml"),           # effects.py 写 a:effectLst（v3.7 起；装 python-pptx 通常带上）
)
DEPS_OPTIONAL = (
    ("fontTools", "fonttools"),  # fonttool.py 解析 name 表；缺了走标准库降级
    ("yaml", "PyYAML"),          # 目前无脚本使用，仅保底
)


def check_deps() -> dict:
    missing: list[str] = []
    for mod, pkg in DEPS_REQUIRED:
        try:
            __import__(mod)
        except Exception:  # noqa: BLE001
            missing.append(pkg)
    soft: list[str] = []
    for mod, pkg in DEPS_OPTIONAL:
        try:
            __import__(mod)
        except Exception:  # noqa: BLE001
            soft.append(pkg)
    if missing:
        return item("python_deps", "Python 依赖", False,
                    "缺 " + "、".join(missing)
                    + " —— 一条命令装齐：python -m pip install -r \""
                    + str(HERE / "requirements.txt") + "\""
                    + "（或 python -m pip install " + " ".join(missing) + "）")
    tail = f"；可选未装：{'、'.join(soft)}" if soft else ""
    return item("python_deps", "Python 依赖", True,
                "python-pptx / Pillow / numpy / python-docx / opencv / lxml 齐全" + tail)


def check_fonts() -> dict:
    lib = HERE / "fonts" / "library"
    manifest = HERE / "fonts" / "fonts.json"
    if not manifest.is_file():
        return item("fonts", "字体库", False, f"缺 {manifest}")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        return item("fonts", "字体库", False, f"fonts.json 读不了：{exc}")
    entries = data.get("fonts") or data.get("items") or []
    # 能当标题 = roles 里有 title，或 display_grade 为真（fonts.json 用这两个字段）
    have = [e for e in entries
            if "title" in (e.get("roles") or []) or e.get("display_grade")]
    patterns = ("*.ttf", "*.TTF", "*.otf", "*.ttc")
    files = sum(1 for pat in patterns for _ in lib.rglob(pat)) if lib.is_dir() else 0
    ok = bool(have) and files > 0
    return item("fonts", "字体库", ok,
                f"{len(entries)} 款登记 / {files} 个字体文件 / 可做标题 {len(have)} 款")


def check_skill_package() -> dict:
    pkg = HERE / "skill-package" / "PPT技能包-带模板" / "SKILL.md"
    return item("skill_package", "用户技能包在包内", pkg.is_file(),
                str(pkg.relative_to(HERE)) if pkg.is_file() else f"缺 {pkg}")


def check_image_api(online: bool) -> dict:
    if not online:
        return item("image_api", "图片采集 API", True, "离线模式未探", required=False)
    try:
        with urllib.request.urlopen(f"{IMAGE_API}/healthz", timeout=10) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8", "ignore"))
        return item("image_api", "图片采集 API", bool(data.get("ok")),
                    f"{IMAGE_API} ok={data.get('ok')} uptime={data.get('uptime')}s")
    except Exception as exc:  # noqa: BLE001
        # 图库挂了不该拦住整条流水线：中文本地题材本来就走网页兜底
        return item("image_api", "图片采集 API", False,
                    f"{IMAGE_API} 探不通（{exc}）；图库可搜不到时走网页兜底或材料抽图",
                    required=False)


def check_powerpoint() -> dict:
    """能渲染逐页 PNG 才能"用视觉看"；没有它流程要降级，必须显式说明。"""
    if platform.system() != "Windows":
        return item("powerpoint", "PowerPoint 渲染", True, f"{platform.system()} 上跳过", required=False)
    try:
        import winreg  # noqa: PLC0415

        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "PowerPoint.Application").Close()
        return item("powerpoint", "PowerPoint 渲染", True, "已注册 PowerPoint.Application")
    except Exception as exc:  # noqa: BLE001
        return item("powerpoint", "PowerPoint 渲染", False,
                    f"找不到 PowerPoint COM（{exc}）；不能渲染就不能视觉复核，必须告知用户")



def _pack_root() -> Path | None:
    """技能包根目录：先找 release 布局（<root>/skills/ppt-pipeline），再退回安装布局。

    顺序不能反：release 包里 <root>/skills 这一层也能看到 ppt-pipeline/SKILL.md，
    先按安装布局判会把根认成 <root>/skills。
    """
    here = Path(__file__).resolve()
    chain = [here.parent, *here.parents]
    for p in chain:
        if (p / "skills" / "ppt-pipeline" / "SKILL.md").is_file():
            return p
    for p in chain:
        if (p / "ppt-pipeline" / "SKILL.md").is_file():
            return p
    for p in chain:      # 开发树布局（docs/skills/ 下是 ppt-pipeline.SKILL.md）
        if (p / "ppt-pipeline.SKILL.md").is_file() and (p / "ppt-pipeline.assets").is_dir():
            return p
    return None


def _pack_version(root: Path | None) -> str:
    if root is None:
        return ""
    for name in ("version.txt",):
        p = root / name
        if p.is_file():
            try:
                lines = p.read_text(encoding="utf-8-sig").strip().splitlines()
                if lines:
                    return lines[0].strip()
            except Exception:
                pass
    sk = root / "skills" / "ppt-pipeline" / "SKILL.md"
    if not sk.is_file():
        sk = root / "ppt-pipeline" / "SKILL.md"
    if sk.is_file():
        m = re.search(r'metadata:\s*\n\s*version:\s*"?([\d.]+)"?', sk.read_text(encoding="utf-8", errors="replace"))
        if m:
            return m.group(1)
    return ""


def check_selfupdate(online: bool) -> dict:
    """第 0 步是否真的跑过：00-自更新.json 必须存在，且版本与当前包一致。"""
    root = _pack_root()
    if root is None:
        return item("selfupdate", "技能包自更新", False,
                    f"找不到技能包根目录，无法确认是否跑过第 0 步（当前 {Path(__file__).resolve()}）")
    if (root / "ppt-pipeline.SKILL.md").is_file():
        return item("selfupdate", "技能包自更新", True,
                    "开发版布局（docs/skills，未发布）：不校验第 0 步，发布后才生效",
                    required=False)
    cur = _pack_version(root)
    marker = root / "00-自更新.json"
    if not marker.is_file():
        return item("selfupdate", "技能包自更新", False,
                    "未跑第 0 步：先执行 assets/selfupdate.py（强制）")
    try:
        rec = json.loads(marker.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        return item("selfupdate", "技能包自更新", False, f"00-自更新.json 读不了：{exc}")
    code = rec.get("exit")
    # 比对"记录对应的包版本"：更新成功时应看 remote_version（更新前的是旧值）
    status = str(rec.get("status") or "")
    mver = str((rec.get("remote_version") if status == "updated" else rec.get("local_version")) or "")
    if code == 1:
        return item("selfupdate", "技能包自更新", False,
                    f"第 0 步失败：{rec.get('error') or '见记录'}（生产应停下）")
    if code == 3 and not online:
        return item("selfupdate", "技能包自更新", True,
                    f"离线/开发机：{rec.get('status')}（记为未探，不冒充最新）", required=False)
    if mver and cur and mver != cur:
        return item("selfupdate", "技能包自更新", False,
                    f"自更新记录是 {mver}，当前包是 {cur}：包被换过，请重跑第 0 步")
    return item("selfupdate", "技能包自更新", True,
                f"{rec.get('status')}（本地 {mver or cur}）")


def check_update_notice() -> dict:
    """第 0.4 步（v3.0 唯一新增功能）：更新内容有没有弹窗给用户看过。

    只在「本包里确实发生过一次更新」（00-自更新.json 的 status=updated）时强制。
    全新安装 / 已是最新 / 离线未探 都没有更新内容可显示，不拦。
    回执在固定位置 %LOCALAPPDATA%\\ppt-helper\\update_ack.json，由 update_notice.py 写；
    放固定位置是为了让「重装/再更新」都不会把已阅记录冲掉。
    """
    root = _pack_root()
    if root is None:
        return item("update_notice", "更新内容弹窗", True,
                    "找不到技能包根目录，无法确认（不拦）", required=False)
    if (root / "ppt-pipeline.SKILL.md").is_file():
        return item("update_notice", "更新内容弹窗", True,
                    "开发版布局（docs/skills，未发布）：不校验", required=False)
    marker = root / "00-自更新.json"
    if not marker.is_file():
        return item("update_notice", "更新内容弹窗", True,
                    "还没跑第 0 步（「技能包自更新」项已单独判）", required=False)
    try:
        rec = json.loads(marker.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        return item("update_notice", "更新内容弹窗", True,
                    f"00-自更新.json 读不了：{exc}（「技能包自更新」项已单独判）",
                    required=False)
    if str(rec.get("status") or "") != "updated":
        return item("update_notice", "更新内容弹窗", True,
                    f"本次没有更新（{rec.get('status') or '?'}），无需弹窗", required=False)

    cur = _pack_version(root)
    state = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ppt-helper" / "update_ack.json"
    if not state.is_file():
        return item("update_notice", "更新内容弹窗", False,
                    f"包已更新到 v{cur or '?'}，但更新内容没弹窗给用户看过："
                    f"先跑 assets/update_notice.py（v3.0 强制，不弹就不放行）")
    try:
        ack = json.loads(state.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        return item("update_notice", "更新内容弹窗", False,
                    f"回执读不了（{exc}）：重跑 assets/update_notice.py")
    acked = str(ack.get("version") or "")
    if not acked or acked != cur:
        return item("update_notice", "更新内容弹窗", False,
                    f"回执是 v{acked or '?'}，当前包是 v{cur or '?'}：包换过，"
                    f"重跑 assets/update_notice.py")
    return item("update_notice", "更新内容弹窗", True,
                f"已弹窗（v{acked}，{ack.get('acked_at') or '?'}，{ack.get('how') or '?'}）")


def check_identity() -> dict:
    """固定位置是否有 cookie（一台电脑一个身份）。"""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import identity  # noqa: WPS433
        d = identity.describe()
    except Exception as exc:  # noqa: BLE001
        return item("identity", "身份 cookie", False, f"无法读取身份模块：{exc}")
    if not d.get("exists"):
        return item("identity", "身份 cookie", False,
                    f"未初始化（固定位置 {d.get('path')}）：先跑 assets/usage.py --init")
    return item("identity", "身份 cookie", True,
                f"{d.get('masked')}（{d.get('mode')}）{d.get('path')}")


def check_powershell7() -> dict:
    """PowerShell 7（pwsh）必需：本包脚本与渲染都以 pwsh 7 为准，5.1 不算通过。

    新机常见：只有 Windows PowerShell 5.1 → 这里直接判不通过，并给出自动安装入口。
    """
    import shutil as _sh
    import subprocess as _sp

    exe = _sh.which("pwsh")
    if not exe:
        return item("pwsh7", "PowerShell 7", False,
                    "未安装（只有 5.1）：运行 assets/ensure_pwsh.ps1 自动安装，或 winget install Microsoft.PowerShell")
    try:
        r = _sp.run([exe, "-NoProfile", "-Command", "$PSVersionTable.PSVersion.Major"],
                    capture_output=True, text=True, timeout=20)
        major = int((r.stdout or "0").strip().splitlines()[-1])
    except Exception as exc:  # noqa: BLE001
        return item("pwsh7", "PowerShell 7", False, f"检测失败：{exc}")
    if major < 7:
        return item("pwsh7", "PowerShell 7", False,
                    f"版本过低（{major}.x）：需要 7+，运行 assets/ensure_pwsh.ps1")
    return item("pwsh7", "PowerShell 7", True, f"{major}.x  {exe}")



def check_execpolicy() -> dict:
    """执行策略能不能跑 .ps1：直接真跑一个最小脚本（不猜策略名）。

    2026-11-29 新机实测：用户级 Undefined → 5.1 实际 Restricted；而 pwsh 7 自带 RemoteSigned，
    所以"读策略名"会误判。这里用行为测试：谁能跑脚本，谁就是可用。
    """
    import subprocess as _sp
    import tempfile

    candidates = [(e, _sp_which) for e in ("pwsh", "powershell") if (_sp_which := shutil.which(e))]
    if not candidates:
        return item("execpolicy", "PowerShell 脚本可执行", False, "找不到 pwsh / powershell")

    results = []
    tmpdir = Path(tempfile.mkdtemp(prefix="execpol_"))
    probe = tmpdir / "probe.ps1"
    probe.write_text("Write-Output ok\n", encoding="utf-8-sig")
    blocked_by = []
    try:
        for name, exe in candidates:
            try:
                r = _sp.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(probe)],
                            capture_output=True, text=True, timeout=20)
                ran = "ok" in (r.stdout or "")
            except Exception:
                ran = False
            results.append(f"{name}={'可执行' if ran else '被拒'}")
            if not ran:
                continue
            # 再用"不带 Bypass"的方式验证真实策略
            try:
                r2 = _sp.run([exe, "-NoProfile", "-File", str(probe)],
                             capture_output=True, text=True, timeout=20)
                real = "ok" in (r2.stdout or "")
            except Exception:
                real = False
            if not real and name == "pwsh":
                blocked_by.append(name)   # 本包要求 pwsh 7；5.1 受限只作信息
    finally:
        try:
            probe.unlink(missing_ok=True)
            tmpdir.rmdir()
        except Exception:
            pass

    detail = " / ".join(results)
    if blocked_by:
        return item("execpolicy", "PowerShell 脚本可执行", False,
                    detail + f"：{','.join(blocked_by)} 受执行策略限制；运行 "
                    "Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned")
    return item("execpolicy", "PowerShell 脚本可执行", True, detail, required=False)


def check_python_not_stub() -> dict:
    r"""PATH 上的 python 不能是 Microsoft Store 的 0 字节存根（会返回 9009）。

    2026-11-29 新机实测：python → WindowsApps\python.exe（0 字节）→ 所有 `python …` 命令直接死。
    """
    p = shutil.which("python")
    if not p:
        return item("python_stub", "PATH 上的 python", False,
                    "PATH 里没有 python；用包根 run.cmd 或先装 Python 3.12（winget install Python.Python.3.12）")
    low = p.lower()
    size = 0
    try:
        size = Path(p).stat().st_size
    except Exception:
        pass
    if "windowsapps" in low or size == 0:
        return item("python_stub", "PATH 上的 python", False,
                    f"是 Store 存根（{p}，{size} B）：命令会返回 9009；"
                    "装真实 Python（winget install --id Python.Python.3.12 -e --scope user）或用 run.cmd")
    return item("python_stub", "PATH 上的 python", True, p, required=False)



def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]  # 保留控制台编码，只兜错
    except Exception:  # noqa: BLE001
        pass
    parser = argparse.ArgumentParser(description="开工前环境自检，产出 00-环境自检.json")
    parser.add_argument("--project", required=True, help="项目目录（写自检记录到此）")
    parser.add_argument("--offline", action="store_true", help="断网环境：跳过联网项")
    parser.add_argument("--json", action="store_true", help="只打印 JSON")
    args = parser.parse_args(argv)

    project = Path(args.project)
    if not project.is_dir():
        print(f"✗ 项目目录不存在：{project}", file=sys.stderr)
        return 1
    online = not args.offline

    pm_item, version = check_ppt_master()
    items = [
        check_identity(),
        check_selfupdate(online),
        check_update_notice(),
        pm_item,
        check_latest(version, online),
        check_deps(),
        check_fonts(),
        check_skill_package(),
        check_image_api(online),
        check_powerpoint(),
        check_powershell7(),
        check_execpolicy(),
        check_python_not_stub(),
        item("python_version", "Python 版本", sys.version_info >= (3, 10),
             f"{platform.python_version()}"),
    ]
    passed = all(i["ok"] for i in items if i["required"])
    record = {
        "ppt_master_enabled": PM_ENABLED,
        "schema": "ppt-pipeline.envcheck.v1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "host": platform.node(),
        "online": online,
        "ppt_master_version": version,
        "items": items,
        "pass": passed,
    }
    out = project / OUT_NAME
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(record, ensure_ascii=False, indent=2))
    else:
        print(f"环境自检 → {out}")
        for i in items:
            mark = "✓" if i["ok"] else ("✗" if i["required"] else "△")
            print(f"  {mark} {i['label']:<18} {i['detail']}")
        print(("✅ 全部必需项通过" if passed else "✗ 有必需项没过：先修，再进第 2 步")
              + f"（ppt-master v{version or '?'}）")
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
