#!/usr/bin/env python3
"""模板保真检查（DC-18）：成稿有没有用整版照片把模板的设计盖掉。

来由（2026-11-27 用户判词）："从这个新规则的成品就可以看出来，把模板改废了。"
对照渲染证实：模板封面是"红绸+华表+天安门+金印"，我们的封面整页换成了丹霞照片；
章节页同样。根因是我们自己的 `background_full` 配方 + A4 配图底线**要求**封面/章节
必须有满版实拍 —— 规则逼着把模板最贵的资产盖掉了。

判据（粗但有效）：
  模板该页"没有"整版大图（最大图 < 60% 版面），而成稿该页被一张 ≥85% 的图铺满
  → 判「用照片覆盖了模板设计」，需要显式声明（--allow 页码）才放过。

用法：
    python tplfidelity.py <成品.pptx> --template <模板.pptx> [--allow 1,3]
退出码：0 无覆盖 / 2 有覆盖（未声明）/ 3 缺文件
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def big_image_ratio(deck: Path) -> dict[int, float]:
    """每页"最大单张图占版面比例"（只算图片形状 / 图片填充）。"""
    from pptx import Presentation
    from pptx.enum.dml import MSO_FILL
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    prs = Presentation(str(deck))
    W, H = prs.slide_width or 1, prs.slide_height or 1
    total = float(W * H)
    out: dict[int, float] = {}

    def walk(shapes):
        for sh in shapes:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                yield from walk(sh.shapes)
            else:
                yield sh

    for i, slide in enumerate(prs.slides, 1):
        best = 0.0
        for sh in walk(slide.shapes):
            if not sh.width or not sh.height:
                continue
            try:
                is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE or sh.fill.type == MSO_FILL.PICTURE
            except Exception:  # noqa: BLE001
                is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE
            if is_pic:
                best = max(best, (sh.width * sh.height) / total)
        out[i] = best
    return out


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="DC-18：模板设计有没有被整版照片覆盖")
    ap.add_argument("deck")
    ap.add_argument("--template", required=True)
    ap.add_argument("--allow", default="", help="允许覆盖的页码，逗号分隔（已声明重设计）")
    a = ap.parse_args(argv)

    deck, tpl = Path(a.deck), Path(a.template)
    if not deck.is_file() or not tpl.is_file():
        print("缺文件", file=sys.stderr)
        return 3
    allowed = {int(x) for x in a.allow.split(",") if x.strip().isdigit()}

    tpl_ratio = big_image_ratio(tpl)
    deck_ratio = big_image_ratio(deck)

    # 模板里"有设计"（没有整版大图）的页，按比例换算到成稿页码（成稿页通常取自模板某页，
    # 这里用"成稿页 i ↔ 模板页 i"的粗对齐；页数不同就按序号取最近的）
    tpl_pages = sorted(tpl_ratio)
    flags = []
    for i, ratio in sorted(deck_ratio.items()):
        if ratio < 0.85:
            continue
        if i in allowed:
            continue
        # 找模板对应页：优先同序号，否则按比例映射
        src = i if i in tpl_ratio else tpl_pages[min(len(tpl_pages) - 1, round((i - 1) / max(1, len(deck_ratio)) * (len(tpl_pages) - 1)))]
        if tpl_ratio.get(src, 0.0) < 0.60:
            flags.append((i, src, tpl_ratio.get(src, 0.0), ratio))

    print(f"《{deck.name}》")
    if not flags:
        print("判定：✓ 没有用整版照片覆盖模板设计的页")
        return 0
    print(f"判定：✗ {len(flags)} 页把模板设计整版盖掉了：")
    for i, src, tr, dr in flags:
        print(f"  · 成稿 P{i:02d}：模板对应页 P{src:02d} 最大图 {tr:.0%}，"
              f"成稿被 {dr:.0%} 的图铺满 → 华表/天安门/红绸这类设计资产被盖")
    print("")
    print("改法：这类页默认**保持模板原设计**；确实要换整版实拍，必须先声明（--allow 页码），")
    print("      并把模板的签名元素（徽记/华表/飘带）保留或重画。")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())