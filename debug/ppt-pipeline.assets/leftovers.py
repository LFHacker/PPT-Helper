#!/usr/bin/env python3
"""遗留模板文字检查（DC-17）：成稿里还留着模板的原话，就是没改干净。

来由（2026-11-27 实测）：我用脚本"从零造稿"，只替换了标题和正文两块，
template 上其余的装饰标签/编号全留着 —— 渲染出来 P02 目录叠字、P04/P05 互相压字，
**而 designcheck 只报了 1 条提示**（它看不见"内容有没有替换"）。
这条规则补的就是这个盲区。

用法：
    python leftovers.py <成品.pptx> --template <模板.pptx> [--strict]
退出码：0 干净 / 2 有遗留（--strict 时）/ 3 缺文件
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# 模板里允许保留的通用字样（页码、栏目、单位名等），不算"没改干净"
WHITELIST = (
    "目录", "第一部分", "第二部分", "第三部分", "第四部分", "第五部分",
    "课程概述", "学情分析", "创新举措", "教学成效",
)


def texts(deck: Path, min_len: int = 4) -> dict[str, int]:
    """收集一本稿子里所有文本（去空白），按出现次数计数。"""
    from pptx import Presentation  # noqa: PLC0415

    prs = Presentation(str(deck))
    out: dict[str, int] = {}

    def walk(shapes):
        for sh in shapes:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                walk(sh.shapes)
                continue
            if sh.has_text_frame and sh.text_frame.text.strip():
                t = re.sub(r"\s", "", sh.text_frame.text.strip())
                if len(t) >= min_len:
                    out[t] = out.get(t, 0) + 1

    for slide in prs.slides:
        walk(slide.shapes)
    return out


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="DC-17：成稿里遗留的模板文字")
    ap.add_argument("deck")
    ap.add_argument("--template", required=True)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--show", type=int, default=12)
    ap.add_argument("--tolerance", type=int, default=3,
                    help="允许的最大遗留条数（默认 3：个别通用标签可接受）")
    a = ap.parse_args(argv)

    deck, tpl = Path(a.deck), Path(a.template)
    if not deck.is_file() or not tpl.is_file():
        print("缺文件", file=sys.stderr)
        return 3

    tpl_texts = texts(tpl)
    deck_texts = texts(deck)

    leftovers = []
    for t, n in deck_texts.items():
        if t in tpl_texts and not any(w in t for w in WHITELIST):
            leftovers.append((t, n))

    total = sum(n for _, n in leftovers)
    print(f"《{deck.name}》 文本块 {sum(deck_texts.values())} 个，"
          f"其中 **{len(leftovers)} 条 / {total} 处**与模板原文相同")
    if leftovers and len(leftovers) > a.tolerance:
        for t, n in sorted(leftovers, key=lambda x: -x[1])[: a.show]:
            print(f"  · 「{t[:40]}」 ×{n}")
        if len(leftovers) > a.show:
            print(f"  … 另有 {len(leftovers) - a.show} 条")
        print("")
        print("判定：✗ 没改干净 —— 这些是模板原话，正式交付前必须替换或删除")
        return 2 if a.strict else 0
    if leftovers:
        print("  （在容忍范围内，供参考）")
        for t, n in sorted(leftovers, key=lambda x: -x[1])[: a.show]:
            print(f"  · 「{t[:40]}」 ×{n}")
    print(f"判定：✓ 没有超标的遗留模板文字（容忍 ≤{a.tolerance} 条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())