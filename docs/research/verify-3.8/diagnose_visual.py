#!/usr/bin/env python3
"""诊断子 agent 这版稿子的两个视觉问题，判断是不是包里的缺口：

问题1（P06/P08）：浅蓝文字压在浅黄卡片上，几乎看不清。
   designcheck 的 background_contrast 只查「满版图压字」，纯色/形状卡片不在范围。
   这里量：文字颜色、所在形状的填充色、实际对比度（WCAG）。

问题2（P03）：模板页中间有个大白框，成品把它留空了。
   这里量：该页所有形状里，哪些是「有填充无文字」的大框。
"""
from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

DECK = r"C:\0.Computer\ppt-helper\work45_3.8标题验证\out\deck.pptx"
PAGES = (3, 6, 8)


def walk(shapes):
    for s in shapes:
        try:
            if s.shape_type == 6:
                yield from walk(s.shapes)
                continue
        except Exception:
            pass
        yield s


def rgb_of(color_format):
    try:
        if color_format.type is None:
            return None
        rgb = color_format.rgb
        return (rgb[0], rgb[1], rgb[2])
    except Exception:
        return None


def lum(rgb):
    def f(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    prs = Presentation(DECK)
    for idx in PAGES:
        slide = prs.slides[idx - 1]
        print("=" * 80)
        print(f"P{idx:02d}")
        for sh in walk(slide.shapes):
            has_text = getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip()
            # 形状填充色
            fill_rgb = None
            try:
                if sh.shape_type != MSO_SHAPE_TYPE.PICTURE:
                    fill_rgb = rgb_of(sh.fill.fore_color)
            except Exception:
                fill_rgb = None
            if not has_text:
                # 无字的大框 = 可能的空白容器
                w = (sh.width or 0) / 914400
                h = (sh.height or 0) / 914400
                if w > 2 and h > 1.2 and fill_rgb:
                    print(f"  [空框?] {sh.shape_type} {w:.2f}x{h:.2f}in  填充={fill_rgb}  "
                          f"transparency={getattr(sh.fill.fore_color, 'brightness', '?')}")
                continue
            # 有字的形状：取第一个 run 的颜色，跟形状填充或白底比
            color = None
            size = None
            for para in sh.text_frame.paragraphs:
                for r in para.runs:
                    if r.text.strip():
                        try:
                            color = rgb_of(r.font.color)
                        except Exception:
                            color = None
                        size = r.font.size.pt if r.font.size else None
                        break
                if color:
                    break
            text = sh.text_frame.text.strip().replace("\n", " / ")[:26]
            base = fill_rgb or (255, 255, 255)
            ratio = contrast(color, base) if color else None
            flag = ""
            if ratio is not None and ratio < 4.5:
                flag = f"  ⚠ 对比度 {ratio:.2f} < 4.5"
            print(f"  「{text}」 字色={color} 底色={base} {size}pt{flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())