#!/usr/bin/env python3
"""量化「明天汇报PPT.pptx」的标题层：长度分布、句式特征、与正文的关系。

目的：既然这份是真人做的、并且用户认定它的标题是对的，
就从它身上量出标题的正面标尺，而不是继续靠反例猜。
"""
from __future__ import annotations

import re
import statistics
import sys
from collections import Counter
from pathlib import Path

from pptx import Presentation

DECK = r"C:\Users\Administrator\Desktop\cache\明天汇报PPT.pptx"


def walk(shapes):
    for s in shapes:
        try:
            if s.shape_type == 6:
                yield from walk(s.shapes)
                continue
        except Exception:
            pass
        yield s


def paragraphs_with_size(slide):
    out = []

    def w(shapes):
        for sh in walk(shapes):
            if not getattr(sh, "has_text_frame", False):
                continue
            for para in sh.text_frame.paragraphs:
                txt = "".join(r.text for r in para.runs).strip()
                if not txt:
                    continue
                size = 0.0
                for r in para.runs:
                    if r.font.size:
                        size = max(size, r.font.size.pt)
                top = sh.top if sh.top is not None else 0
                out.append((size, txt, top))
    w(slide.shapes)
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    prs = Presentation(DECK)
    all_titles: list[tuple[int, float, str]] = []
    all_body_chars = []

    print(f"{'页':>4} {'字号':>6} {'字长':>5}  标题文字")
    print("-" * 78)
    for i, slide in enumerate(prs.slides, 1):
        rows = paragraphs_with_size(slide)
        if not rows:
            continue
        top = max(sz for sz, _, _ in rows)
        body = [t for sz, t, _ in rows if sz < max(18.0, top - 4.0)]
        all_body_chars.append(sum(len(t) for t in body))
        for sz, txt, pos in rows:
            if sz < max(18.0, top - 4.0):
                continue
            if len(txt) > 40:          # 明显是正文的，先剔掉看标题
                continue
            all_titles.append((i, sz, txt))
            print(f"{i:>4} {sz:>6.0f} {len(txt):>5}  {txt}")

    lens = [len(t) for _, _, t in all_titles]
    print("\n" + "=" * 78)
    print(f"标题条数 {len(lens)}　长度：min={min(lens)} 中位={statistics.median(lens)} "
          f"均值={statistics.mean(lens):.1f} max={max(lens)}")
    print(f"长度分布：{sorted(Counter(lens).items())}")

    # 句式特征
    feat = {
        "以句末标点结尾": [t for _, _, t in all_titles if t.rstrip().endswith(("。", "！", "？", "…"))],
        "含问号": [t for _, _, t in all_titles if "？" in t or "?" in t],
        "含冒号": [t for _, _, t in all_titles if "：" in t or ":" in t],
        "含间隔号·": [t for _, _, t in all_titles if "·" in t],
        "含逗号": [t for _, _, t in all_titles if "，" in t],
        "含完成体「了」": [t for _, _, t in all_titles if "了" in t],
        "含判断词": [t for _, _, t in all_titles
                     if any(w in t for w in ("是", "应", "要", "必须", "表明", "说明",
                                             "体现", "意味着", "要求", "需要", "在于"))],
    }
    print("\n句式特征命中：")
    for k, v in feat.items():
        print(f"  {k:<12} {len(v):>3} 条  {[x[:18] for x in v][:5]}")

    print(f"\n有标题的页：{len(set(p for p, _, _ in all_titles))} / {len(prs.slides)}")
    print(f"每页正文平均字数：{statistics.mean(all_body_chars):.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())