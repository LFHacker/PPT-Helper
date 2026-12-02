#!/usr/bin/env python3
"""探针：把对比度判据从「满版图压字」扩到「纯色形状卡片上的字」，看能不能立。

方法：对每个有文字的形状，沿 z 序往回找**被它盖住且面积大于它**的纯色填充形状，
用那个填充色当背景，算 WCAG 对比度。

这是 DC-09c 的姊妹判据（DC-09c 只管图片背景）。

先测人类稿会不会误报——人类大量用半透明色卡与艺术字，
如果人类稿也一堆 <4.5，这条只能做 warn 或干脆不立。
"""
from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

DECKS = [
    (r"C:\Users\Administrator\Desktop\cache\明天汇报PPT.pptx", "明天汇报", "human"),
    (r"C:\0.PPT标杆库\副本理论现实知行(1).pptx", "标杆A", "human"),
    (r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx", "标杆B", "human"),
    (r"C:\0.Computer\ppt-helper\work45_3.8标题验证\out\deck.pptx", "3.8成品", "ai"),
    (r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx", "AI-work41", "ai"),
    (r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx", "AI-work38", "ai"),
]

MIN_RATIO = 4.5


def walk(shapes):
    for s in shapes:
        try:
            if s.shape_type == 6:
                yield from walk(s.shapes)
                continue
        except Exception:
            pass
        yield s


def lum(rgb):
    def f(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ratio(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def solid_fill(sh):
    """纯色填充返回 (r,g,b)，否则 None。渐变/图片/无填充都返回 None。"""
    try:
        if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
            return None
        f = sh.fill
        if f.type is None or int(f.type) != 1:     # 1 = MSO_FILL.SOLID
            return None
        c = f.fore_color
        if c.type is None or c.rgb is None:
            return None
        rgb = c.rgb
        return (int(rgb[0]), int(rgb[1]), int(rgb[2]))
    except Exception:
        return None


def run_color(sh):
    for para in sh.text_frame.paragraphs:
        for r in para.runs:
            if not r.text.strip():
                continue
            try:
                if r.font.color and r.font.color.rgb is not None:
                    rgb = r.font.color.rgb
                    return (int(rgb[0]), int(rgb[1]), int(rgb[2]))
            except Exception:
                continue
    return None


def overlaps_center(a, b) -> bool:
    try:
        ax, ay = (a.left or 0) + (a.width or 0) / 2, (a.top or 0) + (a.height or 0) / 2
        x0, y0 = b.left or 0, b.top or 0
        x1, y1 = x0 + (b.width or 0), y0 + (b.height or 0)
        return x0 <= ax <= x1 and y0 <= ay <= y1
    except Exception:
        return False


def analyze(path: Path) -> dict:
    prs = Presentation(str(path))
    bad = []
    checked = 0
    for i, slide in enumerate(prs.slides, 1):
        shapes = [s for s in walk(slide.shapes)]
        for si, sh in enumerate(shapes):
            if not getattr(sh, "has_text_frame", False):
                continue
            text = sh.text_frame.text.strip()
            if not text:
                continue
            color = run_color(sh)
            if color is None:
                continue
            # 往回找被它盖住的纯色填充（z 序在它之前）
            bg = None
            for back in reversed(shapes[:si]):
                if back is sh:
                    continue
                c = solid_fill(back)
                if c and overlaps_center(sh, back):
                    bg = c
                    break
            if bg is None:
                bg = (255, 255, 255)
            r = ratio(color, bg)
            checked += 1
            if r < MIN_RATIO:
                bad.append((i, round(r, 2), text.replace("\n", " / ")[:24], color, bg))
    return {"checked": checked, "bad": bad}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    summary = []
    for p, label, kind in DECKS:
        path = Path(p)
        if not path.is_file():
            print(f"!! 缺 {path}")
            continue
        rec = analyze(path)
        summary.append((label, kind, rec))
        n_bad = len(rec["bad"])
        pct = n_bad / max(rec["checked"], 1) * 100
        print("=" * 82)
        print(f"{label}（{kind}）检查 {rec['checked']} 处文字，低于 {MIN_RATIO}:1 的 {n_bad} 处（{pct:.1f}%）")
        for page, r, text, color, bg in rec["bad"][:6]:
            print(f"  P{page:02d} {r:>5}:1  字{color} 底{bg}  「{text}」")

    print("\n" + "=" * 82)
    print(f"{'语料':<14}{'类':>5}{'检查':>7}{'低对比':>8}{'占比':>8}")
    print("-" * 46)
    for label, kind, rec in summary:
        n = len(rec["bad"])
        print(f"{label:<14}{kind:>5}{rec['checked']:>7}{n:>8}{n/max(rec['checked'],1)*100:>7.1f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())