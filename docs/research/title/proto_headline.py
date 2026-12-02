#!/usr/bin/env python3
"""新版标题判据原型：先在三份人类稿上跑到零误报，再谈能抓多少。

设计（v1 草案）：
  认对象（三档回退，字号读不到不放弃）
    1. 占位符角色 TITLE / CENTER_TITLE
    2. 形状名含「标题 / title」
    3. 该页最大字号 + 位于页面上部 45%
  判据
    DC-17 标题过长：净长 > 25 error（人类 max=25）；> 18 warn（人类 6.8%）
    DC-18 标题写成整句：以 。！ 结尾（？是提问式，豁免）
    DC-19 标题放叙述句：含口语推进连接（也随之/于是/就得/也就/反而）
  豁免
    提问式；含冒号/竖线/间隔号的结构标签不改判长度以外的项
"""
from __future__ import annotations

import statistics
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER

DECKS = [
    (r"C:\Users\Administrator\Desktop\cache\明天汇报PPT.pptx", "明天汇报", "human"),
    (r"C:\0.PPT标杆库\副本理论现实知行(1).pptx", "标杆A", "human"),
    (r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx", "标杆B", "human"),
    (r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx", "AI-work41", "ai"),
    (r"C:\0.Computer\ppt-helper\work37_图片流程测试\out\测试-白衣秉丹心.pptx", "AI-work37", "ai"),
    (r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx", "AI-work38", "ai"),
    (r"C:\0.Computer\ppt-helper\work40_3.7纯净验证\out\deck.pptx", "AI-work40", "ai"),
]

RESIDUE = ("单机添加", "标题文本内容", "单击此处", "点击此处", "在此输入", "Lorem")
TITLE_PH = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE}
NAME_HINT = ("标题", "title")
CONNECT = ("也随之", "于是", "就得", "也就", "反而", "才行", "才好")

LEN_ERROR = 25      # 人类 73 条标题净长 max=25，故 >25 判错
LEN_WARN = 18       # 人类 6.8% 超此线，只提示


def walk(shapes):
    for s in shapes:
        try:
            if s.shape_type == 6:
                yield from walk(s.shapes)
                continue
        except Exception:
            pass
        yield s


def para_text(sh):
    return "\n".join("".join(r.text for r in p.runs).strip()
                     for p in sh.text_frame.paragraphs).strip()


def norm(s):
    return "".join(ch for ch in s if ch.strip())


def max_size(sh):
    size = 0.0
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size:
                size = max(size, r.font.size.pt)
    return size


def title_of(slide, slide_h):
    shapes = [s for s in walk(slide.shapes) if getattr(s, "has_text_frame", False)]
    shapes = [s for s in shapes if para_text(s)]
    for sh in shapes:
        try:
            if sh.is_placeholder and sh.placeholder_format.type in TITLE_PH:
                t = para_text(sh)
                if t and not any(r in t for r in RESIDUE):
                    return t, "placeholder"
        except Exception:
            pass
    for sh in shapes:
        if any(h.lower() in str(sh.name or "").lower() for h in NAME_HINT):
            t = para_text(sh)
            if t and not any(r in t for r in RESIDUE):
                return t, "shape-name"
    if not shapes:
        return None
    cand = [(max_size(sh), sh.top or 0, para_text(sh)) for sh in shapes
            if para_text(sh) and not any(r in para_text(sh) for r in RESIDUE)]
    if not cand:
        return None
    top = max(c[0] for c in cand)
    if top < 16:
        return None
    upper = [c for c in cand if c[0] >= top - 2 and c[1] <= slide_h * 0.45]
    if not upper:
        return None
    upper.sort(key=lambda c: -c[0])
    return upper[0][2], "size+position"


def judge(text: str) -> list[tuple[str, str, str]]:
    """返回 [(code, level, message)]。"""
    t = norm(text)
    out = []
    is_question = t.endswith(("？", "?")) or "？" in t
    if len(t) > LEN_ERROR:
        if not is_question:
            out.append(("DC-17", "error", f"标题过长（{len(t)} 字）：「{t[:24]}」"))
    elif len(t) > LEN_WARN:
        out.append(("DC-17", "warn", f"标题偏长（{len(t)} 字）：「{t[:24]}」"))
    if t.endswith(("。", "！")) and not is_question:
        out.append(("DC-18", "error", f"标题写成整句：「{t[:24]}」"))
    hits = [c for c in CONNECT if c in t]
    if hits:
        out.append(("DC-19", "error", f"标题放叙述句（含「{hits[0]}」）：「{t[:24]}」"))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    totals = {"human": {"error": 0, "warn": 0}, "ai": {"error": 0, "warn": 0}}
    for p, label, kind in DECKS:
        path = Path(p)
        if not path.is_file():
            print(f"!! 缺 {path}")
            continue
        prs = Presentation(str(path))
        slide_h = prs.slide_height or 1
        found = []
        lens = []
        for i, slide in enumerate(prs.slides, 1):
            got = title_of(slide, slide_h)
            if not got:
                continue
            text, method = got
            lens.append(len(norm(text)))
            for code, level, msg in judge(text):
                found.append((i, code, level, msg))
                totals[kind][level] += 1
        print("=" * 84)
        print(f"{label}（{kind}，{len(prs.slides)} 页，认到 {len(lens)} 条标题"
              f"，净长中位 {statistics.median(lens) if lens else 0:.0f} max {max(lens) if lens else 0}）")
        if not found:
            print("  命中：无")
        for i, code, level, msg in found:
            print(f"  P{i:02d} [{level}] {code}: {msg}")

    print("\n" + "=" * 84)
    for k in ("human", "ai"):
        t = totals[k]
        print(f"{k:<6} error={t['error']:<3} warn={t['warn']}")
    print("\n验收：human error 必须 0；human warn 越少越好")
    return 0 if totals["human"]["error"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())