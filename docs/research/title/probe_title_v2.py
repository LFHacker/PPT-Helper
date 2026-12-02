#!/usr/bin/env python3
"""探针 v2：用「占位符角色优先」的方式认标题，在三份人类稿上量长度与正文重复。

这是新版 DC-17 / DC-18 的设计原型。认对象的优先级：
  1. 占位符角色（TITLE / CENTER_TITLE）
  2. 形状名含「标题 / title」
  3. 字号最大且位于页面上部 45%
三者都没有 → 该页不判（不猜）。

量三件事，供定阈值：
  A 标题长度分布
  B 标题与同页正文的 6 字片段重复率
  C 标题层里混进正文条目的比例（用长度 > 20 近似）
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
]

# 模板自带的占位残留，不算标题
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


def shape_name(sh):
    try:
        return str(sh.name or "")
    except Exception:
        return ""


def find_title(slide):
    """返回 (text, method, size) 或 None。"""
    shapes = [s for s in walk(slide.shapes) if getattr(s, "has_text_frame", False)]
    shapes = [s for s in shapes if para_text(s)]

    # 1. 占位符角色
    for sh in shapes:
        try:
            if sh.is_placeholder and sh.placeholder_format.type in TITLE_PH:
                t = para_text(sh)
                if t and not any(r in t for r in RESIDUE):
                    return t, "placeholder", max_size(sh)
        except Exception:
            pass

    # 2. 形状名
    for sh in shapes:
        n = shape_name(sh).lower()
        if any(h.lower() in n for h in NAME_HINT):
            t = para_text(sh)
            if t and not any(r in t for r in RESIDUE):
                return t, "shape-name", max_size(sh)

    # 3. 最大字号 + 页面上部 45%
    if not shapes:
        return None
    h = slide.part.package.presentation_part.presentation.slide_height or 1
    cand = []
    for sh in shapes:
        t = para_text(sh)
        if not t or any(r in t for r in RESIDUE):
            continue
        cand.append((max_size(sh), sh.top or 0, t))
    if not cand:
        return None
    top_size = max(c[0] for c in cand)
    if top_size < 16:
        return None
    upper = [c for c in cand if c[0] >= top_size - 2 and c[1] <= h * 0.45]
    if not upper:
        return None
    upper.sort(key=lambda c: -c[0])
    return upper[0][2], "size+position", upper[0][0]


def body_text(slide, title_text: str) -> str:
    parts = []
    for sh in walk(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        t = para_text(sh)
        if not t or t == title_text:
            continue
        parts.append(t)
    return "\n".join(parts)


def ngram_overlap(title: str, body: str, n: int = 6) -> tuple[int, int]:
    """标题里有多少个 n 字片段出现在正文中。返回 (命中片段数, 标题片段总数)。"""
    clean = "".join(ch for ch in title if ch.strip())
    if len(clean) < n:
        return 0, 0
    grams = [clean[i:i + n] for i in range(len(clean) - n + 1)]
    hit = sum(1 for g in grams if g in body)
    return hit, len(grams)


def analyze(path: Path, label: str) -> dict:
    prs = Presentation(str(path))
    rows = []
    methods = {}
    for i, slide in enumerate(prs.slides, 1):
        got = find_title(slide)
        if not got:
            methods["未认到"] = methods.get("未认到", 0) + 1
            continue
        text, method, size = got
        methods[method] = methods.get(method, 0) + 1
        body = body_text(slide, text)
        hit, total = ngram_overlap(text, body)
        rows.append({
            "page": i, "text": text, "len": len(text), "size": size,
            "method": method, "hit": hit, "total": total,
            "ratio": round(hit / total, 2) if total else None,
        })
    return {"label": label, "rows": rows, "methods": methods, "pages": len(prs.slides)}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    results = []
    for p, label in DECKS:
        path = Path(p)
        if not path.is_file():
            print(f"!! 缺 {path}")
            continue
        results.append(analyze(path, label))

    for r in results:
        print("=" * 84)
        print(f"{r['label']}　{r['pages']} 页　认标题方式 {r['methods']}")
        for row in r["rows"]:
            print(f"  P{row['page']:02d} {row['size']:>5.0f}pt len={row['len']:>2} "
                  f"重复={row['hit']}/{row['total']} 「{row['text'][:40]}」")
        lens = [x["len"] for x in r["rows"]]
        if lens:
            print(f"  长度：min={min(lens)} 中位={statistics.median(lens)} "
                  f"均值={statistics.mean(lens):.1f} max={max(lens)}")
        over20 = [x for x in r["rows"] if x["len"] > 20]
        print(f"  超过 20 字的：{len(over20)} 条 {[x['text'][:22] for x in over20][:4]}")

    # 合并统计
    print("\n" + "=" * 84)
    all_rows = [x for r in results for x in r["rows"]]
    lens = [x["len"] for x in all_rows]
    print(f"三份合计 {len(all_rows)} 条标题")
    print(f"  长度：min={min(lens)} 中位={statistics.median(lens)} "
          f"均值={statistics.mean(lens):.1f} max={max(lens)}")
    pctl = lambda p: sorted(lens)[min(len(lens) - 1, int(len(lens) * p))]
    print(f"  分位：P50={pctl(0.50)} P75={pctl(0.75)} P90={pctl(0.90)} P95={pctl(0.95)} max={max(lens)}")
    for th in (12, 15, 18, 20, 22, 25):
        over = [x for x in all_rows if x["len"] > th]
        print(f"  超过 {th:>2} 字：{len(over):>2} 条（{len(over)/len(all_rows)*100:.1f}%）"
              f" {[x['text'][:16] for x in over][:3]}")

    ratios = [x["ratio"] for x in all_rows if x["ratio"] is not None]
    if ratios:
        print(f"\n  正文重复率（6 字片段）：中位={statistics.median(ratios)} "
              f"均值={statistics.mean(ratios):.2f} max={max(ratios)}")
        for th in (0.0, 0.2, 0.3, 0.5):
            over = [x for x in all_rows if x["ratio"] is not None and x["ratio"] > th]
            print(f"  重复率 > {th}: {len(over)} 条 {[x['text'][:16] for x in over][:3]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())