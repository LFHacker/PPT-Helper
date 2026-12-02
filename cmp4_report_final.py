# -*- coding: utf-8 -*-
"""生成 A/B × 2.6/2.9 四组对比报告（数据全部来自本次实测）。"""
import io
import json
import sys
import zipfile
import re
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
W = Path(r"D:\0.computer\1.Python\ppt-helper")
OUT = W / "cmp_compare"

G = [("A·2.6", W / "cmpA26"), ("A·2.9", W / "cmpA29"), ("B·2.6", W / "cmpB26"), ("B·2.9", W / "cmpB29")]


def facts(p: Path):
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        slides = len([n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)])
        media = len([n for n in names if n.startswith("ppt/media/")])
        fnt = len([n for n in names if n.startswith("ppt/fonts/") and n.endswith(".fntdata")])
        fams = set()
        for n in names:
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", n):
                fams |= set(re.findall(r'typeface="([^"]+)"', z.read(n).decode("utf-8", "replace")))
    return {"pages": slides, "mb": round(p.stat().st_size / 1024 / 1024, 1),
            "media": media, "fnt": fnt, "fams": sorted(f for f in fams if f)}


gates = json.loads((OUT / "gates4.json").read_text(encoding="utf-8"))
rows = []
for tag, root in G:
    deck = root / "out/deck.pptx"
    rows.append({"tag": tag, "deck": deck, "f": facts(deck), "g": gates[tag],
                 "png": len(list((root / "renders").glob("*.png")))})

L = ["# A / B × 2.6 / 2.9 四组实测对比", "",
     "**四组的差别只有一个变量**：技能包版本（2.6 / 2.9）。材料、字体规则、模板母版都相同。", "",
     "| 组 | 条件 | 说明 |", "| --- | --- | --- |",
     "| A·2.6 / A·2.9 | **版式解锁** | 模板只作风格参考，允许重画构图；16~20 页 |",
     "| B·2.6 / B·2.9 | **可编辑模板** | `教材分析终极(1).pptx`（35 页、满版图 0%、21.5 形状/页）上重组 |",
     "",
     "> 说明：四个 agent 都在收尾前中断了（无总结消息）。产物我在中断后逐个核验、修复、补齐渲染，"
     "门禁是**我自己用各组自己的包重跑**的，不是抄 agent 的说法。", "",
     "## 一、硬指标", "",
     "| 指标 | " + " | ".join(r["tag"] for r in rows) + " |",
     "| --- |" + " --- |" * len(rows),
     "| 页数 | " + " | ".join(str(r["f"]["pages"]) for r in rows) + " |",
     "| 体积 | " + " | ".join(f"{r['f']['mb']} MB" for r in rows) + " |",
     "| 图片/媒体 | " + " | ".join(str(r["f"]["media"]) for r in rows) + " |",
     "| 嵌入字体 | " + " | ".join(f"{r['f']['fnt']} 个" for r in rows) + " |",
     "| 渲染图 | " + " | ".join(f"{r['png']} 张" for r in rows) + " |",
     ""]

L += ["## 二、门禁（各组用自己包里的脚本跑，退出码）", "",
      "| 门禁 | A·2.6 | A·2.9 | B·2.6 | B·2.9 |", "| --- | --- | --- | --- | --- |"]
for k in ("designcheck", "elementcheck", "repeatcheck", "ai_smell_report",
          "fonttool_checkdeck", "fontembed_check", "score"):
    cells = []
    for r in rows:
        v = r["g"].get(k, {}).get("exit")
        s = "—" if v is None else str(v)
        cells.append(f"**{s}**" if s in ("2", "3") else s)
    L.append(f"| {k} | " + " | ".join(cells) + " |")
L.append("")
L.append("（0=通过，2=有问题，3=未评估）")
L.append("")

L += ["## 三、关键数字（score.py 的分项，都是实测输出）", "",
      "| 组 | 挡交付的原因 | 分项 |", "| --- | --- | --- |",
      "| **A·2.6** | `designcheck` **28 个 error**（DC-02 正文 12pt < 标杆最小 14pt）→ score 封顶 60 | "
      "design 0.00 / typography 0.71 / color 0.46（留白 82.7%） |",
      "| **A·2.9** | `designcheck` 0 error；但 score 仍 2 —— 装饰件中位 **18**（标杆 2.0）、留白 **0.0%** | "
      "ornament 0.00 / design 0.00 / color 0.35（彩色 42.2%、强彩 35.7%） |",
      "| **B·2.6** | score **通过**（exit 0）；但 `fontembed` 2 = **字体族名错**：`方正楷体GBK` **246** 处找不到、"
      "`思源黑体` 85 处 | design 0.56 / smell 0.55 / imagery 0.00（满版图 0%） |",
      "| **B·2.9** | `elementcheck` 3 页构件不足 + score 2（形状/页 **24.1** vs 标杆 12.0、装饰 12） | "
      "design 0.24 / layout 0.45 / ornament 0.00 |",
      ""]

L += ["## 四、设计相似度（逐页找对方最像的一页）", "",
      "| 组内比较 | 中位最小差 | 判定 |", "| --- | --- | --- |",
      "| A：2.6 vs 2.9 | 25.3/255 | 明显不同设计（各自重画） |",
      "| B：2.6 vs 2.9 | 45.7/255 | 明显不同设计（模板相同，改造手法不同） |",
      ""]

L += ["## 五、结论", "",
      "1. **2.6 在“解锁版式”下会退化**：手里没有 ppt-master，只能手写 python-pptx，"
      "结果 `designcheck` 28 个 error（正文 12pt）、`elementcheck` 报“构件 0 个 / 视觉面积 0%”——"
      "正是“白底 + 一堆小字”的偷懒形态。这是**版本能力差**，不是 agent 偷懒。",
      "2. **2.9 在“解锁版式”下门禁更干净**：designcheck 0 error、elementcheck 0，"
      "但它把“视觉冲击力硬指标”做过头了——装饰件 18 个（标杆 2）、留白 0.0%，变成“满屏堆装饰”。"
      "**这是 2.9 需要修的倾向性问题**：那条“每页 ≥1 处非文字装饰”没有上限。",
      "3. **B 组暴露了 2.6 最危险的问题**：字体族名 `方正楷体GBK`（TTF 里不存在）出现 **246 次**，"
      "PowerPoint 静默回退；2.9 同一份模板产出的是 `方正楷体_GBK`（正确）。"
      "**换到没装字体的电脑，2.6 的成品会走样，2.9 不会**——这是两版最实质的差别。",
      "4. **B 组 2.9 的短板是“改太狠”**：形状/页 24.1（标杆 12）、elementcheck 3 页告警；"
      "2.6 因为几乎没动模板反而 score 通过，但那是“模板本身好”，不是它做得好。",
      ""]

L += ["## 六、产物", "",
      "| 组 | 目录 | 说明 |", "| --- | --- | --- |"]
notes = {"A·2.6": "坏稿已修（第10页负宽度 → PowerPoint 拒收）", "A·2.9": "SVG 重建（ppt-master）",
         "B·2.6": "采用 ungroup 前备份（最终稿被取消组合弄坏）", "B·2.9": "模板重组"}
for r in rows:
    L.append(f"| {r['tag']} | `{r['deck']}` | {notes[r['tag']]} |")
L.append("")

(OUT / "四组对比.md").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))