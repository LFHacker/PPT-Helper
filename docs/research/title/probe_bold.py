#!/usr/bin/env python3
"""探针 v5：能不能用「加粗」把卡片标题从正文条目里分出来？

背景：人类稿的卡片标题与正文条目常常同字号（都 24pt），靠加粗/颜色区分。
如果加粗可靠，就能把判据从"页眉标题层"扩展到"卡片标题层"，
那才是用户抱怨「材料原句占了标题位」真正发生的地方。
"""
from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation

DECKS = [
    (r"C:\Users\Administrator\Desktop\cache\明天汇报PPT.pptx", "人类-明天汇报", "human"),
    (r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx", "AI-work41", "ai"),
    (r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx", "AI-work38", "ai"),
]

RESIDUE = ("单机添加", "标题文本内容", "单击此处", "点击此处", "在此输入")


def walk(shapes):
    for s in shapes:
        try:
            if s.shape_type == 6:
                yield from walk(s.shapes)
                continue
        except Exception:
            pass
        yield s


def blocks(slide):
    """返回 [(净长, 字号, 是否加粗, 文字, 是否占位符标题)]"""
    out = []
    for sh in walk(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        is_title_ph = False
        try:
            from pptx.enum.shapes import PP_PLACEHOLDER
            is_title_ph = bool(sh.is_placeholder and sh.placeholder_format.type in
                               (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE))
        except Exception:
            pass
        for para in sh.text_frame.paragraphs:
            txt = "".join(r.text for r in para.runs).strip()
            n = "".join(ch for ch in txt if ch.strip())
            if not n or any(r in n for r in RESIDUE):
                continue
            size = 0.0
            bold = False
            for r in para.runs:
                if r.font.size:
                    size = max(size, r.font.size.pt)
                if r.font.bold:
                    bold = True
            out.append((len(n), size, bold, n, is_title_ph))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    for p, label, kind in DECKS:
        path = Path(p)
        if not path.is_file():
            continue
        prs = Presentation(str(path))
        print("=" * 88)
        print(f"{label}（{kind}）")
        for i, slide in enumerate(prs.slides, 1):
            bs = blocks(slide)
            if not bs:
                continue
            # 每页打印净长 ≤ 30 的块，标注字号/加粗
            short = [b for b in bs if b[0] <= 30]
            print(f"\n  --- P{i:02d} ---")
            for n, size, bold, txt, ist in short:
                mark = "★标题位" if ist else "      "
                b = "粗" if bold else "  "
                print(f"    {mark} {size:>5.0f}pt {b} len={n:>2} 「{txt[:34]}」")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())