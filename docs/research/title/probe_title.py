#!/usr/bin/env python3
"""探针：把 designcheck.py 的 headline_rules() 原样复刻，逐页打印诊断。

要回答三个问题：
  1. 认「标题」这一步实际依据什么
  2. 判「标题不合格」这一步实际依据什么
  3. 在六份真实稿上，它误报多少、漏报多少、整页放弃多少
"""
from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation

# ---- 与 designcheck.py 747~820 行保持一致 ----
_JUDGE_WORDS = ("是", "应", "要", "必须", "表明", "说明", "体现", "意味着", "要求", "需要", "在于")

DECKS = [
    (r"C:\Users\Administrator\Desktop\cache\明天汇报PPT.pptx", "人类-明天汇报", "human"),
    (r"C:\0.PPT标杆库\副本理论现实知行(1).pptx", "标杆A", "bench"),
    (r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx", "标杆B", "bench"),
    (r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx", "AI-work41", "ai"),
    (r"C:\0.Computer\ppt-helper\work37_图片流程测试\out\测试-白衣秉丹心.pptx", "AI-work37", "ai"),
    (r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx", "AI-work38", "ai"),
    (r"C:\0.Computer\ppt-helper\work40_3.7纯净验证\out\deck.pptx", "AI-work40", "ai"),
]


def paragraphs_with_size(slide):
    out = []

    def walk(shapes):
        for s in shapes:
            try:
                if s.shape_type == 6:
                    yield from walk(s.shapes)
                    continue
            except Exception:
                pass
            yield s

    for sh in walk(slide.shapes):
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
            out.append((size, txt))
    return out


def analyze(path: Path, name: str, kind: str) -> dict:
    prs = Presentation(str(path))
    rec = {
        "name": name, "kind": kind, "pages": 0,
        "skipped_no_size": 0,      # top<18 整页放弃
        "skipped_no_top": 0,       # 没有任何字号信息
        "title_cands": [],         # 被判为标题层的段落
        "dc17_error": [], "dc17_warn": [], "dc18": [],
        "pages_skipped": [],
    }
    for i, slide in enumerate(prs.slides, 1):
        rec["pages"] += 1
        rows = paragraphs_with_size(slide)
        if not rows:
            rec["skipped_no_top"] += 1
            continue
        top = max(sz for sz, _ in rows)
        if top == 0:
            rec["skipped_no_size"] += 1
            rec["pages_skipped"].append(i)
            continue
        if top < 18:
            rec["skipped_no_size"] += 1
            rec["pages_skipped"].append(i)
            continue
        for sz, txt in rows:
            if sz < max(18.0, top - 4.0):
                continue
            rec["title_cands"].append((i, sz, txt))
            if len(txt) > 20:
                continue
            if txt.rstrip().endswith(("。", "！", "？", "...", "…")):
                rec["dc17_error"].append((i, txt))
                continue
            hits = [w for w in _JUDGE_WORDS if w in txt]
            if len(txt) >= 10 and hits:
                rec["dc17_warn"].append((i, txt, hits))
        for sz, txt in rows:
            if "：" in txt or ":" in txt:
                after = txt.split("：")[-1].split(":")[-1]
                if len(after) >= 12:
                    rec["dc18"].append((i, txt))
    return rec


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    recs = []
    for p, name, kind in DECKS:
        path = Path(p)
        if not path.is_file():
            print(f"!! 缺 {path.name}")
            continue
        recs.append(analyze(path, name, kind))

    print("=" * 92)
    print(f"{'语料':<14}{'类':>4}{'页数':>5}{'字号缺失/过小整页放弃':>22}{'进入标题层候选':>16}{'DC17err':>9}{'DC17warn':>9}{'DC18':>6}")
    print("-" * 92)
    for r in recs:
        print(f"{r['name']:<14}{r['kind']:>4}{r['pages']:>5}{r['skipped_no_size']:>22}"
              f"{len(r['title_cands']):>16}{len(r['dc17_error']):>9}{len(r['dc17_warn']):>9}{len(r['dc18']):>6}")

    print("\n" + "=" * 92)
    print("逐份明细")
    for r in recs:
        print(f"\n--- {r['name']}（{r['pages']} 页）---")
        if r["pages_skipped"]:
            print(f"  整页放弃的页码（字号读不到或 <18pt）：{r['pages_skipped'][:20]}"
                  f"{' …' if len(r['pages_skipped']) > 20 else ''}")
        if r["title_cands"]:
            print("  被判为标题层的段落（前 12 条）：")
            for pg, sz, txt in r["title_cands"][:12]:
                print(f"    P{pg:02d} {sz:>4.0f}pt  「{txt[:34]}」")
        if r["dc17_error"]:
            print(f"  DC-17 error：{[(p, t[:20]) for p, t in r['dc17_error']][:6]}")
        if r["dc17_warn"]:
            print("  DC-17 warn：")
            for p, t, hits in r["dc17_warn"][:8]:
                print(f"    P{p:02d} 「{t}」  命中判断词={hits}")
        if r["dc18"]:
            print(f"  DC-18：{[(p, t[:24]) for p, t in r['dc18']][:6]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())