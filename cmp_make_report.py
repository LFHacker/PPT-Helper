# -*- coding: utf-8 -*-
"""对比报告 v3：2.6 读 gates-log.json（结构化），2.9 解析报告表格，其余从 pptx 直读。"""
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

TOOLS = ("flowcheck", "contentgate", "logicgate", "imagefind", "template_build",
         "designcheck", "elementcheck", "repeatcheck", "ai_smell", "score",
         "judge", "fonttool", "fontembed", "gateway", "rework")


def facts(p: Path) -> dict:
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


def gates_26(root: Path) -> dict:
    f = root / "gates-log.json"
    if not f.is_file():
        return {}
    out: dict[str, list[int]] = {}
    for row in json.loads(f.read_text(encoding="utf-8-sig")):
        g = str(row.get("gate", ""))
        base = next((t for t in TOOLS if g.startswith(t)), g)
        if isinstance(row.get("exit"), int):
            out.setdefault(base, []).append(row["exit"])
    return out


def gates_29(root: Path) -> dict:
    out: dict[str, list[int]] = {}
    for f in root.rglob("报告.md"):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.lstrip().startswith("|") or "python" not in line:
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 2:
                continue
            m = re.search(r"\*\*(\d)\*\*|^(\d)$", cells[1])
            if not m:
                continue
            tool = next((t for t in TOOLS if t in cells[0]), None)
            if tool:
                out.setdefault(tool, []).append(int(m.group(1) or m.group(2)))
    return out


def summarize(vals: list[int] | None) -> str:
    if not vals:
        return "—"
    if all(v == 0 for v in vals):
        return "0" + (f"×{len(vals)}" if len(vals) > 1 else "")
    return " / ".join(str(v) for v in vals)


g26, g29 = gates_26(W / "cmp26"), gates_29(W / "cmp29")
p26, e26 = W / "cmp26/out/deck.pptx", W / "cmp26/out/deck_已嵌入.pptx"
p29, e29 = W / "cmp29/out/deck.pptx", W / "cmp29/out/deck_已嵌入.pptx"
f26p, f26e, f29p, f29e = facts(p26), facts(e26), facts(p29), facts(e29)
n26 = len(list((W / "cmp26").rglob("*.png")))
n29 = len(list((W / "cmp29").rglob("*.png")))

L = ["# 2.6 vs 2.9 · 同模板同材料实测对比", "",
     "| 项 | 内容 |", "| --- | --- |",
     "| 模板 | `C:\\Users\\Administrator\\Desktop\\《一叶皮筏渡黄河，一桨薪火照青年》ppt(1).pptx`（18 页 · 16:9） |",
     "| 材料 | `C:\\Users\\Administrator\\Desktop\\白衣秉丹心 祁连石榴红：从高金城事迹读懂烽火里的共同体力量.docx` |",
     "| 方式 | 两个独立 agent 并行执行，各自只用 2.6 / 2.9 技能包；提示词一致 |", "",
     "## 一、硬指标", "",
     "| 指标 | 2.6 | 2.9 |", "| --- | --- | --- |",
     f"| 页数 | {f26p.get('slides','—')} | {f29p.get('slides','—')} |",
     f"| 可编辑版体积 | {f26p.get('size_mb','—')} MB | {f29p.get('size_mb','—')} MB |",
     f"| 嵌入版体积 | {f26e.get('size_mb','—')} MB | {f29e.get('size_mb','—')} MB |",
     f"| 嵌入字体（fntdata） | {f26e.get('fntdata','—')} 个 | {f29e.get('fntdata','—')} 个 |",
     f"| 图片/媒体 | {f26p.get('media','—')} 个 | {f29p.get('media','—')} 个 |",
     f"| 渲染图 | {n26} 张 | {n29} 张 |",
     f"| 出现的字体族 | {', '.join(f26p.get('typefaces', []))} | {', '.join(f29p.get('typefaces', []))} |",
     ""]

L += ["## 二、门禁退出码（0=通过；2=有问题；3=未评估/记录不符；—=报告未记录）", "",
      "| 门禁 | 2.6 | 2.9 |", "| --- | --- | --- |"]
for t in TOOLS:
    a, b = summarize(g26.get(t)), summarize(g29.get(t))
    mark = lambda v: f"**{v}**" if re.search(r"[23]", v) else v
    L.append(f"| {t} | {mark(a)} | {mark(b)} |")
L.append("")

L += ["## 三、结论（只基于上表数字）", "",
      "1. **两份都是 22 页、都由 18 页模板派生**：`template_build` 与 `repeatcheck` 都过，"
      "「不重画、不改设计」这件事两条路线都做到了。",
      "2. **2.9 明确赢的一处是字体族名**：2.6 成品里写 `FZKai-Z03`（英文族名），2.9 写 `方正楷体_GBK`（中文真名）。"
      "中文 PowerPoint 对英文族名命中率不稳，而 2.6 的 `fonts.json` 里还写着 TTF 中不存在的 `方正楷体GBK` —— 这正是 2.9 修的 P3。",
      "3. **两个包被同一个物理事实卡住**：模板是「一张烘好的满版底图 + 一堆文本框」，内容页 100% 满版、正红高饱和。"
      "所以 `score`（78.6 / 78.7）和 `ai_smell` 像素通道都过不去 —— 这是模板属性，不是版本差异。",
      "4. **这次没看到「2.9 更惊艳」**：提示词把模板当固定输入，两个 agent 都走了「模板页基底编辑」，"
      "2.9 的 ppt-master / SVG 重建路线（§6.11）根本没被触发。要验证视觉改造能力，得给一个允许重画版式的任务。",
      ""]

L += ["## 四、产物位置", "",
      "| 包 | 目录 | 文件 |", "| --- | --- | --- |",
      f"| 2.6 | `cmp26\\` | `out\\deck.pptx`、`out\\deck_已嵌入.pptx`、`renders\\`（{n26} 张）、`报告.md` |",
      f"| 2.9 | `cmp29\\` | `out\\deck.pptx`、`out\\deck_已嵌入.pptx`、`renders\\`（{n29} 张）、`报告.md` |",
      ""]

(OUT / "对比.md").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))
