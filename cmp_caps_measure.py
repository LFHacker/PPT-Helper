# -*- coding: utf-8 -*-
"""量一页一页的「装饰件 / 形状 / 文字面积」，用于对照 SKILL.md 的上下限。

装饰件定义：非图片、无文字（或文字为空）的 autoshape / 线条 / 自由形状。
"""
import io
import statistics as st
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from pptx import Presentation
from pptx.util import Emu

SHAPE_PIC = 13


def measure(path: Path) -> dict:
    pr = Presentation(str(path))
    W, H = pr.slide_width, pr.slide_height
    area = float(W) * float(H)
    rows = []
    for idx, s in enumerate(pr.slides, 1):
        shapes = list(s.shapes)
        pics = [x for x in shapes if x.shape_type == SHAPE_PIC]
        texts = [x for x in shapes if x.has_text_frame and x.text_frame.text.strip()]
        decor = []
        for x in shapes:
            if x.shape_type == SHAPE_PIC:
                continue
            if x.has_text_frame and x.text_frame.text.strip():
                continue
            decor.append(x)
        text_area = 0.0
        for x in texts:
            try:
                text_area += float(x.width) * float(x.height)
            except Exception:
                pass
        pic_area = 0.0
        for x in pics:
            try:
                pic_area += float(x.width) * float(x.height)
            except Exception:
                pass
        rows.append({
            "page": idx, "shapes": len(shapes), "decor": len(decor),
            "pics": len(pics), "texts": len(texts),
            "text_pct": round(text_area / area * 100, 1),
            "pic_pct": round(pic_area / area * 100, 1),
        })
    n = len(rows)
    return {
        "pages": n,
        "shapes_med": st.median([r["shapes"] for r in rows]) if n else 0,
        "decor_med": st.median([r["decor"] for r in rows]) if n else 0,
        "decor_max": max([r["decor"] for r in rows], default=0),
        "text_med": st.median([r["text_pct"] for r in rows]) if n else 0,
        "rows": rows,
    }


if __name__ == "__main__":
    for tag, p in (("A·2.9 上一版", r"D:\0.computer\1.Python\ppt-helper\cmpA29\out\deck.pptx"),
                   ("A·2.9 新版", r"D:\0.computer\1.Python\ppt-helper\cmpA29b\out\deck.pptx")):
        f = Path(p)
        if not f.is_file():
            print(f"{tag}: 还没出稿"); continue
        m = measure(f)
        print(f"=== {tag}  {m['pages']} 页")
        print(f"    形状/页 中位 {m['shapes_med']:.1f}（上限 16）")
        print(f"    装饰/页 中位 {m['decor_med']:.0f}（上限 3，最大 {m['decor_max']}）")
        print(f"    文字面积/页 中位 {m['text_med']:.1f}%（上限 25）")
        over_d = [r["page"] for r in m["rows"] if r["decor"] > 3]
        over_s = [r["page"] for r in m["rows"] if r["shapes"] > 16]
        print(f"    超标页：装饰 >3 的 {len(over_d)} 页 {over_d[:8]}；形状 >16 的 {len(over_s)} 页 {over_s[:8]}")