#!/usr/bin/env python3
"""探针 3：查「我认」等短词的命中上下文，判断是套话还是子串误报。"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document

PATHS = [
    r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——老楼加装电梯 (2).docx",
    r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——让戈壁的风点亮东部的灯.docx",
    r"D:\0.DSH系统工作区\4.系统工作区\刘飞202430501219疏导教育法.docx",
]

# 要查的短词 + 它们的"正常后缀"（子串误报来源）
CHECK = {
    "我认": ["我认识", "我认真", "我认可", "我认为", "我承认", "我确认"],
    "最后": ["最后一步", "最后一次", "最后阶段", "最后一页"],
    "此外": [],
    "表面看": ["表面看是", "表面看似"],
}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    for p in PATHS:
        path = Path(p)
        if not path.is_file():
            continue
        d = Document(str(path))
        parts = [x.text for x in d.paragraphs]
        for tb in d.tables:
            for row in tb.rows:
                for cell in row.cells:
                    parts.append(cell.text)
        text = "\n".join(parts)
        print("=" * 70)
        print(path.name)
        for word, legit in CHECK.items():
            spans = [m.start() for m in re.finditer(re.escape(word), text)]
            if not spans:
                continue
            print(f"  词「{word}」命中 {len(spans)} 次：")
            for s in spans[:6]:
                ctx = text[max(0, s - 10): s + len(word) + 12].replace("\n", " ")
                is_legit = any(text.startswith(L, s) for L in legit)
                mark = "子串误报" if is_legit else "待判"
                print(f"      [{mark}] ...{ctx}...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())