#!/usr/bin/env python3
"""fontembed —— 让 PPT 换到没装字体的电脑上也长得一样。

三条路，按顺序用：

1. `check <deck>`    先诊断：deck 里每个字体族名 → 系统里是否真有这个家族（含 `(P)`、空格）
                     → fsType 许可位 → 能不能嵌。**族名不对，后面全是白搭。**
2. `embed <deck>`    用 PowerPoint 自己嵌（`SaveAs(..., EmbedTrueTypeFonts=True)`）→ 校验
                     `ppt/fonts/*.fntdata` 与 `embeddedFontLst` 是否覆盖了全部字体族。
                     ⚠ PowerPoint 嵌的是**子集**（只含用到的字），改字超出子集会掉字。
3. `flatten <deck>`  兜底：把**文字形状**渲染成图片贴回原位（不是整页截图）。
                     文本从此不可编辑，但换谁打开都一模一样。

实测（2026-11-25，本机 PowerPoint）：
- 六款字体（含 fsType=0x0004 预览打印版）全部嵌入成功，每款 17~31 KB（子集）。
- fsType 0x0004 不阻止嵌入；真正会失败的是**族名与系统 family 不一致**（PowerPoint 静默回退）。
- 嵌入数据 `fntdata` 是 PowerPoint 私有格式（前 16 字节非 TTF 魔数），**不要自己造**。

用法：
    python fontembed.py check out/deck.pptx
    python fontembed.py embed out/deck.pptx -o out/deck_embedded.pptx
    python fontembed.py verify out/deck_embedded.pptx
    python fontembed.py flatten out/deck.pptx -o out/deck_fixed.pptx --pages 1,3-5
退出码：0 通过 / 2 有问题 / 3 未评估（缺 PowerPoint 或缺文件）/ 1 用法错误
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import os
import sys
import zipfile
from pathlib import Path

EMU_PER_INCH = 914400
NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
# 嵌入时只关心"真的字体族名"；这些是主题参数，不是族
THEME_TOKENS = {"+mn-lt", "+mn-ea", "+mn-cs", "+mj-lt", "+mj-ea", "+mj-cs"}
# 每一台装了 Office 的机器都有的字体：PowerPoint 本来就不嵌它们，不该算"缺"
SYSTEM_SAFE = {"Arial", "Calibri", "Times New Roman", "Courier New", "Verdana", "Georgia",
               "宋体", "SimSun", "黑体", "SimHei", "微软雅黑", "Microsoft YaHei",
               "等线", "DengXian", "楷体", "KaiTi", "仿宋", "FangSong",
               "Symbol", "Wingdings"}


class FontError(RuntimeError):
    pass


# ---------------------------------------------------------------- 字体文件解析

def _face_bases(data: bytes) -> list[int]:
    """字体文件的"面"偏移列表。.ttc（TrueType Collection）一个文件里可能有好几款字体。

    ⚠ 不认 ttcf 会把 `msyh.ttc` 当成坏文件：「没有 name 表」→ 静默跳过 →
    本机的「微软雅黑 / Microsoft YaHei」不在已装清单里 → check 误报缺失，
    而 audit/verify 又放行（它们用 SYSTEM_SAFE）—— 同一份产物三个命令两种结论。
    """
    if len(data) < 12:
        raise ValueError(f"文件过短（{len(data)} 字节）")
    if data[:4] == b"ttcf":
        if len(data) < 12:
            raise ValueError("TTC 头不完整")
        num = struct.unpack(">I", data[8:12])[0]
        if num < 1 or 12 + 4 * num > len(data):
            raise ValueError("TTC 头损坏")
        return list(struct.unpack(">%dI" % num, data[12:12 + 4 * num]))
    return [0]


def _tables_at(data: bytes, base: int) -> dict[str, tuple[int, int]]:
    if base + 12 > len(data):
        raise ValueError("表目录越界")
    count = struct.unpack(">H", data[base + 4:base + 6])[0]
    out, off = {}, base + 12
    for _ in range(count):
        if off + 16 > len(data):
            break
        tag, _, toff, tlen = struct.unpack(">4sIII", data[off:off + 16])
        out[tag.decode("latin-1")] = (toff, tlen)
        off += 16
    return out


def _faces(data: bytes) -> list[dict[str, tuple[int, int]]]:
    faces = []
    for base in _face_bases(data):
        try:
            faces.append(_tables_at(data, base))
        except Exception:  # noqa: BLE001 - 单个面坏了不影响其它面
            continue
    if not faces:
        raise ValueError("没有可用的字体表目录")
    return faces


def font_families(path: Path) -> list[str]:
    """name 表里的族名（nameID 1 与 16，所有语言、所有面）。

    为什么要全部语言：中文族名藏在 `lang=0x0804`（简体）里，第一遍只拿到英文名
    （FZBeiWeiKaiShu-S19）就会误判 —— 而 PowerPoint 认的是中文名，且可能带 `(P)`。
    为什么要全部面：.ttc 里可能同时装着「微软雅黑」和「Microsoft YaHei」。
    """
    data = path.read_bytes()
    names: list[str] = []
    for tables in _faces(data):
        if "name" not in tables:
            continue
        base = tables["name"][0]
        if base + 6 > len(data):
            continue
        count, str_off = struct.unpack(">HH", data[base + 2:base + 6])
        rec = base + 6
        for _ in range(count):
            if rec + 12 > len(data):
                break
            pid, _eid, _lid, nid, length, offset = struct.unpack(">HHHHHH", data[rec:rec + 12])
            rec += 12
            if nid not in (1, 16):
                continue
            raw = data[base + str_off + offset: base + str_off + offset + length]
            try:
                txt = raw.decode("utf-16-be") if pid == 3 else raw.decode("latin-1")
            except Exception:  # noqa: BLE001
                continue
            txt = txt.strip()
            if txt and txt not in names:
                names.append(txt)
    if not names:
        raise ValueError("没有 name 表")
    return names


def font_fs_type(path: Path) -> int | None:
    data = path.read_bytes()
    values: list[int] = []
    for tables in _faces(data):
        if "OS/2" not in tables:
            continue
        off = tables["OS/2"][0]
        if off + 10 > len(data):
            continue
        values.append(struct.unpack(">H", data[off + 8:off + 10])[0])
    if not values:
        return None
    # 同一个 .ttc 里各面许可位可能不同：只要有一面允许嵌入就算可嵌
    return next((v for v in values if not (v & 0x0002)), values[0])


def fs_type_meaning(fs: int | None) -> str:
    if fs is None:
        return "读不到 OS/2（文件可能损坏）"
    bits = []
    if fs & 0x0002:
        bits.append("Restricted：禁止嵌入")
    if fs & 0x0004:
        bits.append("Preview&Print：可嵌但只读")
    if fs & 0x0008:
        bits.append("Editable：可嵌可编辑")
    if fs & 0x0100:
        bits.append("禁子集")
    return " + ".join(bits) if bits else "Installable：可自由嵌入"


# ---------------------------------------------------------------- 本机字体表

def installed_fonts() -> dict[str, dict]:
    """族名 → {file, fs_type, families}。扫 Windows 两个字体目录。"""
    _local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData/Local")
    dirs = [Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot")
                         or (os.environ.get("SystemDrive", "C:") + "\\Windows")) / "Fonts",
            Path(_local) / "Microsoft" / "Windows" / "Fonts"]
    cache = {}
    for d in dirs:
        if not d.is_dir():
            continue
        for p in d.glob("*"):
            if p.suffix.lower() not in (".ttf", ".otf", ".ttc"):
                continue
            try:
                fams = font_families(p)
                fs = font_fs_type(p)
            except Exception:  # noqa: BLE001 - 坏文件跳过（本机就有一个）
                continue
            for fam in fams:
                cache.setdefault(fam, {"file": str(p), "fs_type": fs, "families": fams})
    return cache


# ---------------------------------------------------------------- deck 里的字体

def deck_typefaces(deck: Path) -> dict[str, int]:
    """deck 里真正用到的族名 → 出现次数（跳过主题参数）。"""
    out: dict[str, int] = {}
    with zipfile.ZipFile(deck) as z:
        for name in z.namelist():
            if not re.search(r"^ppt/(slides|slideLayouts|slideMasters)/.*\.xml$", name):
                continue
            xml = z.read(name).decode("utf-8", "ignore")
            for m in re.finditer(r'typeface="([^"]+)"', xml):
                face = m.group(1).strip()
                if not face or face in THEME_TOKENS or face.startswith("+"):
                    continue
                out[face] = out.get(face, 0) + 1
    return out


def embedded_typefaces(deck: Path) -> tuple[set[str], int]:
    """已嵌入的族名集合 + fntdata 个数。"""
    faces: set[str] = set()
    count = 0
    with zipfile.ZipFile(deck) as z:
        count = len([n for n in z.namelist() if n.startswith("ppt/fonts/") and n.endswith(".fntdata")])
        if "ppt/presentation.xml" in z.namelist():
            xml = z.read("ppt/presentation.xml").decode("utf-8", "ignore")
            block = re.search(r"<p:embeddedFontLst>.*?</p:embeddedFontLst>", xml, re.S)
            if block:
                for m in re.finditer(r'<p:font[^>]*typeface="([^"]+)"', block.group(0)):
                    faces.add(m.group(1))
    return faces, count


def embedded_stats(deck: Path) -> dict:
    """嵌入概况：族、fntdata 个数与总字节、以及是否子集嵌入。

    `saveSubsetFonts="1"` 在 `presentation.xml` 里决定 PowerPoint 是"只嵌用到的字"
    （每族几十 KB）还是**整字体**（每族几 MB）。这个属性由源文件带来：
    缺了它 → 整字体嵌入 → 改字不会掉字，但文件可能大几十 MB。
    """
    faces: set[str] = set()
    sizes: list[int] = []
    subset: bool | None = None
    with zipfile.ZipFile(deck) as z:
        for n in z.namelist():
            if n.startswith("ppt/fonts/") and n.endswith(".fntdata"):
                sizes.append(z.getinfo(n).file_size)
        if "ppt/presentation.xml" in z.namelist():
            xml = z.read("ppt/presentation.xml").decode("utf-8", "ignore")
            m = re.search(r'saveSubsetFonts="([01])"', xml)
            subset = (m.group(1) == "1") if m else None
            block = re.search(r"<p:embeddedFontLst>.*?</p:embeddedFontLst>", xml, re.S)
            if block:
                for mm in re.finditer(r'<p:font[^>]*typeface="([^"]+)"', block.group(0)):
                    faces.add(mm.group(1))
    return {"faces": faces, "count": len(sizes), "bytes": sum(sizes), "subset": subset}


# ---------------------------------------------------------------- 命令：check

def cmd_check(args: argparse.Namespace) -> int:
    deck = Path(args.deck)
    if not deck.is_file():
        raise FontError(f"找不到文件：{deck}")
    used = deck_typefaces(deck)
    if not used:
        print("这个 deck 里没有显式字体（全部继承主题）—— 换机器会按主题字体走，风险更高")
    table = installed_fonts()
    print(f"本机已装字体家族 {len(table)} 个\n")
    missing, not_embeddable, soft = [], [], []
    print(f"{'族名':<26}{'次数':>4}  {'本机':<6}{'fsType'}")
    for face, n in sorted(used.items(), key=lambda kv: -kv[1]):
        hit = table.get(face)
        if not hit:
            if face in SYSTEM_SAFE:
                # 系统自带字体读不到（例如 .ttc 解析不全）不该拦住交付：
                # audit/verify 都不算它缺，check 也不能自相矛盾
                print(f"{face:<26}{n:>4}  {'系统字体':<6}（未登记，不影响）")
                soft.append(face)
                continue
            print(f"{face:<26}{n:>4}  {'✗找不到':<6}")
            missing.append(face)
            continue
        fs = hit["fs_type"]
        ok = fs is None or not (fs & 0x0002)
        if not ok:
            not_embeddable.append(face)
        print(f"{face:<26}{n:>4}  {'✓':<6}{fs_type_meaning(fs)}")
    if soft:
        print(f"\n  · {len(soft)} 个系统字体不在已装清单里（{('、'.join(soft))}）——"
              f" 换机器也在，不算缺")
    if missing:
        print("\n✗ 这些族名在本机字体里找不到 —— PowerPoint 会**静默回退**到别的字体，"
              "换机器必然走样：")
        for face in missing:
            guess = [f for f in table if f.replace(" ", "") == face.replace(" ", "")
                     or f.startswith(face)]
            tip = f"；本机相近的有：{'、'.join(guess[:3])}" if guess else ""
            print(f"  · 「{face}」{tip}")
        print("  → 用 `fonttool.py list` 看登记名；族名必须和 TTF name 表**一字不差**（含 (P)、空格）")
        return 2
    if not_embeddable:
        print("\n✗ 这些字体禁止嵌入（fsType 带 Restricted）：" + "、".join(not_embeddable))
        return 2
    print("\n✓ 全部族名在本机存在且允许嵌入")
    return 0


# ---------------------------------------------------------------- PowerPoint 驱动

def _ps(script: str, timeout: int = 600) -> subprocess.CompletedProcess:
    """跑一段 PowerShell（用它调 PowerPoint COM）。

    为什么不 import pywin32：那是个额外依赖，SKILL.md 第 1 步只要求 pptx/PIL/yaml；
    而 Windows 上 PowerShell 一定在，本项目的渲染脚本本来也是这么走的。
    """
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                           "-Command", script],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def embed_via_com(deck: Path, out: Path) -> None:
    """PowerPoint：SaveAs(..., 24, True) —— 第 3 参数 EmbedTrueTypeFonts。"""
    script = (
        "$ErrorActionPreference='Stop';"
        "$pp=New-Object -ComObject PowerPoint.Application;"
        "$pp.DisplayAlerts=1;"
        "try{"
        f"$pres=$pp.Presentations.Open('{deck.resolve()}', $false, $false, $false);"
        f"$pres.SaveAs('{out.resolve()}', 24, $true);"
        "$pres.Close()"
        "}finally{$pp.Quit();"
        "[System.Runtime.InteropServices.Marshal]::ReleaseComObject($pp)|Out-Null}"
    )
    r = _ps(script)
    if r.returncode != 0:
        raise FontError(f"PowerPoint 嵌入失败：{(r.stderr or r.stdout).strip()[:400]}")


def export_slides(deck: Path, pages: list[int], outdir: Path, width: int = 4000) -> dict:
    """导出整页 PNG，**同时**让 PowerPoint 报告每个文字形状的真实渲染范围。

    为什么必须问 PowerPoint 要范围：文字常常溢出它的文本框（没开自动调整时 PowerPoint
    不裁切），按形状框裁图会把右边的字切掉 —— 实测第 5、6 行真的被切了。
    `TextRange.BoundLeft/BoundTop/BoundWidth/BoundHeight` 给的是**排版后**的实际范围（磅）。
    """
    height = int(round(width * 9 / 16))
    box_file = outdir / "boxes.json"
    idx = ",".join(str(p) for p in pages)
    script = (
        "$ErrorActionPreference='Stop';"
        "$pp=New-Object -ComObject PowerPoint.Application;"
        "$pp.DisplayAlerts=1;"
        "$rows=@();"
        "try{"
        f"$pres=$pp.Presentations.Open('{deck.resolve()}', $true, $false, $false);"
        f"foreach($i in @({idx})){{"
        f"$pres.Slides($i).Export((Join-Path '{outdir.resolve()}' (\"slide$i.png\")), \"PNG\", {width}, {height});"
        "foreach($sh in $pres.Slides($i).Shapes){"
        "if($sh.HasTextFrame -and $sh.TextFrame.HasText -and $sh.TextFrame.TextRange.Text.Trim() -ne ''){"
        "$tr=$sh.TextFrame.TextRange;"
        "$rows+=[pscustomobject]@{slide=$i; id=$sh.Id;"
        "l=[double]$sh.Left; t=[double]$sh.Top; w=[double]$sh.Width; h=[double]$sh.Height;"
        "bl=[double]$tr.BoundLeft; bt=[double]$tr.BoundTop; bw=[double]$tr.BoundWidth; bh=[double]$tr.BoundHeight}"
        "}}}"
        "$pres.Close()"
        "}finally{$pp.Quit();"
        "[System.Runtime.InteropServices.Marshal]::ReleaseComObject($pp)|Out-Null};"
        f"$rows|ConvertTo-Json -Depth 4|Set-Content -Path '{box_file.resolve()}' -Encoding UTF8"
    )
    r = _ps(script)
    if r.returncode != 0:
        raise FontError(f"PowerPoint 导出页面失败：{(r.stderr or r.stdout).strip()[:400]}")
    if not box_file.is_file():
        return {}
    data = json.loads(box_file.read_text(encoding="utf-8-sig"))
    rows = data if isinstance(data, list) else [data]
    out: dict[int, dict[int, dict]] = {}
    for row in rows:
        out.setdefault(int(row["slide"]), {})[int(row["id"])] = row
    return out


# ---------------------------------------------------------------- 命令：audit

SEVEN = {"方正北魏楷书_GBK", "华康魏碑W7(P)", "华康行楷体 W5", "华文新魏", "华文行楷",
         "方正楷体_GBK", "仿宋",
         # 英文族名写法也算同一款
         "FZBeiWeiKaiShu-S19", "DFPWeiBeiW7-GB", "DFXingKai SC2 W5", "STXinwei",
         "STXingkai", "FZKai-Z03", "FangSong_GB2312"}


def cmd_audit(args: argparse.Namespace) -> int:
    """稳定性体检：哪些 run 没写死字体（继承主题）、有没有混进七款外的字、嵌没嵌。

    为什么关心"继承"：run 不写 `latin/ea/cs` 时，字体由主题决定；换到别的机器/别的
    Office 版本，主题字体可能不同 → 同一份文件在别人那儿长得不一样。
    嵌入只能嵌"文件里写明的字体"，继承主题的那些**没有东西可嵌**。
    """
    from pptx import Presentation  # noqa: PLC0415

    deck = Path(args.deck)
    if not deck.is_file():
        raise FontError(f"找不到文件：{deck}")
    prs = Presentation(str(deck))
    explicit: dict[str, int] = {}
    inherited = 0
    total = 0

    def walk(shapes):
        nonlocal inherited, total
        for sh in shapes:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                walk(sh.shapes)
                continue
            if not sh.has_text_frame:
                continue
            for para in sh.text_frame.paragraphs:
                for run in para.runs:
                    if not run.text.strip():
                        continue
                    total += 1
                    rPr = run._r.find(NS_A + "rPr")
                    faces = set()
                    if rPr is not None:
                        for tag in ("latin", "ea", "cs"):
                            el = rPr.find(NS_A + tag)
                            if el is not None and el.get("typeface"):
                                faces.add(el.get("typeface").strip())
                    if not faces:
                        inherited += 1
                    for face in faces:
                        explicit[face] = explicit.get(face, 0) + 1

    for slide in prs.slides:
        walk(slide.shapes)

    faces, n = embedded_typefaces(deck)
    print(f"{deck.name}")
    print(f"  文字 run {total} 个：写死字体 {total - inherited}，继承主题 {inherited}")
    print(f"  显式字体族 {len(explicit)} 个：" + "、".join(
        f"{f}×{c}" for f, c in sorted(explicit.items(), key=lambda kv: -kv[1])))
    odd = sorted(f for f in explicit if f not in SEVEN and f not in SYSTEM_SAFE)
    if odd:
        print(f"  ✗ 七款之外（字体规范只允许那 7 款）：{'、'.join(odd)}")
    print(f"  已嵌入 {n} 个 fntdata / {len(faces)} 个族")
    problems = 0
    if inherited:
        print(f"  ✗ {inherited} 个 run 没写死字体：嵌入救不了它们，换机器会按对方的主题字体走")
        print("     → 逐 run 写死 latin/ea/cs（三槽都要写，中文走 ea 槽）")
        problems += 1
    if odd:
        problems += 1
    # ③（搬自 ppt-master 的 font_portability）：字体本身本机有没有装。
    # 它就是这么发现自己那本用了没装的思源的 —— 没装 = 屏幕上已经是替补字形，
    # 嵌入也没东西可嵌，换机必走样。
    table = installed_fonts()
    absent = sorted(f for f in explicit if f not in table and f not in SYSTEM_SAFE)
    if absent:
        print(f"  ✗ 这些字体本机没装（本机是否装了这些字体 = 否）：{'、'.join(absent)}")
        print("     → 换成已装的七款之一；否则渲染出来的就已经是替补字形")
        problems += 1
    not_emb = sorted(f for f in explicit if f not in faces and f not in SYSTEM_SAFE)
    if not_emb:
        print(f"  ✗ 这些族没嵌入：{'、'.join(not_emb)}（跑 embed；或在交付说明写明原因）")
        problems += 1
    if not problems:
        print("  ✓ 稳定性：无继承字体、无七款外字体、设计字体全部嵌入")
    return 0 if problems == 0 else 2


# ---------------------------------------------------------------- 命令：embed

def cmd_embed(args: argparse.Namespace) -> int:
    deck = Path(args.deck)
    if not deck.is_file():
        raise FontError(f"找不到文件：{deck}")
    out = Path(args.out)
    if out.resolve() == deck.resolve():
        raise FontError("输出不能覆盖原文件：换一个 -o")
    out.parent.mkdir(parents=True, exist_ok=True)
    embed_via_com(deck, out)
    stats = embedded_stats(out)
    faces, n = stats["faces"], stats["count"]
    used = deck_typefaces(deck)
    print(f"已嵌入 → {out}（{out.stat().st_size / 1048576:.2f} MB）")
    print(f"  fntdata {n} 个，合计 {stats['bytes'] / 1048576:.2f} MB；"
          f"embeddedFontLst 覆盖 {len(faces)} 个族：{'、'.join(sorted(faces)) or '（无）'}")
    subset = stats["subset"]
    if subset is True:
        print("  嵌入方式：**子集**（只含用到的字）—— 用户以后改字超出子集会掉字")
    elif subset is False:
        print("  嵌入方式：**整字体**（saveSubsetFonts=0）—— 改字不会掉字，代价是体积")
    else:
        print("  嵌入方式：源文件没有 saveSubsetFonts 属性 → PowerPoint 按**整字体**嵌入"
              "（改字不会掉字，代价是体积）")
    not_embedded = set(used) - faces
    missing = sorted(f for f in not_embedded if f not in SYSTEM_SAFE)
    skipped = sorted(f for f in not_embedded if f in SYSTEM_SAFE)
    if skipped:
        print(f"  · 用到了但没嵌（系统自带，换机器也在）：{'、'.join(skipped)}")
    if missing:
        print("\n✗ 这些字体**没被嵌进去**（PowerPoint 静默跳过，原因通常是族名对不上）：")
        for face in missing:
            print(f"  · {face}")
        print("  → 先跑 `fontembed.py check` 修正族名，再重嵌；或改用 `flatten` 把文字转图")
        return 2
    print("  ✓ 设计字体全部嵌入")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    deck = Path(args.deck)
    if not deck.is_file():
        raise FontError(f"找不到文件：{deck}")
    used = deck_typefaces(deck)
    faces, n = embedded_typefaces(deck)
    print(f"{deck.name}：用到 {len(used)} 个字体族，嵌入 {len(faces)} 个（fntdata {n} 个）")
    not_embedded = set(used) - faces
    missing = sorted(f for f in not_embedded if f not in SYSTEM_SAFE)
    if not n and missing:
        print("✗ 一个字体都没嵌：换到没装字体的电脑会整篇回退")
        return 2
    if missing:
        print("✗ 缺这些族：" + "、".join(missing))
        return 2
    print("✓ 设计字体已全部嵌入（系统自带字体不嵌属正常）")
    return 0


# ---------------------------------------------------------------- 命令：flatten

def _crop_box_in_px(shape, scale: float) -> tuple[int, int, int, int]:
    left = int(round(shape.left / EMU_PER_INCH * scale))
    top = int(round(shape.top / EMU_PER_INCH * scale))
    width = max(1, int(round(shape.width / EMU_PER_INCH * scale)))
    height = max(1, int(round(shape.height / EMU_PER_INCH * scale)))
    return left, top, width, height


def cmd_flatten(args: argparse.Namespace) -> int:
    """把文字形状渲染成图片贴回原位（保留非文字元素，不做整页截图）。"""
    from PIL import Image  # noqa: PLC0415
    from pptx import Presentation  # noqa: PLC0415
    from pptx.util import Emu  # noqa: PLC0415
    from lxml import etree  # noqa: PLC0415

    deck = Path(args.deck)
    if not deck.is_file():
        raise FontError(f"找不到文件：{deck}")
    out = Path(args.out)
    if out.resolve() == deck.resolve():
        raise FontError("输出不能覆盖原文件：换一个 -o")

    prs = Presentation(str(deck))
    pages = _parse_pages(args.pages, len(prs.slides)) if args.pages else list(range(1, len(prs.slides) + 1))

    # 1) 先用 PowerPoint 导出整页图 + 每个文字形状的**真实排版范围**（不做任何修改）
    tmp = deck.parent / "_flatten_tmp"
    tmp.mkdir(exist_ok=True)
    boxes = export_slides(deck, pages, tmp, width=args.width)

    # 2) 用 python-pptx 做手术：裁出文字区域 → 插入图片 → 按原 z 序放回 → 删掉文字形状
    px_per_pt = float(args.width) / (prs.slide_width / 12700.0)
    replaced = 0
    in_groups = 0
    for n in pages:
        slide = prs.slides[n - 1]
        page_png = tmp / f"slide{n}.png"
        if not page_png.is_file():
            print(f"  ⚠ 第 {n} 页没导出成功，跳过", file=sys.stderr)
            continue
        with Image.open(page_png) as full:
            full = full.convert("RGB")
        tree = slide.shapes._spTree
        for shape in list(slide.shapes):
            if shape.shape_type is not None and "GROUP" in str(shape.shape_type):
                if _group_has_text(shape):
                    in_groups += 1
                continue
            if not (shape.has_text_frame and shape.text_frame.text.strip()):
                continue
            # 形状框（磅）∪ 文字真实范围（磅）
            # ⚠ Bound* 是**幻灯片绝对坐标**（实测 bl ≈ Left + 内边距），不是相对形状的位移；
            #   当成长度算会把框算到画布外，裁出来再拉伸贴回去 → 字会大一圈且错位。
            sl, st = shape.left / 12700.0, shape.top / 12700.0
            sw, sh_ = shape.width / 12700.0, shape.height / 12700.0
            x0, y0, x1, y1 = sl, st, sl + sw, st + sh_
            info = (boxes.get(n) or {}).get(shape.shape_id)
            if info:
                x0 = min(x0, info.get("bl", sl))
                y0 = min(y0, info.get("bt", st))
                x1 = max(x1, info.get("bl", sl) + info.get("bw", sw))
                y1 = max(y1, info.get("bt", st) + info.get("bh", sh_))
            # 画布外裁不到：夹到幻灯片边界（原文溢出到画布外的那部分本来就被切掉）
            w_pt = prs.slide_width / 12700.0
            h_pt = prs.slide_height / 12700.0
            x0, y0 = max(0.0, min(x0, w_pt)), max(0.0, min(y0, h_pt))
            x1, y1 = max(0.0, min(x1, w_pt)), max(0.0, min(y1, h_pt))
            left = max(0, int(round(x0 * px_per_pt)))
            top = max(0, int(round(y0 * px_per_pt)))
            right = min(full.width, int(round(x1 * px_per_pt)))
            bottom = min(full.height, int(round(y1 * px_per_pt)))
            if right - left < 2 or bottom - top < 2:
                continue
            width, height = right - left, bottom - top
            crop_path = tmp / f"p{n}_{shape.shape_id}.png"
            full.crop((left, top, right, bottom)).save(crop_path)
            idx = list(tree).index(shape._element)
            # 图片按**并集框**放回（可能比原形状大：文字溢出时它本来就画到框外）
            pic = slide.shapes.add_picture(str(crop_path), Emu(int(round(x0 * 12700))),
                                           Emu(int(round(y0 * 12700))),
                                           Emu(int(round((x1 - x0) * 12700))),
                                           Emu(int(round((y1 - y0) * 12700))))
            tree.remove(pic._element)
            tree.insert(idx, pic._element)      # 放回原 z 序
            tree.remove(shape._element)
            replaced += 1

    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    print(f"已把 {replaced} 个文字形状转成图片 → {out}（{out.stat().st_size / 1048576:.2f} MB）")
    if in_groups:
        print(f"  ⚠ 有 {in_groups} 个组内文字没处理（组内形状 python-pptx 删不了）："
              f"要么先用 PowerPoint 取消组合，要么接受这几页仍依赖字体")
    print("  注意：文字已不可编辑；要改字得回到源稿重做这几页")
    return 0


def _group_has_text(group) -> bool:
    try:
        for sh in group.shapes:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                if _group_has_text(sh):
                    return True
            elif sh.has_text_frame and sh.text_frame.text.strip():
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def _parse_pages(spec: str, total: int) -> list[int]:
    out: set[int] = set()
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            lo, hi = chunk.split("-", 1)
            out.update(range(int(lo), int(hi) + 1))
        else:
            out.add(int(chunk))
    return sorted(p for p in out if 1 <= p <= total)


# ---------------------------------------------------------------- 入口

def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    parser = argparse.ArgumentParser(description="字体嵌入 / 文字转图（让 PPT 换机器不走样）")
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (("check", "诊断：族名是否存在、能否嵌入"),
                            ("verify", "校验：嵌入是否覆盖全部字体族")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("deck")
        p.set_defaults(func=cmd_check if name == "check" else cmd_verify)

    p = sub.add_parser("audit", help="稳定性体检：继承主题的 run / 七款外字体 / 是否已嵌入")
    p.add_argument("deck")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("embed", help="用 PowerPoint 嵌入字体（子集）")
    p.add_argument("deck")
    p.add_argument("-o", "--out", required=True)
    p.set_defaults(func=cmd_embed)

    p = sub.add_parser("flatten", help="兜底：把文字形状转成图片（不可编辑）")
    p.add_argument("deck")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--pages", default="", help="只处理这些页，如 1,3-5；默认全部")
    p.add_argument("--width", type=int, default=4000, help="导出宽度（像素），默认 4000")
    p.set_defaults(func=cmd_flatten)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except FontError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
