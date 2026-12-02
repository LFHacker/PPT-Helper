#!/usr/bin/env python3
"""探针 v3：用「最长连续公共子串」量标题与正文的关系，并修正长度统计。

为什么要换算法：n-gram 重复率会被「核心术语」污染——
标题提出概念（如「价值判断和价值选择」），正文必然反复出现这个词组，
这类重复是人写的正常现象，不是摘句。

真正的「摘句」特征是：标题整句或大半句**连续**地出现在正文里。
所以量两条：
  A 标题净长度（剥掉换行与空白）的分布
  B 标题与正文的「最长连续公共子串」长度，及其占标题净长的比例
"""
from __future__ import annotations

import statistics
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER

DECKS = [
    (r"C:\Users\Administrator\Desktop\cache\明天汇报PPT.pptx", "明天汇报"),
    (r"C:\0.PPT标杆库\副本理论现实知行(1).pptx", "标杆A"),
    (r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx", "标杆B"),
    (r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx", "AI-work41"),
    (r"C:\0.Computer\ppt-helper\work37_图片流程测试\out\测试-白衣秉丹心.pptx", "AI-work37"),
    (r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx", "AI-work38"),
    (r"C:\0.Computer\ppt-helper\work40_3.7纯净验证\out\deck.pptx", "AI-work40"),
]

RESIDUE = ("单机添加", "标题文本内容", "单击此处", "点击此处", "在此输入", "Lorem")
TITLE_PH = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE}
NAME_HINT = ("标题", "title")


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


def max_size(sh):
    size = 0.0
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size:
                size = max(size, r.font.size.pt)
    return size


def find_title(slide, slide_h):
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


def body_text(slide, title_text):
    return "\n".join(para_text(sh) for sh in walk(slide.shapes)
                     if getattr(sh, "has_text_frame", False)
                     and para_text(sh) and para_text(sh) != title_text)


def norm(s: str) -> str:
    return "".join(ch for ch in s if ch.strip())


def longest_common_substring(a: str, b: str) -> int:
    """返回最长连续公共子串长度。两两都不长，DP 足够。"""
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        ai = a[i - 1]
        for j in range(1, len(b) + 1):
            if ai == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def analyze(path: Path, label: str) -> dict:
    prs = Presentation(str(path))
    slide_h = prs.slide_height or 1
    rows = []
    for i, slide in enumerate(prs.slides, 1):
        got = find_title(slide, slide_h)
        if not got:
            continue
        text, method = got
        t = norm(text)
        body = norm(body_text(slide, text))
        lcs = longest_common_substring(t, body)
        rows.append({
            "page": i, "text": text.replace("\n", " / "), "len": len(t),
            "method": method, "lcs": lcs, "ratio": round(lcs / len(t), 2) if t else 0,
        })
    return {"label": label, "rows": rows}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    res = []
    for p, label in DECKS:
        path = Path(p)
        if not path.is_file():
            print(f"!! 缺 {path}")
            continue
        res.append(analyze(path, label))

    human = [r for r in res if not r["label"].startswith("AI")]
    ai = [r for r in res if r["label"].startswith("AI")]

    def dump(group, title):
        print("=" * 88)
        print(title)
        for r in group:
            print(f"\n--- {r['label']}（{len(r['rows'])} 条）---")
            for x in r["rows"]:
                flag = ""
                if x["len"] > 15:
                    flag += " [长]"
                if x["lcs"] >= 10:
                    flag += " [摘句]"
                print(f"  P{x['page']:02d} len={x['len']:>2} LCS={x['lcs']:>2} "
                      f"({x['ratio']:.2f}) 「{x['text'][:38]}」{flag}")

    dump(human, "人类语料")
    dump(ai, "AI 语料")

    print("\n" + "=" * 88)
    for name, group in (("人类", human), ("AI", ai)):
        rows = [x for r in group for x in r["rows"]]
        if not rows:
            continue
        lens = [x["len"] for x in rows]
        lcs = [x["lcs"] for x in rows]
        print(f"\n{name} 合计 {len(rows)} 条")
        print(f"  净长度：min={min(lens)} 中位={statistics.median(lens)} "
              f"均值={statistics.mean(lens):.1f} max={max(lens)}")
        print(f"  LCS ：min={min(lcs)} 中位={statistics.median(lcs)} "
              f"均值={statistics.mean(lcs):.1f} max={max(lcs)}")
        for th in (8, 10, 12, 15):
            n = sum(1 for x in rows if x["lcs"] >= th)
            ex = [x["text"][:20] for x in rows if x["lcs"] >= th][:3]
            print(f"  LCS ≥ {th}: {n} 条  {ex}")
        for th in (12, 15, 18, 20):
            n = sum(1 for x in rows if x["len"] > th)
            ex = [x["text"][:20] for x in rows if x["len"] > th][:3]
            print(f"  长度 > {th}: {n} 条  {ex}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())