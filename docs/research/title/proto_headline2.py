#!/usr/bin/env python3
"""新版标题判据原型 v2：以「加粗短块 = 标题层」为核心，按实测阈值判定。

实测依据（probe_boldstat.py，7 份稿）：
  加粗短块       人类 552 条       AI 90 条
  带完成体「了」   1 条（品牌名「饿了么」）  6 条（6.7%）
  以句末标点结尾   18 条（3.3%）     0 条      ← 方向反了，判据废弃
  净长 P95        23               22        ← 分不开，只做极端兜底

所以判据只立两条：
  DC-19 标题位出现叙述句（加粗块带完成体「了」）→ warn  人类 0/552
  DC-20 标题位带口语推进连接（也随之/于是/…）   → error 人类 0/552
  DC-17 标题过长（净长 > 30）                  → error 人类 0/552 兜底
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
# 「了」在词内、不是完成体的情况
LE_INSIDE = ("为了", "除了", "了解", "了不起", "了结", "受不了", "罢了", "饿了么", "明了", "明了")
CONNECT = ("也随之", "于是", "就得", "也就", "反而", "才行", "才好")

LEN_ERROR = 30      # 已废弃，仅保留常量说明用（实测人类加粗块 max=40，长度不可分）
MAX_CAND = 30       # 候选上限：超过 30 字的块按正文处理（人类正文段落也常加粗）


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


def has_completion_le(t: str) -> bool:
    if "了" not in t:
        return False
    s = t
    for w in LE_INSIDE:
        s = s.replace(w, "")
    return "了" in s


def title_blocks(slide):
    """返回 [(净长, 文字)] —— 被当作标题层排版的短块。

    三档来源，任一命中即可：
      1. 占位符角色 TITLE / CENTER_TITLE
      2. 形状名含「标题 / title」
      3. 段落加粗（人类与 AI 都用加粗表达标题层）
    """
    out = []
    for sh in walk(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        by_ph = False
        try:
            by_ph = bool(sh.is_placeholder and sh.placeholder_format.type in TITLE_PH)
        except Exception:
            pass
        by_name = any(h.lower() in str(sh.name or "").lower() for h in NAME_HINT)
        for para in sh.text_frame.paragraphs:
            txt = "".join(r.text for r in para.runs).strip()
            n = norm(txt)
            if not n or any(r in n for r in RESIDUE):
                continue
            if len(n) > MAX_CAND:
                continue
            bold = any(r.font.bold for r in para.runs)
            if not (bold or by_ph or by_name):
                continue
            # 纯数字 / 纯符号 / 单字标签不算标题
            if len(n) <= 1:
                continue
            out.append((len(n), n))
    return out


def judge(n: int, t: str) -> list[tuple[str, str, str]]:
    out = []
    # DC-17 长度判据已废弃：实测人类加粗块 P95=23、max=40，AI P95=22、max=26，完全重叠。
    # 人类会把正文段落加粗（标杆A 有 33~40 字的加粗正文），任何长度阈值都会误杀。
    if has_completion_le(t):
        out.append(("DC-19", "warn",
                    f"标题位出现叙述句（带完成体「了」）：「{t[:26]}」"))
    hits = [c for c in CONNECT if c in t]
    if hits:
        out.append(("DC-20", "error",
                    f"标题位带口语推进连接（{hits[0]}）：「{t[:26]}」"))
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
        found = []
        cand_n = 0
        lens = []
        for i, slide in enumerate(prs.slides, 1):
            for n, t in title_blocks(slide):
                cand_n += 1
                lens.append(n)
                for code, level, msg in judge(n, t):
                    found.append((i, code, level, msg))
                    totals[kind][level] += 1
        print("=" * 88)
        print(f"{label}（{kind}，{len(prs.slides)} 页，候选 {cand_n} 条"
              f"，净长中位 {statistics.median(lens) if lens else 0:.0f} max {max(lens) if lens else 0}）")
        if not found:
            print("  命中：无")
        for i, code, level, msg in found:
            print(f"  P{i:02d} [{level}] {code}: {msg}")

    print("\n" + "=" * 88)
    for k in ("human", "ai"):
        t = totals[k]
        print(f"{k:<6} error={t['error']:<3} warn={t['warn']}")
    ok = totals["human"]["error"] == 0 and totals["human"]["warn"] == 0
    print(f"\n验收（人类 error=0 且 warn=0）：{'通过' if ok else '未通过'}")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())