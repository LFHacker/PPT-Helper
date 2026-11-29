#!/usr/bin/env python3
"""字体工具：清单真源、内置字体、下载、可用性测量、按角色解析。

设计三条硬约束（对应 skills 里的硬规则）：
1. 标题必须是「书法体 + 笔画有重量」，只有清单里 display_grade 且 tier=title_ok 的字体可以当标题；
2. 解析不到就报错并列出候选，**绝不静默回退**（回退成全宋体，事后看不出来）；
3. 字体信息只在 fonts.json 里定义，代码、SKILL、门禁都从这里取值。

只用标准库；只有 `weigh` 需要 Pillow（用来量笔画重量）。

用法：
    python fonttool.py list
    python fonttool.py scan
    python fonttool.py verify
    python fonttool.py weigh [--all]
    python fonttool.py fetch liu_jian_mao_cao zcool_xiaowei
    python fonttool.py import            # 收 inbox/ 里所有字体
    python fonttool.py import <字体文件路径>
    python fonttool.py resolve --role title
    python fonttool.py resolve --role title --family 马善政毛笔楷书
    python fonttool.py export --to ..\\..\\release\\pack-fonts --pack
"""

from __future__ import annotations

import argparse
import os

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
import re
import shutil
import struct
import sys
import tempfile
import urllib.request
from pathlib import Path

# Windows 系统目录一律走环境变量（不写死盘符；2026-11-29 换机修复）
def _sys_dir(name: str, env: str = "WINDIR") -> Path:
    """Windows 系统目录：一律从环境变量取，拿不到才用 %SystemDrive% 拼。"""
    root = os.environ.get(env) or os.environ.get("SystemRoot")
    if not root:
        root = str(os.environ.get("SystemDrive", "C:")) + "\\Windows"
    return Path(root) / name

ROOT = Path(__file__).resolve().parent

# 用户硬规则：只用这七款（FontGroup）。library 里那 12 款不参与生产。
# 七款随包字体（FontGroup）的文件名。fonts.json 里这些条目的 bundled_file 为空，
# 但文件确实随包（2026-11-29 起），所以解析时优先按这张表落到 FontGroup。
FONTGROUP_FILES = {
    "方正北魏楷书_GBK": "方正北魏楷书_GBK.ttf",
    "华康魏碑W7(P)": "华康魏碑W7.ttf",
    "华康行楷体 W5": "华康行楷体W5.ttf",
    "华文新魏": "华文新魏.ttf",
    "华文行楷": "华文行楷.ttf",
    "方正楷体_GBK": "方正楷体_GBK.TTF",
    "仿宋": "仿宋_GB2312.ttf",
}

BUILTIN_FAMILIES = {
    "方正北魏楷书_GBK", "华康魏碑W7(P)", "华康行楷体 W5", "华文新魏", "华文行楷",
    "方正楷体_GBK", "仿宋",
}

MANIFEST_PATH = ROOT / "fonts.json"
LIBRARY = ROOT / "library"
INBOX = ROOT / "inbox"

SAMPLE_TEXT = "永字八法"
SAMPLE_PX = 120
MIN_FETCH_BYTES = 100_000  # 小于这个数基本是错误页而不是字体

# 只在 truly 无法判断时才用的兜底档位阈值；真实阈值写在 fonts.json 的 policy 里
DEFAULT_THRESHOLDS = {"min_ink_ratio": 0.10, "min_stroke_px": 5.0}


class FontError(RuntimeError):
    """可预期的失败：打印中文原因并以非 0 退出。"""


# ---------------------------------------------------------------- 清单读写

def load_manifest() -> dict:
    if not MANIFEST_PATH.is_file():
        raise FontError(f"找不到字体清单：{MANIFEST_PATH}")
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8-sig"))
    data.setdefault("fonts", [])
    return data


def save_manifest(data: dict) -> None:
    data["updated"] = "2026-11-05"
    MANIFEST_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def find_entry(data: dict, needle: str) -> dict | None:
    """按 id / 中文族名 / 别名匹配，大小写与空格不敏感。"""
    key = _norm(needle)
    for entry in data["fonts"]:
        names = [entry["id"], entry["family_cn"], *entry.get("aliases", [])]
        if any(_norm(n) == key for n in names):
            return entry
    # 退一步做包含匹配，便于「只记得半个名字」的场景
    for entry in data["fonts"]:
        names = [entry["id"], entry["family_cn"], *entry.get("aliases", [])]
        if any(key and key in _norm(n) for n in names):
            return entry
    return None


def _norm(text: str) -> str:
    """归一化：只留字母、数字与汉字，去掉空格/下划线/连字符/& 等标点。"""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(text).lower())


def _pad(text: str, width: int) -> str:
    """按终端显示宽度补齐（中文算 2 列），让 list 输出对齐。"""
    shown = sum(2 if "\u4e00" <= ch <= "\u9fff" or "\uff00" <= ch <= "\uffef" else 1 for ch in text)
    return text + " " * max(0, width - shown)


def thresholds(data: dict) -> dict:
    return {**DEFAULT_THRESHOLDS, **data.get("policy", {}).get("tier_thresholds", {})}


# ---------------------------------------------------------------- TTF 名称表

def _names_from_fonttools(path: Path) -> dict:
    """name 表不规范时用 fontTools 兜底，返回与 read_ttf_names 相同的结构。"""
    try:
        from fontTools.ttLib import TTFont  # type: ignore
    except Exception:  # noqa: BLE001
        raise FontError(f"字体 name 表不规范，且未安装 fontTools：{path}")
    try:
        font = TTFont(str(path), fontNumber=0, lazy=True)
        families: list[str] = []
        other: dict[int, str] = {}
        for record in font["name"].names:
            try:
                text = record.toUnicode().strip()
            except Exception:  # noqa: BLE001
                continue
            if not text:
                continue
            if record.nameID in (1, 16):
                if text not in families:
                    families.append(text)
            elif record.nameID in (4, 6):
                other.setdefault(record.nameID, text)
        if not families:
            raise FontError(f"字体里读不到族名：{path}")
        return {"families": families, "full_name": other.get(4, ""),
                "postscript": other.get(6, "")}
    except FontError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise FontError(f"读取字体名失败：{path}（{exc}）") from exc


