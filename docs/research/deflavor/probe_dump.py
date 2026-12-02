#!/usr/bin/env python3
"""探针 6：把 AI 稿和标杆的正文全文打出来，用眼睛看差别在哪。"""
from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE


def walk(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from walk(sh.shapes)
        else:
            yield sh


def dump(path: str, label: str, max_pages: int = 99) -> None:
    prs = Presentation(path)
    print("=" * 78)
    print(f"{label}  {Path(path).name}")
    for i, slide in enumerate(prs.slides, 1):
        if i > max_pages:
            break
        texts = []
        for sh in walk(slide.shapes):
            if sh.has_text_frame and sh.text_frame.text.strip():
                texts.append(sh.text_frame.text.strip().replace("\n", " / "))
        notes = ""
        if slide.has_notes_slide:
            try:
                notes = slide.notes_slide.notes_text_frame.text.strip().replace("\n", " / ")
            except Exception:
                notes = ""
        print(f"\n--- 第 {i} 页 ---")
        for t in texts:
            print(f"  上屏: {t}")
        if notes:
            print(f"  备注: {notes[:300]}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    dump(r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx", "AI 稿 work41")
    dump(r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx", "AI 稿 work38", 4)
    dump(r"C:\0.PPT标杆库\副本理论现实知行(1).pptx", "标杆 A", 6)