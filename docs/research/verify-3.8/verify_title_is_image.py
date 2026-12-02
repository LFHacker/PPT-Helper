#!/usr/bin/env python3
"""核验子 agent 的说法：这套模板的标题是不是被烘进图片里。

如果 slide XML 里 a:t 为空、而页面上又确实有"标题字样"，
那说明标题是图片，DC-19/DC-20 这类基于文字的判据在它身上取不到对象。
这决定了「判据 = 0」到底证明了什么。
"""
from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation

DECKS = [
    (r"C:\Users\Administrator\Desktop\PPT\带班方略PPT.pptx", "模板"),
    (r"C:\0.Computer\ppt-helper\work45_3.8标题验证\out\deck.pptx", "成品"),
]


def walk(shapes):
    for s in shapes:
        try:
            if s.shape_type == 6:
                yield from walk(s.shapes)
                continue
        except Exception:
            pass
        yield s


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    for path, label in DECKS:
        p = Path(path)
        if not p.is_file():
            print(f"!! 缺 {p}")
            continue
        prs = Presentation(str(p))
        print("=" * 78)
        print(f"{label}：{p.name}　{len(prs.slides)} 页")
        for i, slide in enumerate(prs.slides, 1):
            texts, pics, bold = 0, 0, 0
            for sh in walk(slide.shapes):
                if getattr(sh, "has_text_frame", False):
                    for para in sh.text_frame.paragraphs:
                        t = "".join(r.text for r in para.runs).strip()
                        if t:
                            texts += 1
                            if any(r.font.bold for r in para.runs):
                                bold += 1
                if sh.shape_type == 13:      # PICTURE
                    pics += 1
            # 页面上到底有没有"像标题"的字
            preview = []
            for sh in walk(slide.shapes):
                if getattr(sh, "has_text_frame", False):
                    t = sh.text_frame.text.strip().replace("\n", " / ")
                    if t:
                        preview.append(t[:18])
            flag = "⚠ 无任何文字（标题只能是图片）" if texts == 0 else ""
            print(f"  P{i:02d} 文字块={texts:>2} 加粗={bold:>2} 图片={pics:>2}  {flag}")
            if preview:
                print(f"       {preview[:4]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())