def read_ttf_names(path: Path) -> dict:
    """解析 TTF/OTF 的 name 表，返回 family/full/postscript 等。

    只支持单字面文件（.ttf/.otf）；.ttc 需要 index，这里不处理。
    """
    data = path.read_bytes()
    if len(data) < 12:
        raise FontError(f"不是有效字体文件（太短）：{path}")
    tag = data[:4]
    if tag == b"ttcf":
        raise FontError(f"是字体集合 .ttc，需要先拆出单个字面：{path}")
    if tag not in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"typ1"):
        raise FontError(f"不是 TrueType/OpenType 字体：{path}（头 {tag!r}）")

    num_tables = struct.unpack(">H", data[4:6])[0]
    tables: dict[str, int] = {}
    for i in range(num_tables):
        rec = 12 + i * 16
        if rec + 16 > len(data):
            break
        name = data[rec : rec + 4].decode("latin-1")
        offset = struct.unpack(">I", data[rec + 8 : rec + 12])[0]
        tables[name] = offset
    if "name" not in tables:
        raise FontError(f"字体缺少 name 表：{path}")

    base = tables["name"]
    # 老字体（如 2000 年代的 GB2312）name 表偏移可能越界，必须先做边界检查
    if base + 6 > len(data):
        return _names_from_fonttools(path)
    _fmt, count, string_offset = struct.unpack(">HHH", data[base : base + 6])
    if base + 6 + count * 12 > len(data) or base + string_offset > len(data):
        return _names_from_fonttools(path)
    strings = base + string_offset
    families: list[str] = []
    other: dict[int, str] = {}
    for i in range(count):
        rec = base + 6 + i * 12
        if rec + 12 > len(data):
            break
        pid, eid, _lid, nid, length, offset = struct.unpack(">HHHHHH", data[rec : rec + 12])
        raw = data[strings + offset : strings + offset + length]
        try:
            if pid == 3:  # Windows：UTF-16BE
                text = raw.decode("utf-16-be", "ignore")
            elif pid == 0:  # Unicode
                text = raw.decode("utf-16-be", "ignore")
            elif pid == 1:  # Mac Roman
                text = raw.decode("mac-roman", "ignore")
            else:
                continue
        except Exception:  # noqa: BLE001 - 坏记录直接跳过
            continue
        text = text.strip("\x00").strip()
        if not text:
            continue
        if nid in (1, 16):  # 1=Family, 16=Typographic Family
            if text not in families:
                families.append(text)
        elif nid in (4, 6):
            other.setdefault(nid, text)
    if not families:
        raise FontError(f"字体里读不到族名：{path}")
    return {
        "families": families,
        "full_name": other.get(4, ""),
        "postscript": other.get(6, ""),
    }


# ---------------------------------------------------------------- 系统字体

def system_font_map() -> dict[str, Path]:
    """从注册表读「族名 -> 文件」。读不到就退回扫描字体目录的文件名。"""
    mapping: dict[str, Path] = {}
    try:
        import winreg  # noqa: PLC0415 - 仅 Windows 需要
    except Exception:  # noqa: BLE001
        winreg = None

    if winreg is not None:
        keys = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
        ]
        for hive, sub in keys:
            try:
                with winreg.OpenKey(hive, sub) as key:
                    index = 0
                    while True:
                        try:
                            name, value, _kind = winreg.EnumValue(key, index)
                        except OSError:
                            break
                        index += 1
                        family = re.sub(r"\s*\((TrueType|OpenType)\)\s*$", "", str(name)).strip()
                        # HKCU\...\Fonts 里可能混入非路径值（如 sdk_init_timestamp，REG_DWORD）
                        if not isinstance(value, str) or not value.strip():
                            continue
                        path = Path(value)
                        if not path.is_absolute():
                            path = _sys_dir("Fonts") / value
                        mapping.setdefault(_norm(family), path)
            except OSError:
                continue

    # 注册表不可用时，至少把 Windows 字体目录里的文件名当作弱线索
    fallback_dir = _sys_dir("Fonts")
    if fallback_dir.is_dir() and not mapping:
        for file in fallback_dir.glob("*.tt*"):
            mapping.setdefault(_norm(file.stem), file)
    return mapping


def locate_system(entry: dict, sysmap: dict[str, Path]) -> Path | None:
    """系统字体按「精确 → 前缀 → 包含」三级匹配。

    注册表里的键常带合族名（如 "SimSun & NSimSun"、"Microsoft YaHei & Microsoft YaHei UI"），
    只做精确匹配会把明明装了的字体判成缺失。
    """
    wanted = [_norm(n) for n in [entry["family_cn"], *entry.get("aliases", []),
                                 *entry.get("source", {}).get("families", [])] if n]
    for key, path in sysmap.items():
        if key in wanted and path.is_file():
            return path
    for key, path in sysmap.items():
        if any(w and len(w) >= 3 and key.startswith(w) for w in wanted) and path.is_file():
            return path
    for key, path in sysmap.items():
        if any(w and len(w) >= 4 and w in key for w in wanted) and path.is_file():
            return path
    return None


# ---------------------------------------------------------------- 存在性与校验

def resolve_path(entry: dict, sysmap: dict[str, Path]) -> tuple[Path | None, str]:
    """返回 (可用的字体文件, 状态)。状态：bundled / system / missing / mismatch。"""
    # 七款随包字体：先看 FontGroup（包里一定有），再看清单里的 bundled_file / 系统字体
    fam = entry.get("family_cn")
    fg_name = FONTGROUP_FILES.get(fam)
    if fg_name:
        fg = ROOT / "FontGroup" / fg_name
        if fg.is_file():
            return fg, "bundled"
    bundled = entry.get("bundled_file")
    if bundled:
        path = ROOT / bundled
        if not path.is_file():
            return None, "missing"
        pinned = entry.get("sha256")
        if pinned and digest(path) != pinned:
            return path, "mismatch"
        return path, "bundled"
    if entry.get("source", {}).get("kind") == "system":
        hit = locate_system(entry, sysmap)
        return (hit, "system") if hit else (None, "missing")
    return None, "missing"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- 笔画重量测量

