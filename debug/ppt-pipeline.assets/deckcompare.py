#!/usr/bin/env python3
"""deckcompare —— 两本稿子的参数/规则对比，回答"新规则有没有积极变化"。

只比**可量化**的东西，不比"感觉"：
  · 字数/页（均值、最大）
  · 字号分布：标题层(≥36) / 阅读层(22~28) / 空档(29~35) 的 run 数
  · 书法体：总 run 数、其中 <22pt 的数量（DC-14 口径）
  · 文字有彩色种类（DC-16 口径）
  · 图片：每页图片数、有图页数（可给模板时只算"新加的图"）
  · 门禁：designcheck 各代码计数、error/提示总数

用法：
    python deckcompare.py <新稿.pptx> <旧稿.pptx> [--template 模板.pptx]
退出码：0 已出对比（无论好坏）/ 3 缺文件
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import zipfile
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CALLIG = ("华文行楷", "华康行楷体 W5", "华康魏碑W7(P)", "华文新魏")


def stats(deck: Path, template: Path | None) -> dict:
    from pptx import Presentation
    from pptx.enum.dml import MSO_FILL
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    prs = Presentation(str(deck))
    W, H = prs.slide_width or 1, prs.slide_height or 1
    total = float(W * H)
    tpl_hashes = set()
    if template and template.is_file():
        with zipfile.ZipFile(template) as z:
            for n in z.namelist():
                if n.startswith("ppt/media/"):
                    tpl_hashes.add(hashlib.sha1(z.read(n)).hexdigest())

    pages = []
    title_runs = read_runs = gap_runs = calli_runs = calli_small = 0
    colors: dict[str, int] = {}
    for slide in prs.slides:
        chars = 0
        pics = new_pics = 0
        for sh in slide.shapes:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                continue
            try:
                is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE or (sh.width and sh.fill.type == MSO_FILL.PICTURE)
            except Exception:  # noqa: BLE001
                is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE
            if is_pic:
                pics += 1
                if tpl_hashes:
                    try:
                        h = hashlib.sha1(sh.image.blob).hexdigest()
                        if h not in tpl_hashes:
                            new_pics += 1
                    except Exception:  # noqa: BLE001
                        pass
            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            chars += len(re.sub(r"\s", "", sh.text_frame.text))
            for para in sh.text_frame.paragraphs:
                for r in para.runs:
                    size = r.font.size.pt if r.font.size else None
                    face = None
                    try:
                        face = r.font.name
                    except Exception:  # noqa: BLE001
                        face = None
                    if size:
                        if size >= 36:
                            title_runs += 1
                        elif 22 <= size <= 28:
                            read_runs += 1
                        elif 29 <= size <= 35:
                            gap_runs += 1
                    if face and any(c in face for c in CALLIG):
                        calli_runs += 1
                        if size and size < 22:
                            calli_small += 1
                    try:
                        key = str(r.font.color.rgb)
                        colors[key] = colors.get(key, 0) + 1
                    except Exception:  # noqa: BLE001
                        pass
        pages.append((chars, pics, new_pics))

    def is_neutral(k: str) -> bool:
        try:
            v = k.upper()
            r, g, b = int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
        except Exception:  # noqa: BLE001
            return True
        return max(r, g, b) - min(r, g, b) < 24 or max(r, g, b) > 235 or max(r, g, b) < 40

    chromatic = [k for k in colors if not is_neutral(k)]
    chars = [p[0] for p in pages]
    return {
        "pages": len(pages),
        "chars_mean": sum(chars) / len(chars) if chars else 0,
        "chars_max": max(chars) if chars else 0,
        "title_runs": title_runs,
        "read_runs": read_runs,
        "gap_runs": gap_runs,
        "calli_runs": calli_runs,
        "calli_small": calli_small,
        "chromatic": len(chromatic),
        "pic_pages": sum(1 for p in pages if p[2] > 0) if tpl_hashes else sum(1 for p in pages if p[1] > 0),
        "new_pics": sum(p[2] for p in pages) if tpl_hashes else sum(p[1] for p in pages),
    }


def gates(deck: Path) -> dict:
    dc = HERE / "designcheck.py"
    r = subprocess.run([sys.executable, str(dc), "check", str(deck)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    codes: dict[str, int] = {}
    for m in re.finditer(r"(DC-\d+[a-c]?)", out):
        codes[m.group(1)] = codes.get(m.group(1), 0) + 1
    errs = len(re.findall(r"✗", out))
    return {"codes": codes, "errors_marked": errs, "exit": r.returncode}


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="两本稿子的参数/规则对比")
    ap.add_argument("new")
    ap.add_argument("old")
    ap.add_argument("--template", default="")
    a = ap.parse_args(argv)
    new, old = Path(a.new), Path(a.old)
    if not new.is_file() or not old.is_file():
        print("缺文件", file=sys.stderr)
        return 3
    tpl = Path(a.template) if a.template else None
    sn, so = stats(new, tpl), stats(old, tpl)
    gn, go = gates(new), gates(old)

    rows = [
        ("页数", sn["pages"], so["pages"], False),
        ("字数/页（均）", f"{sn['chars_mean']:.0f}", f"{so['chars_mean']:.0f}", None),
        ("字数/页（最多）", sn["chars_max"], so["chars_max"], False),
        ("标题层 run（≥36pt）", sn["title_runs"], so["title_runs"], True),
        ("阅读层 run（22~28pt）", sn["read_runs"], so["read_runs"], True),
        ("空档 run（29~35pt）", sn["gap_runs"], so["gap_runs"], False),
        ("书法体 run 总数", sn["calli_runs"], so["calli_runs"], None),
        ("书法体 <22pt（DC-14）", sn["calli_small"], so["calli_small"], False),
        ("文字有彩色数", sn["chromatic"], so["chromatic"], False),
        ("有图页数", sn["pic_pages"], so["pic_pages"], True),
        ("图片总量", sn["new_pics"], so["new_pics"], True),
    ]
    print(f"新稿：{new.name}")
    print(f"旧稿：{old.name}")
    print("")
    print(f"{'指标':<24}{'新':>10}{'旧':>10}   判定")
    verdicts = []
    for label, v1, v2, better_high in rows:
        try:
            n1, n2 = float(str(v1)), float(str(v2))
        except ValueError:
            n1 = n2 = None
        mark = "—"
        if better_high is not None and n1 is not None and n2 is not None:
            if n1 == n2:
                mark = "持平"
            elif (n1 > n2) == better_high:
                mark = "↑ 改善"
                verdicts.append(label)
            else:
                mark = "↓ 退步"
        print(f"{label:<24}{str(v1):>10}{str(v2):>10}   {mark}")

    print("")
    print("门禁（新 / 旧）：")
    allc = sorted(set(gn["codes"]) | set(go["codes"]))
    for c in allc:
        print(f"  {c:<10} 新 {gn['codes'].get(c, 0):>3}   旧 {go['codes'].get(c, 0):>3}")
    print(f"  标记为 ✗ 的行：新 {gn['errors_marked']}   旧 {go['errors_marked']}")
    print("")
    if verdicts:
        print("结论：改善项 —— " + "、".join(verdicts))
    else:
        print("结论：没有指标呈改善（需要看具体门禁差异）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
