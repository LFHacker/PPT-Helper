#!/usr/bin/env python3
"""探针 v4：不预设"哪一块是标题"，而是量全篇所有短文本块的形态。

起因：v3 只取每页最像标题的那一块，结果 AI 稿看起来干净——
因为材料原句被放在卡片小标题位，不是页眉。所以必须把口径放宽到
"任何可能被当标题排版的短块"（净长 ≤ 30 字）。

量五类形态，看人类与 AI 有没有可分之处：
  ① 带完成体「了」
  ② 带口语推进连接（也随之 / 于是 / 就得 / 也就 / 都…了 / 反而）
  ③ 以句末标点结尾
  ④ 含冒号（结构标签）
  ⑤ 含竖线编号
"""
from __future__ import annotations

import statistics
import sys
from pathlib import Path

from pptx import Presentation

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
ENDPUNCT = ("。", "！", "？", "…")
LE_INSIDE = ("为了", "除了", "了解", "了不起", "了结", "受不了")
CONNECT = ("也随之", "于是", "就得", "也就", "反而", "才行", "才好", "才能让")


def walk(shapes):
    for s in shapes:
        try:
            if s.shape_type == 6:
                yield from walk(s.shapes)
                continue
        except Exception:
            pass
        yield s


def norm(s: str) -> str:
    return "".join(ch for ch in s if ch.strip())


def short_blocks(slide) -> list[str]:
    out = []
    for sh in walk(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        for para in sh.text_frame.paragraphs:
            txt = "".join(r.text for r in para.runs).strip()
            if not txt:
                continue
            n = norm(txt)
            if not n or len(n) > 30:
                continue
            if any(r in n for r in RESIDUE):
                continue
            out.append(n)
    return out


def has_le(t: str) -> bool:
    if "了" not in t:
        return False
    stripped = t
    for w in LE_INSIDE:
        stripped = stripped.replace(w, "")
    return "了" in stripped


def analyze(path: Path, label: str, kind: str) -> dict:
    prs = Presentation(str(path))
    blocks = []
    for slide in prs.slides:
        blocks.extend(short_blocks(slide))
    feats = {
        "带「了」": [b for b in blocks if has_le(b)],
        "带口语连接": [b for b in blocks if any(c in b for c in CONNECT)],
        "句末标点": [b for b in blocks if b.endswith(ENDPUNCT)],
        "含冒号": [b for b in blocks if "：" in b or ":" in b],
        "含竖线": [b for b in blocks if "｜" in b or "|" in b],
    }
    lens = [len(b) for b in blocks]
    return {"label": label, "kind": kind, "n": len(blocks), "feats": feats,
            "lens": lens, "blocks": blocks}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    res = []
    for p, label, kind in DECKS:
        path = Path(p)
        if not path.is_file():
            print(f"!! 缺 {path}")
            continue
        res.append(analyze(path, label, kind))

    print(f"{'语料':<14}{'类':>5}{'短块数':>7}{'带了':>7}{'口语连接':>9}{'句末标点':>9}{'含冒号':>7}{'含竖线':>7}")
    print("-" * 76)
    for r in res:
        f = r["feats"]
        print(f"{r['label']:<14}{r['kind']:>5}{r['n']:>7}{len(f['带「了」']):>7}"
              f"{len(f['带口语连接']):>9}{len(f['句末标点']):>9}"
              f"{len(f['含冒号']):>7}{len(f['含竖线']):>7}")

    print("\n逐条明细（只列命中的）：")
    for r in res:
        print(f"\n--- {r['label']}（{r['n']} 个短块）---")
        for k, v in r["feats"].items():
            if v:
                print(f"  {k}：{len(v)} 条  {v[:6]}")
        if r["lens"]:
            print(f"  长度：中位={statistics.median(r['lens'])} max={max(r['lens'])}")

    print("\n" + "=" * 76)
    for name in ("human", "ai"):
        group = [r for r in res if r["kind"] == name]
        tot = sum(r["n"] for r in group)
        print(f"\n{name} 合计 {tot} 个短块")
        for k in ("带「了」", "带口语连接", "句末标点"):
            n = sum(len(r["feats"][k]) for r in group)
            print(f"  {k:<10} {n:>3} 条（{n/max(tot,1)*100:.1f}%）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())