def measure(path: Path) -> dict:
    """渲染样字，量墨迹占比与笔画真实宽度。

    ink_ratio   = 墨迹像素 / 包围盒像素（字有多"满"）
    stroke_px   = 笔画宽度，用形态学腐蚀法量：连续腐蚀到墨迹消失的次数 k，宽度 ≈ 2k。
                  比"行内连续段长度"可靠——后者会把字内空白和横向长笔混进平均值。
    """
    from PIL import Image, ImageDraw, ImageFont, ImageFilter  # noqa: PLC0415 - 仅 weigh 需要

    try:
        font = ImageFont.truetype(str(path), SAMPLE_PX, index=0)
    except OSError as exc:
        raise FontError(f"PIL 打不开字体：{path}（{exc}）") from exc

    # 背景画黑、字画白；这样 getbbox() 找到的就是墨迹包围盒（背景若为白会返回整张画布）
    canvas = Image.new("L", (SAMPLE_PX * 8, SAMPLE_PX * 3), 0)
    draw = ImageDraw.Draw(canvas)
    draw.text((SAMPLE_PX // 2, SAMPLE_PX // 2), SAMPLE_TEXT, font=font, fill=255)
    box = canvas.getbbox()
    if not box:
        raise FontError(f"渲染不出墨迹（字体可能缺字）：{path}")
    crop = canvas.crop(box)
    width, height = crop.size
    pixels = crop.load()

    ink = 0
    for y in range(height):
        for x in range(width):
            if pixels[x, y] > 128:
                ink += 1

    # 腐蚀到消失：k 次 3x3 最小滤波 ≈ 每边蚀掉 k 像素，所以笔画宽度 ≈ 2k
    mask = crop.point(lambda v: 255 if v > 128 else 0)
    k = 0
    while k < 40:
        eroded = mask.filter(ImageFilter.MinFilter(3))
        if eroded.getbbox() is None:
            break
        mask = eroded
        k += 1

    area = max(1, width * height)
    return {
        "ink_ratio": round(ink / area, 4),
        "stroke_px": 2 * k,
        "sample_px": SAMPLE_PX,
        "bbox": [width, height],
    }


def classify(metrics: dict, limit: dict) -> str:
    if metrics["ink_ratio"] >= limit["min_ink_ratio"] and metrics["stroke_px"] >= limit["min_stroke_px"]:
        return "title_ok"
    return "accent_only"


# ---------------------------------------------------------------- 命令

def cmd_list(args: argparse.Namespace) -> int:
    data = load_manifest()
    sysmap = system_font_map()
    rows = []
    for entry in data["fonts"]:
        path, status = resolve_path(entry, sysmap)
        rows.append(
            {
                "id": entry["id"],
                "family": entry["family_cn"],
                "script": entry.get("script", ""),
                "display": "是" if entry.get("display_grade") else "否",
                "tier": entry.get("tier") or "未测",
                "status": status,
                "redist": "可" if entry.get("license", {}).get("redistributable") else "不可",
                "file": str(path) if path else "",
            }
        )
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    header = (_pad("id", 20) + _pad("族名", 18) + _pad("书体", 10) + _pad("标题级", 8)
              + _pad("档位", 14) + _pad("状态", 12) + "可分发")
    print(header)
    print("-" * 96)
    for r in rows:
        print(
            _pad(r["id"], 20) + _pad(r["family"], 18) + _pad(r["script"], 10)
            + _pad(r["display"], 8) + _pad(r["tier"], 14) + _pad(r["status"], 12) + r["redist"]
        )
    present = [r for r in rows if r["status"] in ("bundled", "system")]
    title_ok = [r for r in rows if r["display"] == "是" and r["tier"] == "title_ok"]
    print("-" * 96)
    print(f"可用 {len(present)} / {len(rows)} 款；可直接做标题 {len(title_ok)} 款"
          + (f"（{', '.join(r['family'] for r in title_ok)}）" if title_ok else "（无！标题字体缺失）"))
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    data = load_manifest()
    sysmap = system_font_map()
    print(f"系统字体映射 {len(sysmap)} 条（来自注册表）")
    changed = 0
    for entry in data["fonts"]:
        path, status = resolve_path(entry, sysmap)
        if status in ("bundled", "system") and entry.get("status") != status:
            entry["status"] = status
            changed += 1
        print(f"  {entry['family_cn']:<16} {status:<10} {path if path else '—'}")
    if changed:
        save_manifest(data)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    data = load_manifest()
    sysmap = system_font_map()
    problems: list[str] = []
    warnings: list[str] = []
    for entry in data["fonts"]:
        path, status = resolve_path(entry, sysmap)
        if status == "mismatch":
            problems.append(f"{entry['family_cn']}：sha256 与清单不一致（文件被改动或替换）")
        if not entry.get("license", {}).get("type"):
            problems.append(f"{entry['family_cn']}：缺少 license.type")
        if status == "missing" and entry.get("required"):
            problems.append(f"{entry['family_cn']}：标记为必需但文件缺失")
        elif status == "missing" and entry.get("license", {}).get("redistributable"):
            warnings.append(f"{entry['family_cn']}：可下载但尚未取回（fonttool.py fetch {entry['id']}）")

    title_ok = [
        e for e in data["fonts"]
        if e.get("display_grade") and e.get("tier") == "title_ok"
        and resolve_path(e, sysmap)[1] in ("bundled", "system")
    ]
    if not title_ok:
        problems.append("没有任何可用且已测的书法标题字体：标题规则无法满足")

    for w in warnings:
        print("  · 提示：", w)
    if problems:
        print("校验失败：")
        for p in problems:
            print("  ✗", p)
        return 2
    print(f"校验通过：{len(data['fonts'])} 款登记，标题可用 {len(title_ok)} 款"
          f"（{', '.join(e['family_cn'] for e in title_ok)}）")
    return 0


def cmd_weigh(args: argparse.Namespace) -> int:
    data = load_manifest()
    sysmap = system_font_map()
    limit = thresholds(data)
    targets = data["fonts"] if args.all else [
        e for e in data["fonts"] if e.get("bundled_file") or e.get("source", {}).get("kind") == "system"
    ]
    measured = 0
    for entry in targets:
        path, status = resolve_path(entry, sysmap)
        if not path or status == "mismatch":
            continue
        try:
            metrics = measure(path)
        except FontError as exc:
            print(f"  ! {entry['family_cn']}：{exc}")
            continue
        tier = classify(metrics, limit)
        entry["metrics"] = metrics
        entry["tier"] = tier
        measured += 1
        print(
            f"  {entry['family_cn']:<16} ink={metrics['ink_ratio']:.4f} "
            f"stroke={metrics['stroke_px']:.2f}px  -> {tier}"
        )
    save_manifest(data)
    print(f"已测 {measured} 款；阈值 min_ink_ratio={limit['min_ink_ratio']} "
          f"min_stroke_px={limit['min_stroke_px']}")
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    data = load_manifest()
    targets: list[dict] = []
    if args.all_ofl:
        targets = [
            e for e in data["fonts"]
            if e.get("license", {}).get("redistributable") and not (ROOT / (e.get("bundled_file") or "x")).is_file()
        ]
    else:
        for needle in args.names:
            entry = find_entry(data, needle)
            if not entry:
                raise FontError(f"清单里没有这个字体：{needle}")
            targets.append(entry)

    if not targets:
        print("没有需要下载的字体")
        return 0

    LIBRARY.mkdir(parents=True, exist_ok=True)
    for entry in targets:
        source = entry.get("source", {})
        url = source.get("url")
        if not url:
            print(f"  - {entry['family_cn']}：没有下载源（{source.get('kind')}），跳过")
            continue
        if not entry.get("license", {}).get("redistributable"):
            raise FontError(f"{entry['family_cn']} 是不可再分发的商业字体，禁止自动下载；请走 import 通道")
        print(f"  下载 {entry['family_cn']} <- {url}")
        payload = _http_get(url)
        if len(payload) < MIN_FETCH_BYTES:
            raise FontError(f"下载内容过小（{len(payload)} 字节），疑似错误页：{url}")
        target = ROOT / (entry.get("bundled_file") or f"library/{Path(url).name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".part")
        tmp.write_bytes(payload)
        try:
            read_ttf_names(tmp)  # 确认真的是字体，不是伪装成 ttf 的 HTML
        except FontError:
            tmp.unlink(missing_ok=True)
            raise
        new_hash = digest(tmp)
        pinned = entry.get("sha256")
        if pinned and pinned != new_hash:
            tmp.unlink(missing_ok=True)
            raise FontError(f"sha256 校验失败：{entry['family_cn']}（清单 {pinned[:12]}… 实际 {new_hash[:12]}…）")
        tmp.replace(target)
        entry["bundled_file"] = str(target.relative_to(ROOT)).replace("\\", "/")
        entry["sha256"] = new_hash
        entry["size_bytes"] = target.stat().st_size
        entry["status"] = "bundled"
        print(f"    ok  {entry['bundled_file']}  {target.stat().st_size / 1e6:.1f} MB  sha256={new_hash[:12]}…")
    save_manifest(data)
    return 0


def _http_get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "ppt-helper-fonttool/1"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - 固定白名单源
            return response.read()
    except Exception as exc:  # noqa: BLE001
        raise FontError(f"下载失败：{url}（{exc}）") from exc


def cmd_import(args: argparse.Namespace) -> int:
    data = load_manifest()
    if args.paths:
        raw: list[Path] = []
        for item in args.paths:
            if any(ch in item for ch in "*?["):  # 允许直接写通配符（bash 风格）
                raw.extend(sorted(ROOT.glob(item)) or sorted(Path().glob(item)))
            else:
                raw.append(Path(item))
        paths = [p for p in raw if p.suffix.lower() in {".ttf", ".otf"}]
    else:
        paths = sorted(p for p in INBOX.glob("*") if p.suffix.lower() in {".ttf", ".otf"})
    if not paths:
        print(f"inbox 里没有字体文件：{INBOX}")
        print("把 .ttf/.otf 复制进去再运行，或直接给路径：fonttool.py import <字体文件路径>")
        return 0

    LIBRARY.mkdir(parents=True, exist_ok=True)
    added = 0
    for src in paths:
        if not src.is_file():
            print(f"  ! 跳过（不存在）：{src}")
            continue
        names = read_ttf_names(src)
        entry = _match_entry(data, names)
        if entry is not None and entry.get("source", {}).get("kind") == "system":
            print(f"  ! {entry['family_cn']} 是系统字体：只按名引用，不复制进库（避免误分发系统字库）")
            continue
        if entry is None:
            entry = _new_entry_from(src, names)
            data["fonts"].append(entry)
            print(f"  + 新字体入清单：{entry['family_cn']}（许可证未知，已标为不可分发，请补 license）")
        target_name = entry.get("bundled_file") or f"library/{entry['id']}{src.suffix.lower()}"
        target = ROOT / target_name
        if src.resolve() != target.resolve():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
        entry["bundled_file"] = str(target.relative_to(ROOT)).replace("\\", "/")
        entry["sha256"] = digest(target)
        entry["size_bytes"] = target.stat().st_size
        entry["status"] = "bundled"
        added += 1
        print(f"  ✓ {entry['family_cn']:<16} -> {entry['bundled_file']}  "
              f"{entry['size_bytes'] / 1e6:.1f} MB  sha256={entry['sha256'][:12]}…")
        if entry.get("tier") is None:
            print("     档位未测，接着跑：fonttool.py weigh")
    save_manifest(data)
    print(f"导入 {added} 个文件")
    return 0


def _match_entry(data: dict, names: dict) -> dict | None:
    wanted = {_norm(n) for n in [*names["families"], names.get("full_name", ""), names.get("postscript", "")] if n}
    for entry in data["fonts"]:
        known = {_norm(n) for n in [entry["family_cn"], *entry.get("aliases", [])] if n}
        if wanted & known:
            return entry
    # 再做一次包含匹配（字体族名常见截断/后缀差异）
    for entry in data["fonts"]:
        known = [_norm(n) for n in [entry["family_cn"], *entry.get("aliases", [])] if n]
        if any(k and (k in w or w in k) for k in known for w in wanted if len(w) >= 3 and len(k) >= 3):
            return entry
    return None


def _new_entry_from(src: Path, names: dict) -> dict:
    family = names["families"][0]
    slug = re.sub(r"[^a-z0-9]+", "_", _norm(names.get("postscript") or family))[:24].strip("_") or "font"
    return {
        "id": slug,
        "family_cn": family,
        "aliases": sorted({*names["families"], names.get("full_name", ""), names.get("postscript", "")} - {""}),
        "script": "unknown",
        "style_desc": f"由 {src.name} 自动登记，请补充风格描述",
        "display_grade": False,
        "roles": ["body"],
        "license": {"type": "unknown", "holder": "", "redistributable": False, "note": "导入时未提供许可证，需人工确认"},
        "source": {"kind": "inbox", "hint": f"用户导入：{src.name}"},
        "bundled_file": None,
        "sha256": None,
        "size_bytes": None,
        "tier": None,
        "metrics": None,
    }


def cmd_resolve(args: argparse.Namespace) -> int:
    data = load_manifest()
    sysmap = system_font_map()
    limit = thresholds(data)
    role = args.role
    pool = [
        e for e in data["fonts"]
        if role in e.get("roles", []) and resolve_path(e, sysmap)[1] in ("bundled", "system")
    ]

    # 硬规则：标题/正文只用包内七款（FontGroup）。library 那 12 款（OFL 等）不在七款内，
    # 2026-11-29 实测 `resolve --role title` 默认给了「马善政毛笔楷书」——违反规则，故默认限七款。
    scope = getattr(args, "scope", "builtin")
    if scope == "builtin":
        builtin = [e for e in pool if e.get("family_cn") in BUILTIN_FAMILIES]
        if not builtin and role in ("quote", "accent"):
            # 七款里没有 quote/accent 专用款（那是 library 里的龙藏体/站酷快乐体），
            # 这两种角色不是硬规则覆盖范围：退回正文字体，并明说。
            print(f"（七款里没有 {role} 专用字体，按规则用正文字体）", file=sys.stderr)
            fallback = [e for e in data["fonts"]
                        if e.get("family_cn") in BUILTIN_FAMILIES and "body" in e.get("roles", [])]
            if fallback:
                return _ok(fallback[0], resolve_path(fallback[0], sysmap)[0], role, args.json)
        if not builtin:
            return _fail(f"包内七款里没有能胜任 {role} 的字体（硬规则只允许这七款）",
                         _candidates(pool, role, data, limit))
        pool = builtin

    if args.family and getattr(args, "scope", "builtin") == "builtin":
        fam_entry = find_entry(data, args.family)
        if fam_entry is not None and fam_entry.get("family_cn") not in BUILTIN_FAMILIES:
            return _fail(f"「{fam_entry['family_cn']}」不在包内七款内（硬规则），不能用于生产；"
                         f"确要用于试验请加 --scope all", [])

    if args.family:
        entry = find_entry(data, args.family)
        if entry is None:
            return _fail(f"清单里没有「{args.family}」", _candidates(pool, role, data, limit))
        path, status = resolve_path(entry, sysmap)
        if status == "missing":
            return _fail(f"「{entry['family_cn']}」未安装也未内置（{_source_hint(entry)}）",
                         _candidates(pool, role, data, limit))
        if status == "mismatch":
            return _fail(f"「{entry['family_cn']}」文件与清单 sha256 不符，拒绝使用", [])
        problem = _role_problem(entry, role, limit)
        if problem:
            return _fail(f"「{entry['family_cn']}」不能用作 {role}：{problem}",
                         _candidates(pool, role, data, limit))
        return _ok(entry, path, role, args.json)

    qualified = [e for e in pool if not _role_problem(e, role, limit)]
    if not qualified:
        return _fail(f"没有任何字体可以胜任 {role} 角色",
                     _candidates(pool, role, data, limit))
    qualified.sort(key=lambda e: (not e.get("license", {}).get("redistributable"), e.get("tier") != "title_ok",
                                  -((e.get("metrics") or {}).get("ink_ratio") or 0)))
    return _ok(qualified[0], resolve_path(qualified[0], sysmap)[0], role, args.json)


def _role_problem(entry: dict, role: str, limit: dict) -> str | None:
    if role == "title":
        if not entry.get("display_grade"):
            return "不是 display 级标题字体（印刷楷体/黑体不算书法体）"
        if entry.get("tier") is None:
            return "笔画重量未测，先跑 fonttool.py weigh"
        if entry.get("tier") != "title_ok":
            metrics = entry.get("metrics") or {}
            return (f"笔画太细（ink_ratio={metrics.get('ink_ratio')} < {limit['min_ink_ratio']} "
                    f"或 stroke={metrics.get('stroke_px')}px < {limit['min_stroke_px']}px），只能做点缀")
    return None


def _ok(entry: dict, path: Path, role: str, as_json: bool) -> int:
    if as_json:
        print(json.dumps({
            "role": role,
            "family": entry["family_cn"],
            "file": str(path),
            "tier": entry.get("tier"),
            "license": entry.get("license", {}).get("type"),
        }, ensure_ascii=False, indent=2))
    else:
        print(f"{role}: {entry['family_cn']}  ->  {path}")
        print(f"  档位={entry.get('tier')}  许可证={entry.get('license', {}).get('type')}")
    return 0


def _candidates(pool: list[dict], role: str, data: dict, limit: dict) -> list[str]:
    out = []
    for entry in pool:
        problem = _role_problem(entry, role, limit)
        out.append(f"{entry['family_cn']}（{'可用' if not problem else problem}）")
    return out or ["（清单里没有装了且角色匹配的字体）"]


def _source_hint(entry: dict) -> str:
    source = entry.get("source", {})
    kind = source.get("kind")
    if kind == "inbox":
        return "把字体文件放进 new/fonts/inbox/ 后运行 fonttool.py import"
    if kind in ("github_raw", "github_release"):
        return f"可下载：fonttool.py fetch {entry['id']}"
    if kind == "system":
        return "本机未安装该系统字体"
    return "无可用来源"


def _fail(message: str, candidates: list[str]) -> int:
    print(f"✗ {message}", file=sys.stderr)
    if candidates:
        print("  候选：", file=sys.stderr)
        for item in candidates:
            print(f"    - {item}", file=sys.stderr)
    return 2


def cmd_install(args: argparse.Namespace) -> int:
    """把库内字体注册到「当前用户」字体目录，让 PowerPoint / 浏览器能直接用到。

    只写 HKCU（当前用户），不动系统级 HKLM，也不进系统字体目录，卸载容易。
    """
    import os  # noqa: PLC0415

    data = load_manifest()
    sysmap = system_font_map()
    local_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"
    targets = [
        e for e in data["fonts"]
        if resolve_path(e, sysmap)[1] == "bundled" and (not args.pack or e.get("license", {}).get("redistributable"))
    ]
    if not targets:
        print("库里没有可注册的字体")
        return 0

    try:
        import winreg  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        raise FontError(f"只有 Windows 可以注册字体：{exc}") from exc

    key_path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
    print(f"{'[dry-run] ' if args.dry_run else ''}注册 {len(targets)} 款到当前用户：{local_dir}")
    for entry in targets:
        path, _status = resolve_path(entry, sysmap)
        assert path is not None
        names = read_ttf_names(path)
        family = names["families"][0]
        target = local_dir / path.name
        print(f"  {family:<20} {path.name}")
        if args.dry_run:
            continue
        local_dir.mkdir(parents=True, exist_ok=True)
        # 重复注册时目标文件可能被字体缓存/Office 占用（WinError 32）：同尺寸就跳过
        if target.exists() and target.stat().st_size == path.stat().st_size:
            print("    （已注册过，跳过复制）")
        else:
            shutil.copy2(path, target)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, f"{family} (TrueType)", 0, winreg.REG_SZ, str(target))
    if not args.dry_run:
        print("完成。重开 PowerPoint / 刷新页面后生效。卸载：删掉上面这些文件与 HKCU 注册项。")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    data = load_manifest()
    sysmap = system_font_map()
    target_dir = Path(args.to).expanduser().resolve()
    lib_dir = target_dir / "library"
    lib_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for entry in data["fonts"]:
        path, status = resolve_path(entry, sysmap)
        if status != "bundled" or not path:
            continue
        if args.pack and not entry.get("license", {}).get("redistributable"):
            continue
        # 保持 library/ 结构：清单里的 bundled_file 是相对 fonts/ 的路径，
        # 平铺到根目录会让"装好的那份清单"自己找不到字体。
        shutil.copy2(path, lib_dir / path.name)
        copied += 1
        print(f"  导出 library/{path.name}")
    shutil.copy2(MANIFEST_PATH, target_dir / "fonts.json")
    if args.pack:
        # 随包附带许可证正文（OFL 要求）
        lic_src = ROOT / "LICENSES"
        if lic_src.is_dir():
            shutil.copytree(lic_src, target_dir / "LICENSES", dirs_exist_ok=True)
    print(f"已导出 {copied} 个字体文件到 {lib_dir}"
          + ("（仅可分发字体）" if args.pack else "（含仅本机可用字体，勿对外分发）"))
    return 0


# ---------------------------------------------------------------- 文档内嵌字体

def read_eot_header(data: bytes) -> dict:
    """解析 EOT 头。Word/WPS 把嵌入字体存成 EOT（常带 MTX 压缩）。

    头 8 字节是 EOTSize / FontDataSize，紧接着是 Version / Flags；
    之后 82 字节固定头，再往后是变长的族名/样式名等字符串。
    Flags 的 0x4 位表示字体数据被 MicroType Express 压缩过。
    """
    if len(data) < 16:
        raise FontError("不是 EOT（长度不足）")
    eot_size, font_size = struct.unpack("<II", data[:8])
    version, flags = struct.unpack("<II", data[8:16])
    pos = 82
    names: dict[str, str] = {}
    for key in ("family", "style", "version_name", "full_name"):
        if pos + 2 > len(data):
            break
        (length,) = struct.unpack("<H", data[pos:pos + 2])
        pos += 2
        raw = data[pos:pos + length]
        pos += length
        try:
            names[key] = raw.decode("utf-16-le").rstrip("\x00")
        except Exception:  # noqa: BLE001
            names[key] = raw.decode("latin-1", "ignore").rstrip("\x00")
    return {
        "eot_size": eot_size,
        "font_size": font_size,
        "version": version,
        "flags": flags,
        "compressed": bool(flags & 0x4),
        **names,
    }


def _title_font_names(manifest: dict) -> dict[str, str]:
    """返回 {可接受的标题族名/别名: 规范族名}（只含内置且 title_ok 的）。"""
    allowed: dict[str, str] = {}
    for item in manifest.get("fonts", []):
        if item.get("tier") != "title_ok" or not item.get("bundled_file"):
            continue
        family = item.get("family_cn") or item.get("id")
        for name in [family, *item.get("aliases", [])]:
            if name:
                allowed[name.strip().lower()] = family
    return allowed


def cmd_check_deck(args: argparse.Namespace) -> int:
    """检查成品：标题不能用"默认字体"，且要写明字体族名。

    三条判定（对应三种真实失败）：
      FONT-01 error：标题没有显式字体 → 继承主题，换机器一定回退
      FONT-02 error：标题用了默认字体（微软雅黑/宋体/黑体/Arial…）→ 就是"没用内置字体"
      FONT-03 提示：标题字体不是内置的（如作者自带的"汉标榜样毛笔楷体"）→ 能用，但换机器会丢

    为什么必须机检：模型天然会回退到默认字体，光在提示词里写"必须用书法体"不够。
    """
    from pptx import Presentation

    DEFAULT_FONTS = {
        "微软雅黑", "microsoft yahei", "microsoft yahei ui", "msyh",
        "宋体", "simsun", "新宋体", "nsimsun", "黑体", "simhei",
        "等线", "dengxian", "arial", "calibri", "times new roman",
        "仿宋", "fangsong", "楷体", "kaiti", "思源黑体", "noto sans cjk sc",
    }

    deck = Path(args.deck)
    if not deck.is_file():
        raise FontError(f"找不到文件：{deck}")
    manifest = load_manifest()
    allowed = _title_font_names(manifest)

    prs = Presentation(str(deck))
    findings = []
    title_pages = 0
    for idx, slide in enumerate(prs.slides, 1):
        runs = []
        for shape in slide.shapes:
            if not shape.has_text_frame or not shape.text_frame.text.strip():
                continue
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    if run.font.size:
                        runs.append((run.font.size.pt, run.font.name, run.text.strip()[:12]))
        if not runs:
            continue
        runs.sort(key=lambda r: -r[0])
        size, name, text = runs[0]
        if size < args.title_min:
            continue
        title_pages += 1
        if not name:
            findings.append({"page": idx, "code": "FONT-01", "level": "error",
                             "message": f"标题「{text}」没有显式字体（继承主题，换机器会回退）",
                             "fix": "把 font.name 写成内置标题字体的族名"})
            continue
        key = name.strip().lower()
        if key in DEFAULT_FONTS:
            findings.append({"page": idx, "code": "FONT-02", "level": "error",
                             "message": f"标题用了默认字体「{name}」——等于没用内置书法体",
                             "fix": "改用：" + "、".join(sorted(set(allowed.values())))})
        elif key not in allowed:
            findings.append({"page": idx, "code": "FONT-03", "level": "warn",
                             "message": f"标题「{name}」不是内置字体（能用，但换机器会丢）",
                             "fix": "要跨机器一致就换成内置 9 款之一"})

    mark = {"error": "✗", "warn": "·"}
    for f in sorted(findings, key=lambda x: (x["level"] != "error", x["page"])):
        print(f"  {mark[f['level']]} [第{f['page']:02d}页] {f['code']}：{f['message']}")
        print(f"      → {f['fix']}")
    errors = sum(1 for f in findings if f["level"] == "error")
    print(f"检查 {len(prs.slides)} 页，标题页 {title_pages} 页，"
          f"error {errors} / 提示 {len(findings) - errors}；可接受标题字体 {len(set(allowed.values()))} 款")
    return 2 if errors else 0


USER_SEVEN = ["fz_weibei_gbk", "df_weibei_w", "df_xingkai_w5", "st_xinwei", "st_xingkai",
              "fz_kaiti_gbk", "fangsong_gb2312"]
PLAN_KEYS = ("大标题", "小标题", "正文")


def _family_map(manifest: dict) -> dict[str, dict]:
    """别名/族名 -> 字体条目（用于宽松匹配 PowerPoint 里可能出现的写法）。"""
    mapping: dict[str, dict] = {}
    for item in manifest.get("fonts", []):
        for name in [item.get("family_cn"), item.get("id"), *item.get("aliases", [])]:
            if name:
                mapping[str(name).strip().lower()] = item
    return mapping


def _lookup(mapping: dict[str, dict], name: str) -> dict | None:
    return mapping.get(str(name or "").strip().lower())


def cmd_plan(args: argparse.Namespace) -> int:
    """字体方案：开工前先定 大标题/小标题/正文，只用用户指定的 7 款。"""
    manifest = load_manifest()
    mapping = _family_map(manifest)
    seven = [f for f in manifest.get("fonts", []) if f.get("id") in USER_SEVEN]

    if args.action == "init":
        titles = [f["family_cn"] for f in seven if f.get("tier") == "title_ok"]
        subs = [f["family_cn"] for f in seven if f.get("tier") in ("title_ok", "accent_only")]
        plan = {
            "_说明": "开工前先定死这三档；只许用这 7 款里的字体。改这一份，不要边做边换。",
            "_七款": [f["family_cn"] for f in seven],
            "_可做大标题": titles,
            "大标题": titles[0] if titles else "",
            "小标题": (subs[-1] if subs else ""),
            "正文": "仿宋" if any(f["id"] == "fangsong_gb2312" for f in seven) else (subs[0] if subs else ""),
            "理由": "",
        }
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已写字体方案模板：{out}")
        print("  可做大标题：" + "、".join(titles))
        print("  七款：  " + "、".join(f['family_cn'] for f in seven))
        return 0

    plan_path = Path(args.plan)
    if not plan_path.is_file():
        raise FontError(f"找不到字体方案：{plan_path}（先跑 plan init）")
    plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    problems: list[str] = []
    resolved: dict[str, dict] = {}
    allowed_seven = {f["family_cn"] for f in seven}
    for key in PLAN_KEYS:
        value = str(plan.get(key, "")).strip()
        if not value:
            problems.append(f"方案缺「{key}」")
            continue
        item = _lookup(mapping, value)
        if item is None:
            problems.append(f"「{key}」= {value} 不在本机字体库")
            continue
        if item["family_cn"] not in allowed_seven:
            problems.append(f"「{key}」= {value} 不在你指定的 7 款里")
        resolved[key] = item
    if resolved.get("大标题") and resolved["大标题"].get("tier") != "title_ok":
        problems.append(f"「大标题」= {plan.get('大标题')} 实测笔宽不足（{resolved['大标题'].get('tier')}），不能做标题")

    deck_findings: list[dict] = []
    if args.deck:
        from pptx import Presentation
        deck = Path(args.deck)
        if not deck.is_file():
            raise FontError(f"找不到成品：{deck}")
        # 正文例外：七款里没有黑体，正文允许用系统黑体（标题/小标题仍必须来自七款）
        allowed_names = {item["family_cn"] for item in resolved.values() if item}
        allowed_names |= {"微软雅黑", "Microsoft YaHei", "Microsoft YaHei UI", "MSYH"}
        title_name = resolved.get("大标题", {}).get("family_cn")
        prs = Presentation(str(deck))
        for idx, slide in enumerate(prs.slides, 1):
            runs = []
            for shape in slide.shapes:
                if not shape.has_text_frame or not shape.text_frame.text.strip():
                    continue
                for para in shape.text_frame.paragraphs:
                    for run in para.runs:
                        name = (run.font.name or "").strip()
                        if not name:
                            continue
                        item = _lookup(mapping, name)
                        fam = item["family_cn"] if item else name
                        runs.append((run.font.size.pt if run.font.size else 0, fam, run.text.strip()[:10]))
            for _, fam, text in runs:
                if fam not in allowed_names:
                    deck_findings.append({"page": idx, "code": "FONT-11", "level": "error",
                                          "message": f"用了方案外的字体「{fam}」（文案：{text}）",
                                          "fix": f"方案只允许：{'、'.join(sorted(allowed_names))}"})
                    break
            if runs:
                runs.sort(key=lambda r: -r[0])
                top = runs[0]
                if title_name and top[1] != title_name:
                    deck_findings.append({"page": idx, "code": "FONT-10", "level": "error",
                                          "message": f"最大字号用的是「{top[1]}」（{top[2]}），方案规定大标题用「{title_name}」",
                                          "fix": "统一成大标题字体，别逐页换"})

    for msg in problems:
        print(f"  ✗ [方案] FONT-09：{msg}")
    for f in deck_findings:
        print(f"  ✗ [第{f['page']:02d}页] {f['code']}：{f['message']}")
        print(f"      → {f['fix']}")
    ok = not problems and not deck_findings
    print(f"字体方案检查：方案问题 {len(problems)} 条，成品问题 {len(deck_findings)} 条")
    return 0 if ok else 2


def cmd_doc_fonts(args: argparse.Namespace) -> int:
    """读 PPTX/DOCX/XLSX 里的内嵌字体，对照清单报缺。

    用途：拿到一份模板就知道它"用了哪些字体、本机缺哪个"，
    不必等渲染出来发现标题变成宋体才回头查。
    """
    import zipfile  # noqa: PLC0415

    data = load_manifest()
    sysmap = system_font_map()
    total_missing = 0
    for doc_arg in args.docs:
        doc = Path(doc_arg)
        if not doc.is_file():
            raise FontError(f"文件不存在：{doc}")
        print("=" * 90)
        print(f"{doc.name}")
        if doc.suffix.lower() in {".ttf", ".otf"}:
            names = read_ttf_names(doc)
            print(f"  单字体文件：{names['families'][0]}")
            continue
        try:
            with zipfile.ZipFile(doc) as archive:
                entries = [
                    n for n in archive.namelist()
                    if re.search(r"/fonts?/[^/]+\.(fntdata|odttf|eot)$", n, re.IGNORECASE)
                ]
                seen: dict[tuple, str] = {}
                for name in sorted(entries):
                    payload = archive.read(name)
                    try:
                        info = read_eot_header(payload)
                    except FontError:
                        print(f"  {name.split('/')[-1]:<18} 无法解析（非 EOT）")
                        continue
                    family = info.get("family") or "?"
                    key = (family, info["font_size"])
                    if key in seen:
                        print(f"  {name.split('/')[-1]:<18} 与 {seen[key]} 相同（{family}）")
                        continue
                    seen[key] = name.split("/")[-1]
                    entry = find_entry(data, family)
                    if entry and resolve_path(entry, sysmap)[1] in ("bundled", "system"):
                        state = f"已就绪（{entry['family_cn']}）"
                    elif entry:
                        state = f"清单有、文件缺：{_source_hint(entry)}"
                        total_missing += 1
                    else:
                        state = "不在清单里"
                        total_missing += 1
                    print(f"  {name.split('/')[-1]:<18} 族名={family:<22} "
                          f"{info['font_size'] / 1e6:5.1f}MB "
                          f"{'MTX压缩' if info['compressed'] else '未压缩'}"
                          f"  -> {state}")
        except zipfile.BadZipFile as exc:
            raise FontError(f"不是有效的 OOXML 文件：{doc}（{exc}）") from exc
    print("=" * 90)
    print(f"需要处理的字体 {total_missing} 处（'清单有、文件缺' 可按提示 fetch / import）")
    return 0


# ---------------------------------------------------------------- 入口

def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="字体清单 / 内置 / 下载 / 测量 / 解析")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("list", help="列出清单与可用状态")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("scan", help="扫描本机并回写系统字体状态")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("verify", help="校验哈希、许可证与标题可用性")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("weigh", help="测量笔画重量并回写档位")
    p.add_argument("--all", action="store_true", help="连未内置的也测（能打开就测）")
    p.set_defaults(func=cmd_weigh)

    p = sub.add_parser("fetch", help="从清单里的定向源下载字体")
    p.add_argument("names", nargs="*", help="字体 id / 中文名 / 别名")
    p.add_argument("--all-ofl", action="store_true", help="下载所有缺失的可分发字体")
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("import", help="把字体文件收进 library/ 并登记")
    p.add_argument("paths", nargs="*")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("resolve", help="按角色解析出字体文件（失败即报错，不回退）")
    p.add_argument("--role", required=True, choices=["title", "subtitle", "body", "quote", "accent"])
    p.add_argument("--scope", default="builtin", choices=["builtin", "all"],
                   help="builtin（默认）=只用包内七款 FontGroup，符合硬规则；all=含 library 的 12 款")
    p.add_argument("--family")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("export", help="导出字体到目录（供打包）")
    p.add_argument("--to", required=True)
    p.add_argument("--pack", action="store_true", help="只导出许可证允许分发的字体")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("plan", help="字体方案：开工前定 大标题/小标题/正文")
    p.add_argument("action", choices=["init", "check"])
    p.add_argument("--plan", default="10-字体方案.json")
    p.add_argument("--deck")
    p.add_argument("-o", "--out", default="10-字体方案.json")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("check-deck", help="检查成品标题字体是否用了内置字体")
    p.add_argument("deck")
    p.add_argument("--title-min", type=float, default=24.0, help="≥ 该字号视为标题")
    p.set_defaults(func=cmd_check_deck)

    p = sub.add_parser("doc-fonts", help="读 PPTX/DOCX 里内嵌的字体，对照清单报缺")
    p.add_argument("docs", nargs="+")
    p.set_defaults(func=cmd_doc_fonts)

    p = sub.add_parser("install", help="把库内字体注册到当前用户字体目录（Windows）")
    p.add_argument("--pack", action="store_true", help="只注册可分发字体")
    p.add_argument("--dry-run", action="store_true", help="只打印将要做的事")
    p.set_defaults(func=cmd_install)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except FontError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
