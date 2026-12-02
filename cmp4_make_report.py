# -*- coding: utf-8 -*-
"""A/B × 2.6/2.9 四组对比：硬指标 + 门禁退出码 + 跨组逐页配对（判断是否为同一设计）。"""
import io
import json
import re
import sys
import zipfile
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
W = Path(r"D:\0.computer\1.Python\ppt-helper")
OUT = W / "cmp_compare"
OUT.mkdir(exist_ok=True)

GROUPS = [
    ("A·2.6", W / "cmpA26"),
    ("A·2.9", W / "cmpA29"),
    ("B·2.6", W / "cmpB26"),
    ("B·2.9", W / "cmpB29"),
]
TOOLS = ("flowcheck", "contentgate", "logicgate", "imagefind", "template_build",
         "designcheck", "elementcheck", "repeatcheck", "ai_smell", "score",
         "judge", "fonttool", "fontembed", "gateway", "rework", "fidelity")


def facts(p: Path | None) -> dict:
    if not p or not p.is_file():
        return {}
    d = {"size_mb": round(p.stat().st_size / 1024 / 1024, 1)}
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        d["slides"] = len([n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)])
        d["fntdata"] = len([n for n in names if n.startswith("ppt/fonts/") and n.endswith(".fntdata")])
        d["media"] = len([n for n in names if n.startswith("ppt/media/")])
        fams = set()
        for n in names:
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", n):
                fams |= set(re.findall(r'typeface="([^"]+)"', z.read(n).decode("utf-8", "replace")))
        d["typefaces"] = sorted(f for f in fams if f)
    return d


def pick(root: Path):
    decks = [p for p in root.rglob("*.pptx") if "~$" not in p.name and not p.name.startswith("_")]
    if not decks:
        return None, None
    plain = next((p for p in decks if "已嵌入" not in p.name), None)
    emb = next((p for p in decks if "已嵌入" in p.name), None)
    return plain or decks[0], emb


def gates(root: Path) -> dict:
    out: dict[str, list[int]] = {}
    f = root / "gates-log.json"
    if f.is_file():
        for row in json.loads(f.read_text(encoding="utf-8-sig")):
            base = next((t for t in TOOLS if str(row.get("gate", "")).startswith(t)), None)
            if base and isinstance(row.get("exit"), int):
                out.setdefault(base, []).append(row["exit"])
    for rf in root.rglob("报告.md"):
        for line in rf.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.lstrip().startswith("|") or "python" not in line:
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 2:
                continue
            m = re.search(r"\*\*(\d)\*\*|^(\d)$", cells[1])
            tool = next((t for t in TOOLS if t in cells[0]), None)
            if m and tool:
                out.setdefault(tool, []).append(int(m.group(1) or m.group(2)))
    return out


def s(vals) -> str:
    if not vals:
        return "—"
    if all(v == 0 for v in vals):
        return "0" + (f"×{len(vals)}" if len(vals) > 1 else "")
    return " / ".join(str(v) for v in vals)


rows = []
for tag, root in GROUPS:
    plain, emb = pick(root)
    rows.append({"tag": tag, "root": root, "plain": plain, "emb": emb,
                 "f": facts(plain), "fe": facts(emb), "g": gates(root),
                 "png": len(list(root.rglob("*.png"))) if root.is_dir() else 0})

L = ["# A/B × 2.6/2.9 四组对比", "",
     "| 组 | 含义 |", "| --- | --- |",
     "| A·2.6 / A·2.9 | **版式解锁**：模板只作风格参考，页数 16~20，允许重排构图 |",
     "| B·2.6 / B·2.9 | **可编辑模板**：`教材分析终极(1).pptx`（35 页 · 满版图 0%），在模板版式上重组 |",
     "",
     "材料统一：`白衣秉丹心 祁连石榴红…docx`；字体统一：技能包七款；四组均需走门禁并留退出码。", "",
     "## 一、硬指标", "",
     "| 指标 | " + " | ".join(r["tag"] for r in rows) + " |",
     "| --- |" + " --- |" * len(rows)]
def col(k, unit="", src="f"):
    return " | ".join(str(r[src].get(k, "—")) + (unit if r[src].get(k) not in (None, "") else "")
                      for r in rows)
L.append("| 页数 | " + col("slides") + " |")
L.append("| 可编辑版体积 | " + col("size_mb", " MB") + " |")
L.append("| 嵌入版体积 | " + col("size_mb", " MB", "fe") + " |")
L.append("| 嵌入字体 fntdata | " + col("fntdata", " 个", "fe") + " |")
L.append("| 图片/媒体 | " + col("media") + " |")
L.append("| 渲染图 | " + " | ".join(f"{r['png']} 张" for r in rows) + " |")
L.append("")
L.append("**成品出现的字体族**")
L.append("")
L.append("| 组 | 字体族 |")
L.append("| --- | --- |")
for r in rows:
    L.append(f"| {r['tag']} | {', '.join(r['f'].get('typefaces', [])) or '—'} |")
L.append("")

L += ["## 二、门禁退出码（0=通过 2=有问题 3=未评估；—=未记录）", "",
      "| 门禁 | " + " | ".join(r["tag"] for r in rows) + " |",
      "| --- |" + " --- |" * len(rows)]
for t in TOOLS:
    cells = []
    for r in rows:
        v = s(r["g"].get(t))
        cells.append(f"**{v}**" if re.search(r"[23]", v) else v)
    L.append(f"| {t} | " + " | ".join(cells) + " |")
L.append("")

L += ["## 三、产物", ""]
for r in rows:
    L.append(f"**{r['tag']}** → `{r['root']}`")
    for p in sorted(r["root"].rglob("*.pptx")) if r["root"].is_dir() else []:
        if "~$" not in p.name:
            L.append(f"- `{p.relative_to(r['root']).as_posix()}`  {p.stat().st_size/1024/1024:.1f} MB")
    L.append("")

(OUT / "四组对比.md").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))
