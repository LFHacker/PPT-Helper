#!/usr/bin/env python3
"""探针 v6：量「加粗短块」这一层，为 DC-17/19 定阈值。

已发现的规律（probe_bold 目视）：
  人类稿：粗体 = 标题层（短语）；正文条目不加粗
  AI 稿 ：粗体 = 标题层，但混进了叙述句（「队伍壮大了，问题也随之而来」20pt 粗）
  人类 4 条带「了」的短块全部不加粗；AI 那条是粗体

这里量三件事：
  A 加粗短块的净长分布（人类 vs AI）
  B 加粗短块里带完成体「了」的条数
  C 加粗短块里以句末标点结尾的条数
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
LE_INSIDE = ("为了", "除了", "了解", "了不起", "了结", "受不了", "罢了")
MAXLEN = 30


def walk(shapes):
    for s in shapes:
        try:
            if s.shape_type == 6:
                yield from walk(s.shapes)
                continue
        except Exception:
            pass
        yield s


def norm(s):
    return "".join(ch for ch in s if ch.strip())


def bold_blocks(slide):
    out = []
    for sh in walk(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        is_title_ph = False
        try:
            is_title_ph = bool(sh.is_placeholder and sh.placeholder_format.type in
                               (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE))
        except Exception:
            pass
        for para in sh.text_frame.paragraphs:
            txt = "".join(r.text for r in para.runs).strip()
            n = norm(txt)
            if not n or any(r in n for r in RESIDUE):
                continue
            bold = any(r.font.bold for r in para.runs)
            if not (bold or is_title_ph):
                continue
            if len(n) > MAXLEN:
                continue
            out.append((n, is_title_ph))
    return out


def has_le(t):
    s = t
    for w in LE_INSIDE:
        s = s.replace(w, "")
    return "了" in s


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    agg = {"human": [], "ai": []}
    for p, label, kind in DECKS:
        path = Path(p)
        if not path.is_file():
            print(f"!! 缺 {path}")
            continue
        prs = Presentation(str(path))
        rows = []
        for i, slide in enumerate(prs.slides, 1):
            for n, ist in bold_blocks(slide):
                rows.append((i, n, ist))
        agg[kind].extend(rows)
        lens = [len(n) for _, n, _ in rows]
        le = [n for _, n, _ in rows if has_le(n)]
        punc = [n for _, n, _ in rows if n.endswith(("。", "！"))]
        print("=" * 84)
        print(f"{label}（{kind}）加粗短块 {len(rows)} 条")
        if lens:
            print(f"  长度：min={min(lens)} 中位={statistics.median(lens)} "
                  f"均值={statistics.mean(lens):.1f} max={max(lens)}")
        print(f"  带「了」：{len(le)} 条 {[x[:26] for x in le][:6]}")
        print(f"  句末标点：{len(punc)} 条 {[x[:26] for x in punc][:4]}")

    print("\n" + "=" * 84)
    for kind in ("human", "ai"):
        rows = agg[kind]
        lens = [len(n) for _, n, _ in rows]
        if not lens:
            print(f"{kind}: 无数据")
            continue
        print(f"\n{kind} 合计 {len(rows)} 条加粗短块")
        print(f"  长度：min={min(lens)} 中位={statistics.median(lens)} "
              f"均值={statistics.mean(lens):.1f} max={max(lens)}")
        pcts = lambda q: sorted(lens)[min(len(lens) - 1, int(len(lens) * q))]
        print(f"  分位：P50={pcts(0.5)} P90={pcts(0.9)} P95={pcts(0.95)} P99={pcts(0.99)} max={max(lens)}")
        for th in (16, 18, 20, 22, 24, 26):
            n = sum(1 for x in lens if x > th)
            ex = [t[:18] for _, t, _ in rows if len(t) > th][:3]
            print(f"  长度 > {th}: {n} 条（{n/len(rows)*100:.1f}%）{ex}")
        le = [t for _, t, _ in rows if has_le(t)]
        print(f"  带「了」：{len(le)} 条（{len(le)/len(rows)*100:.1f}%）{[x[:24] for x in le][:6]}")
        punc = [t for _, t, _ in rows if t.endswith(("。", "！"))]
        print(f"  句末标点：{len(punc)} 条（{len(punc)/len(rows)*100:.1f}%）{[x[:24] for x in punc][:4]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())