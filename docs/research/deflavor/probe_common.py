#!/usr/bin/env python3
"""探针 4：通用层 AI 指纹在「标杆 / 人写 / AI 稿」三类语料上的区分度。

目的：教程 16 条治的是聊天口癖，PPT 上屏里几乎不出现（探针 1 已验证）。
那 PPT 上屏的 AI 味到底长什么样？这里量三类候选判据：
  ① 空转大词（赋能/助力/打造/闭环…）
  ② 套话开头结尾（随着…发展 / 总而言之 / 本质上）
  ③ 抽象名词化（…性 / …化 密度）
只有分得开（标杆与人写低、AI 稿高）的才配当判据。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from docx import Document
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

BIG_WORDS = ["赋能", "助力", "打造", "闭环", "抓手", "落地", "打通", "沉淀",
             "护城河", "顶层设计", "底层逻辑", "颗粒度", "组合拳", "方法论",
             "新质生产力", "深度融合", "全面赋能", "提质增效"]
OPENERS = ["随着", "在当今", "在这个", "不可否认", "值得一提的是", "众所周知", "不难发现"]
CLOSERS = ["总而言之", "总的来说", "综上所述", "归根结底", "归根到底", "本质上", "说到底", "一句话："]
# 抽象化后缀（只统计成词片段，不统计单个字）
ABSTRACT = ["性", "化", "度", "力"]


def deck_text(path: Path) -> tuple[str, int]:
    prs = Presentation(str(path))
    parts, n = [], 0
    for slide in prs.slides:
        n += 1
        def walk(shapes):
            for sh in shapes:
                if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
                    yield from walk(sh.shapes)
                else:
                    yield sh
        for sh in walk(slide.shapes):
            if sh.has_text_frame and sh.text_frame.text.strip():
                parts.append(sh.text_frame.text.strip())
        if slide.has_notes_slide:
            try:
                t = slide.notes_slide.notes_text_frame.text.strip()
                if t:
                    parts.append(t)
            except Exception:
                pass
    return "\n".join(parts), n


def docx_text(path: Path) -> str:
    d = Document(str(path))
    parts = [p.text.strip() for p in d.paragraphs if p.text.strip()]
    for tb in d.tables:
        for row in tb.rows:
            for c in row.cells:
                if c.text.strip():
                    parts.append(c.text.strip())
    return "\n".join(parts)


def measure(name: str, text: str, chars: int, pages: int) -> dict:
    per_k = 1000 / max(chars, 1)
    rec = {
        "name": name, "pages": pages, "chars": chars,
        "big_words": {w: text.count(w) for w in BIG_WORDS if text.count(w)},
        "openers": {w: text.count(w) for w in OPENERS if text.count(w)},
        "closers": {w: text.count(w) for w in CLOSERS if text.count(w)},
        "abstract_suffix": {s: len(re.findall(rf"[\u4e00-\u9fa5]?{s}", text)) for s in ABSTRACT},
    }
    n_big = sum(rec["big_words"].values())
    n_close = sum(rec["closers"].values())
    n_open = sum(rec["openers"].values())
    rec["density"] = {
        "空转大词/千字": round(n_big * per_k, 2),
        "套话收尾/千字": round(n_close * per_k, 2),
        "套话开头/千字": round(n_open * per_k, 2),
        "抽象后缀/千字": round(sum(rec["abstract_suffix"].values()) * per_k, 1),
    }
    return rec


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    corpora: list[tuple[str, str, Path]] = []

    for p, label in [(r"C:\0.PPT标杆库\副本理论现实知行(1).pptx", "标杆A"),
                     (r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx", "标杆B"),
                     (r"D:\0.computer\1.Python\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx", "AI稿-work41")]:
        path = Path(p)
        if path.is_file():
            text, pages = deck_text(path)
            corpora.append((label, text, pages))
        else:
            print(f"!! 缺 {path}")

    for p, label in [(r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——老楼加装电梯 (2).docx", "人写-教学设计1"),
                     (r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——让戈壁的风点亮东部的灯.docx", "人写-教学设计2"),
                     (r"D:\0.DSH系统工作区\4.系统工作区\刘飞202430501219疏导教育法.docx", "人写-疏导教育法")]:
        path = Path(p)
        if path.is_file():
            corpora.append((label, docx_text(path), 0))

    out = []
    print(f"{'语料':<16}{'页':>4}{'字数':>7}  空转大词/千字  套话收尾/千字  套话开头/千字")
    print("-" * 84)
    for label, text, pages in corpora:
        chars = len(re.sub(r"\s", "", text))
        rec = measure(label, text, chars, pages)
        out.append(rec)
        d = rec["density"]
        print(f"{label:<16}{pages:>4}{chars:>7}  "
              f"{d['空转大词/千字']:>10}  {d['套话收尾/千字']:>12}  {d['套话开头/千字']:>12}")

    print("\n明细（只列命中的）：")
    for rec in out:
        bits = []
        if rec["big_words"]:
            bits.append("大词=" + json.dumps(rec["big_words"], ensure_ascii=False))
        if rec["closers"]:
            bits.append("收尾=" + json.dumps(rec["closers"], ensure_ascii=False))
        if rec["openers"]:
            bits.append("开头=" + json.dumps(rec["openers"], ensure_ascii=False))
        print(f"  {rec['name']}: " + ("; ".join(bits) if bits else "无"))

    p = Path(__file__).with_name("probe_common_result.json")
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8-sig")
    print(f"\n结果已存 {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())