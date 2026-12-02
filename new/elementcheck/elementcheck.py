#!/usr/bin/env python3
"""elementcheck —— 查「偷懒式简化」：不是嫌你简约，是嫌你没做完。

**要分清的两件事**
    简约（允许）  一个强构件撑满：一张大图 / 一句大字 / 一张大表，其余留白
    简陋（打击）  既没有强构件，也没有多构件，靠"一块色 + 一堆文字块"凑合 ——
                  这正是模型图省事时的默认产物

**判据来自标杆实测**（B 的 22 页，前景构件排除背景与 <1.5% 噪点）：
    前景构件数中位 3（范围 1~9）
    视觉面积中位 61%（最低 26%）
    文字面积中位 21%（最高 61%）
    背景层 每页 2~4 层（她连纯文字页都有纸纹底）

**两条检查**
    EC-01 视觉承载不足：前景视觉面积 <25% 且 最大构件 <40%
                        且 不满足「有图 ≥20% 且文字 ≤45%」→ 简陋
    EC-02 内容页无底层：背景层 0 且 前景视觉面积 <40% → 平板（白底+文字）

用法：
    python elementcheck.py check <deck.pptx>
    python elementcheck.py stats <deck.pptx>     # 打印每页构件画像
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

HERE = Path(__file__).resolve().parent
# 标杆实测（B，22 页）：阈值以它为锚，标杆必须 0 命中
BENCH = {
    "components_median": 2.5,
    "visual_median": 0.60,
    "visual_min": 0.26,
    "text_median": 0.18,
    "bg_layers_median": 2,
}

# 判据（比标杆最低值略松，避免误伤）
MIN_VISUAL_SOLO = 0.40      # 单构件撑满
MIN_VISUAL_COMPOSITE = 0.25  # 多构件组合的最低视觉面积
MIN_PICTURE = 0.20           # 图文并置：图至少占多少
MAX_TEXT_WITH_PIC = 0.45     # 图文并置：文字最多占多少
FLAT_VISUAL = 0.40           # 无底层时，视觉面积要够这个数才不算"平板"


class ElementError(RuntimeError):
    """可预期失败"""


def fill_type(shape) -> str:
    try:
        return str(shape.fill.type).split(".")[-1].upper() if shape.fill.type is not None else "NONE"
    except Exception:  # noqa: BLE001
        return "NONE"


def kind_of(shape) -> str:
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE or fill_type(shape) == "PICTURE":
        return "picture"
    if shape.shape_type == MSO_SHAPE_TYPE.TABLE:
        return "table"
    if shape.has_text_frame and shape.text_frame.text.strip():
        return "text"
    if shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE:
        return "shape"
    return "other"


def scan(deck: Path) -> list[dict]:
    prs = Presentation(str(deck))
    width, height = prs.slide_width, prs.slide_height
    total = width * height
    pages = []
    for idx, slide in enumerate(prs.slides, 1):
        foreground: list[tuple[str, float]] = []
        bg_layers = 0
        bg_pictures = 0
        text_area = 0.0
        for shape in slide.shapes:
            area = ((shape.width or 0) * (shape.height or 0)) / total
            kind = kind_of(shape)
            if area >= 0.85:                      # 整页层（纸纹/照片/压色）
                bg_layers += 1
                if kind in ("picture", "shape"):
                    bg_pictures += 1
                continue
            if area < 0.015:                       # 装饰噪点
                continue
            if kind == "text":
                text_area += area
            else:
                foreground.append((kind, area))
        pages.append({
            "page": idx,
            "components": len(foreground),
            "visual": round(sum(a for _, a in foreground), 3),
            "largest": round(max((a for _, a in foreground), default=0.0), 3),
            "pictures": sum(1 for k, _ in foreground if k == "picture"),
            "picture_area": round(sum(a for k, a in foreground if k == "picture"), 3),
            "text_area": round(text_area, 3),
            "bg_layers": bg_layers,
            "bg_visual": bg_pictures > 0,
        })
    return pages


def is_cover_or_section(page: dict, index: int, count: int) -> bool:
    """封面/章节/致谢：允许用满版图，不按内容页标准要求。"""
    if index == 1 or index == count:
        return True
    return page["bg_visual"] and page["visual"] < 0.15 and page["text_area"] < 0.3


def check(deck: Path) -> list[dict]:
    pages = scan(deck)
    if not pages:
        raise ElementError("PPTX 里没有页面")
    findings: list[dict] = []
    for page in pages:
        is_frame = is_cover_or_section(page, page["page"], len(pages))
        rich = (page["visual"] >= MIN_VISUAL_SOLO
                or page["largest"] >= MIN_VISUAL_SOLO
                or (page["components"] >= 3 and page["visual"] >= MIN_VISUAL_COMPOSITE)
                or (page["picture_area"] >= MIN_PICTURE and page["text_area"] <= MAX_TEXT_WITH_PIC))
        if not is_frame and not rich:
            findings.append({
                "code": "EC-01", "page": page["page"], "level": "error",
                "message": f"视觉承载不足：构件 {page['components']} 个、视觉面积 {page['visual']:.0%}、"
                           f"最大构件 {page['largest']:.0%}、文字面积 {page['text_area']:.0%}",
                "fix": "给这页加一个真正的视觉构件（图/示意图形/大引文/标签块），别用文字块凑满",
            })
        if not is_frame and page["bg_layers"] == 0 and page["visual"] < FLAT_VISUAL:
            findings.append({
                "code": "EC-02", "page": page["page"], "level": "warn",
                "message": f"无底层：背景层 {page['bg_layers']} 层、视觉面积 {page['visual']:.0%}",
                "fix": "加底层处理（纸纹/浅色底/大图/色带），避免纯白底直接摆内容",
            })
    return findings


def cmd_check(args: argparse.Namespace) -> int:
    deck = Path(args.deck)
    if not deck.is_file():
        raise ElementError(f"找不到文件：{deck}")
    findings = check(deck)
    pages = scan(deck)
    med = lambda key: statistics.median(p[key] for p in pages)  # noqa: E731
    print(f"{deck.name}　{len(pages)} 页　"
          f"构件中位 {med('components')}（标杆 {BENCH['components_median']}）、"
          f"视觉面积中位 {med('visual'):.0%}（标杆 {BENCH['visual_median']:.0%}）、"
          f"文字面积中位 {med('text_area'):.0%}（标杆 {BENCH['text_median']:.0%}）")
    errors = [f for f in findings if f["level"] == "error"]
    warns = [f for f in findings if f["level"] == "warn"]
    for f in warnings_sorted(warns + errors):
        mark = "✗" if f["level"] == "error" else "·"
        # 格式对齐返工单解析：  ✗ [第03页] EC-01：…
        print(f"  {mark} [第{f['page']:02d}页] {f['code']}：{f['message']}")
        print(f"      → {f['fix']}")
    print(f"共 {len(findings)} 条（error {len(errors)} / 提示 {len(warns)}）；"
          f"阈值来自标杆实测，标杆必须 0 命中")
    return 2 if errors else 0


def warnings_sorted(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda f: (f["level"] != "error", f["page"]))


def cmd_stats(args: argparse.Namespace) -> int:
    for page in scan(Path(args.deck)):
        print(f"  P{page['page']:02d} 构件{page['components']:>2}(图{page['pictures']}) "
              f"视觉{page['visual']:5.0%} 最大{page['largest']:5.0%} "
              f"文字{page['text_area']:5.0%} 底层{page['bg_layers']:>2}层")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="查偷懒式简化（不是嫌简约）")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check", help="检查一份 pptx")
    p.add_argument("deck")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("stats", help="逐页构件画像")
    p.add_argument("deck")
    p.set_defaults(func=cmd_stats)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ElementError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
