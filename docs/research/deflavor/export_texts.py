#!/usr/bin/env python3
"""把十份语料的纯文本导出到 _refs/texts，供 node 侧的 scan.js 评测。"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

CORP = [
    (r"C:\0.PPT标杆库\副本理论现实知行(1).pptx", "bench_A"),
    (r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx", "bench_B"),
    (r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx", "ai_work41"),
    (r"C:\0.Computer\ppt-helper\work37_图片流程测试\out\测试-白衣秉丹心.pptx", "ai_work37"),
    (r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx", "ai_work38"),
    (r"C:\0.Computer\ppt-helper\work40_3.7纯净验证\out\deck.pptx", "ai_work40"),
    (r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——老楼加装电梯 (2).docx", "human_teaching1"),
    (r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——让戈壁的风点亮东部的灯.docx", "human_teaching2"),
    (r"D:\0.DSH系统工作区\4.系统工作区\刘飞202430501219疏导教育法.docx", "human_guidance"),
    (r"D:\0.DSH系统工作区\4.系统工作区\docx-format-fix\第23期预备党员转正大会会议记录（规范格式）.docx", "human_minutes"),
]


def walk(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from walk(sh.shapes)
        else:
            yield sh


def deck_text(path: Path) -> str:
    prs = Presentation(str(path))
    parts = []
    for s in prs.slides:
        for sh in walk(s.shapes):
            if sh.has_text_frame and sh.text_frame.text.strip():
                parts.append(sh.text_frame.text.strip())
        if s.has_notes_slide:
            try:
                t = s.notes_slide.notes_text_frame.text.strip()
                if t:
                    parts.append(t)
            except Exception:
                pass
    return "\n".join(parts)


def docx_text(path: Path) -> str:
    d = Document(str(path))
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for tb in d.tables:
        for r in tb.rows:
            for c in r.cells:
                if c.text.strip():
                    parts.append(c.text)
    return "\n".join(parts)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    out = Path(__file__).parent / "_refs" / "texts"
    out.mkdir(parents=True, exist_ok=True)
    for p, name in CORP:
        path = Path(p)
        if not path.is_file():
            print(f"MISS {name}")
            continue
        text = deck_text(path) if path.suffix.lower() == ".pptx" else docx_text(path)
        (out / f"{name}.txt").write_text(text, encoding="utf-8")
        chars = len(re.sub(r"\s", "", text))
        print(f"{name:18} {chars:6} 字")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())