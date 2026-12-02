#!/usr/bin/env python3
"""ai_smell —— 把「AI 味取证清单」里可量化的条目做成机器测量。

覆盖 14 条（编号对应 new/去AI味-取证清单.md）：
    AI-01 等距三卡   AI-02 卡片化     AI-03 顶部/底部整宽条   AI-05 骨架相似度
    AI-06 空占位虚框 AI-07 装饰箭头   AI-08 渐变滥用          AI-09 阴影滥用
    AI-12 跨色相     AI-13 色相簇过多 AI-15 纯色饱和          AI-18 标题字体不统一
    AI-20 字号级数   AI-23 同图重复

设计原则：
- **只报能指出页码和数字的**，不输出"感觉像 AI"这种结论；
- 阈值来自清单里的实测基准（她 22 页：形状/页 ~12、主色相一致度 95%、色相簇 2、
  骨架相似度 0.158、装饰箭头 0、空占位 0）；
- 输出"命中条目 + 证据"，命中条数就是可比较的分数（不做假 0~100 分）。

用法：
    python ai_smell.py report  <deck.pptx>          # 单本体检
    python ai_smell.py compare <a.pptx> <b.pptx> …  # 多本对照（验证清单分得开）
    python ai_smell.py rules                        # 打印阈值与依据
"""

from __future__ import annotations

import argparse
import colorsys
import hashlib
import json
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Emu

# ---------------------------------------------------------------- 阈值
# 依据见 new/去AI味-取证清单.md（她 = 范本 B，22 页）
RULES = {
    "AI-01": {"name": "等距三卡", "hit": "同页 ≥3 个同尺寸等距卡片", "basis": "她 22 页无三卡并排"},
    "AI-02": {"name": "卡片化", "threshold": 1.5, "unit": "填充形状/文本块", "basis": "她用一整块大卡"},
    "AI-03": {"name": "顶部/底部整宽条", "hit": "整宽色块出现在顶部或底部", "basis": "她靠边距与细线分区"},
    "AI-05": {"name": "骨架相似度", "threshold": 0.35, "unit": "相邻页 Jaccard 均值", "basis": "她 0.158"},
    "AI-06": {"name": "空占位虚框", "threshold": 0, "unit": "无字虚线框", "basis": "她 0 个"},
    "AI-07": {"name": "装饰箭头", "threshold": 0, "unit": "箭头形状", "basis": "她 22 页 0 个"},
    "AI-08": {"name": "渐变滥用", "threshold": 3, "unit": "渐变形状/页", "basis": "她只用于标题字"},
    "AI-09": {"name": "阴影滥用", "threshold": 2, "unit": "带阴影形状/页", "basis": "她只给标题外阴影"},
    "AI-12": {"name": "跨色相", "threshold": 0.90, "unit": "全篇主色相一致度", "basis": "她 95%，A 45%"},
    "AI-13": {"name": "色相簇过多", "threshold": 3, "unit": "每页色相簇中位", "basis": "她 2"},
    "AI-15": {"name": "纯色饱和", "threshold": 0.85, "unit": "强彩饱和度中位", "basis": "她 62%"},
    "AI-18": {"name": "标题字体不统一", "threshold": 1, "unit": "≥24pt 字体种类", "basis": "全篇标题只用 1 种"},
    "AI-20": {"name": "字号级数过多", "threshold": 4, "unit": "每页不同字号数", "basis": "内容 ≤3 级 + 页脚"},
    "AI-23": {"name": "同图重复", "threshold": 2, "unit": "同一张图出现的页数", "basis": "重复即凑数"},
}

ARROW_HINT = ("ARROW", "箭头", "CHEVRON")
FILL_TYPES_FILLED = ("SOLID", "GRADIENT", "PATTERN", "PICTURE")


# ---------------------------------------------------------------- 数据

@dataclass
class DeckMetrics:
    path: str
    slides: int = 0
    shapes_per_slide: float = 0.0
    text_blocks_per_slide: float = 0.0
    fill_to_text_ratio: float = 0.0
    hue_consistency: float = 0.0
    hue_clusters_median: float = 0.0
    saturation_median: float = 0.0
    skeleton_jaccard: float = 0.0
    font_sizes_median: float = 0.0
    title_fonts: list[str] = field(default_factory=list)
    images: int = 0
    hits: dict[str, list[str]] = field(default_factory=dict)

    def add_hit(self, code: str, evidence: str) -> None:
        self.hits.setdefault(code, []).append(evidence)


# ---------------------------------------------------------------- 工具

def emu_to_ratio(value, total) -> float:
    return float(Emu(value).inches) / float(Emu(total).inches) if total else 0.0


def shape_fill_type(shape) -> str:
    try:
        fill = shape.fill
        return str(fill.type).split(".")[-1].upper() if fill.type is not None else "NONE"
    except Exception:  # noqa: BLE001 - 组合形状等取不到
        return "NONE"


def shape_rgb(shape):
    """取填充色；主题色/继承色返回 None。"""
    try:
        fill = shape.fill
        if fill.type is None:
            return None
        rgb = fill.fore_color.rgb
        return (rgb[0], rgb[1], rgb[2])
    except Exception:  # noqa: BLE001
        return None


def has_shadow(shape) -> bool:
    try:
        return "outerShdw" in shape._element.xml or "innerShdw" in shape._element.xml
    except Exception:  # noqa: BLE001
        return False


def is_arrow(shape) -> bool:
    """只认自动图形里的箭头/CHEVRON；图片、组合、装饰带不算。"""
    try:
        auto = str(shape.auto_shape_type).upper()
    except Exception:  # noqa: BLE001 - 不是自动图形
        return False
    return any(hint in auto for hint in ARROW_HINT)


def is_dashed(shape) -> bool:
    try:
        return shape.line.dash_style is not None
    except Exception:  # noqa: BLE001
        return False


def hue_of(rgb) -> float:
    r, g, b = (c / 255 for c in rgb)
    h, _l, _s = colorsys.rgb_to_hls(r, g, b)
    return h * 360


def hls_of(rgb) -> tuple[float, float, float]:
    r, g, b = (c / 255 for c in rgb)
    return colorsys.rgb_to_hls(r, g, b)


def text_of(shape) -> str:
    try:
        return shape.text_frame.text.strip() if shape.has_text_frame else ""
    except Exception:  # noqa: BLE001
        return ""


def footer_texts(slide) -> set[int]:
    """把所有文本框按字号分档，用来判断"标题字号"。"""
    sizes: list[float] = []
    for shape in slide.shapes:
        if not shape.has_text_frame:
            continue
        for paragraph in shape.text_frame.paragraphs:
            for run in paragraph.runs:
                if run.font.size:
                    sizes.append(run.font.size.pt)
    return set(sizes)


# ---------------------------------------------------------------- 分析

def analyze(path: Path) -> DeckMetrics:
    prs = Presentation(str(path))
    metric = DeckMetrics(path=str(path))
    width, height = prs.slide_width, prs.slide_height
    metric.slides = len(prs.slides)

    shapes_total = 0
    text_total = 0
    hues: list[float] = []
    sats: list[float] = []
    hue_clusters_per_slide: list[int] = []
    font_sizes_per_slide: list[int] = []
    title_fonts: set[str] = set()
    image_hashes: dict[str, set[int]] = {}
    skeletons: list[set[tuple[int, int]]] = []
    gradient_pages: dict[int, int] = {}
    shadow_pages: dict[int, int] = {}
    arrow_pages: list[int] = []
    placeholder_pages: list[int] = []
    widebar_pages: list[int] = []
    threecard_pages: list[int] = []

    for page_index, slide in enumerate(prs.slides, start=1):
        shapes = list(slide.shapes)
        shapes_total += len(shapes)
        text_blocks = sum(1 for s in shapes if text_of(s))
        text_total += 1 if text_blocks else 0

        cells: set[tuple[int, int]] = set()
        slide_hues: list[float] = []
        fills = 0
        gradients = 0
        shadows = 0
        sizes: set[float] = set()
        row_shapes: list[tuple[float, float, float]] = []
        page_largest_font: dict = {"size": -1, "font": "", "done": False}

        for shape in shapes:
            # 骨架指纹：按画布 5% 分桶
            if width and height:
                cx = int(emu_to_ratio(shape.left + shape.width / 2, width) * 20)
                cy = int(emu_to_ratio(shape.top + shape.height / 2, height) * 20)
                cells.add((cx, cy))

            fill_type = shape_fill_type(shape)
            if fill_type in FILL_TYPES_FILLED:
                fills += 1
            rgb = shape_rgb(shape)
            if rgb:
                slide_hues.append(hue_of(rgb))
                hue, _light, sat = hls_of(rgb)
                if sat >= 0.35:
                    sats.append(sat)

            if fill_type == "GRADIENT":
                gradients += 1
            if has_shadow(shape) and not text_of(shape):
                shadows += 1
            if is_arrow(shape):
                if page_index not in arrow_pages:
                    arrow_pages.append(page_index)
            if (not text_of(shape) and is_dashed(shape) and fill_type == "NONE"
                    and width and height):
                is_rect = "RECTANGLE" in str(getattr(shape, "auto_shape_type", "")).upper()
                area_ratio = (shape.width * shape.height) / (width * height)
                if is_rect and area_ratio >= 0.03 and page_index not in placeholder_pages:
                    placeholder_pages.append(page_index)

            # 整宽条：纯色填充的扁条（>80% 宽、<22% 高），在顶部或底部；满版图不算
            if width and height and fill_type == "SOLID":
                if shape.width / width > 0.8 and shape.height / height < 0.22:
                    top_ratio = shape.top / height
                    if top_ratio < 0.25 or top_ratio + shape.height / height > 0.75:
                        if page_index not in widebar_pages:
                            widebar_pages.append(page_index)

            # 三卡：记录候选行形状（有填充 + 无文字或少字 + 近方形宽高）
            if fill_type in FILL_TYPES_FILLED and width:
                w_ratio = shape.width / width
                if 0.12 <= w_ratio <= 0.40:
                    row_shapes.append((round(shape.top / height, 2) if height else 0,
                                       round(w_ratio, 3),
                                       round(shape.height / height, 3) if height else 0))

            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if run.font.size:
                            sizes.add(round(run.font.size.pt, 1))
                            if (run.font.size and run.font.name
                                    and not page_largest_font.get("done")
                                    and run.font.size.pt >= page_largest_font.get("size", -1)):
                                page_largest_font.update(size=run.font.size.pt, font=run.font.name,
                                                         done=False)

            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    digest = hashlib.sha1(shape.image.blob).hexdigest()[:12]
                except Exception:  # noqa: BLE001
                    continue
                if width and height:
                    area_ratio = (shape.width * shape.height) / (width * height)
                    if area_ratio <= 0.8 and area_ratio >= 0.02:
                        image_hashes.setdefault(digest, set()).add(page_index)
                metric.images += 1

        # 每页色相簇：按 30° 分桶，取占比 ≥15% 的桶数
        if slide_hues:
            buckets: dict[int, int] = {}
            for hue in slide_hues:
                buckets[int(hue // 30)] = buckets.get(int(hue // 30), 0) + 1
            total = len(slide_hues)
            hue_clusters_per_slide.append(sum(1 for c in buckets.values() if c / total >= 0.15))
        if sizes:
            font_sizes_per_slide.append(len(sizes))
        if page_largest_font.get("font"):
            title_fonts.add(page_largest_font["font"])
        skeletons.append(cells)
        gradient_pages[page_index] = gradients
        shadow_pages[page_index] = shadows

        # 三卡检测：同一 top（±0.03）且宽度接近（±10%）的 ≥3 个
        if len(row_shapes) >= 3:
            buckets: dict[float, list[tuple[float, float]]] = {}
            for top, w_ratio, _h in row_shapes:
                buckets.setdefault(round(top, 1), []).append((w_ratio, top))
            for _top, items in buckets.items():
                if len(items) >= 3:
                    widths = [i[0] for i in items]
                    if max(widths) - min(widths) <= 0.02:
                        threecard_pages.append(page_index)
                        break

    metric.shapes_per_slide = round(shapes_total / max(metric.slides, 1), 1)
    metric.text_blocks_per_slide = round(text_total / max(metric.slides, 1), 1)
    # 重新统计填充形状数（上面的循环里没累计，这里补一次轻量统计）
    filled = 0
    text_shapes = 0
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape_fill_type(shape) in FILL_TYPES_FILLED:
                filled += 1
            if text_of(shape):
                text_shapes += 1
    metric.fill_to_text_ratio = round(filled / max(text_shapes, 1), 2)

    # 全篇主色相一致度：落在众数 30° 桶 ±1 桶内的比例
    all_hues: list[float] = []
    for slide in prs.slides:
        for shape in slide.shapes:
            rgb = shape_rgb(shape)
            if rgb:
                all_hues.append(hue_of(rgb))
    if all_hues:
        buckets: dict[int, int] = {}
        for hue in all_hues:
            buckets[int(hue // 30)] = buckets.get(int(hue // 30), 0) + 1
        best = max(buckets, key=lambda k: buckets[k])
        near = sum(count for bucket, count in buckets.items() if abs(bucket - best) <= 1)
        metric.hue_consistency = round(near / len(all_hues), 3)
    if hue_clusters_per_slide:
        metric.hue_clusters_median = statistics.median(hue_clusters_per_slide)
    if sats:
        metric.saturation_median = round(statistics.median(sats) * 100, 1)
    if font_sizes_per_slide:
        metric.font_sizes_median = statistics.median(font_sizes_per_slide)
    metric.title_fonts = sorted(title_fonts)

    # 骨架相似度：相邻页 Jaccard 均值
    if len(skeletons) > 1:
        scores = []
        for a, b in zip(skeletons, skeletons[1:]):
            union = a | b
            scores.append(len(a & b) / len(union) if union else 0.0)
        metric.skeleton_jaccard = round(sum(scores) / len(scores), 3)

    # ---- 判定
    if threecard_pages:
        metric.add_hit("AI-01", f"第 {', '.join(map(str, threecard_pages[:8]))} 页出现等距三卡")
    if metric.fill_to_text_ratio > RULES["AI-02"]["threshold"]:
        metric.add_hit("AI-02", f"填充形状/文本块 = {metric.fill_to_text_ratio} > {RULES['AI-02']['threshold']}")
    if widebar_pages:
        metric.add_hit("AI-03", f"第 {', '.join(map(str, widebar_pages[:8]))} 页有整宽色块在顶部/底部")
    if metric.skeleton_jaccard > RULES["AI-05"]["threshold"]:
        metric.add_hit("AI-05", f"相邻页骨架均值 {metric.skeleton_jaccard} > {RULES['AI-05']['threshold']}")
    if placeholder_pages:
        metric.add_hit("AI-06", f"第 {', '.join(map(str, placeholder_pages[:8]))} 页有空占位虚框")
    if arrow_pages:
        metric.add_hit("AI-07", f"第 {', '.join(map(str, arrow_pages[:8]))} 页有箭头形状")
    over_gradient = [p for p, n in gradient_pages.items() if n > RULES["AI-08"]["threshold"]]
    if over_gradient:
        metric.add_hit("AI-08", f"第 {', '.join(map(str, over_gradient[:8]))} 页渐变超过 {RULES['AI-08']['threshold']} 处")
    over_shadow = [p for p, n in shadow_pages.items() if n > RULES["AI-09"]["threshold"]]
    if over_shadow:
        metric.add_hit("AI-09", f"第 {', '.join(map(str, over_shadow[:8]))} 页阴影超过 {RULES['AI-09']['threshold']} 处")
    if all_hues and metric.hue_consistency < RULES["AI-12"]["threshold"]:
        metric.add_hit("AI-12", f"主色相一致度 {metric.hue_consistency:.0%} < {RULES['AI-12']['threshold']:.0%}")
    # AI-13/AI-15（色相簇数、强彩饱和度）需要渲染像素才能量准，这里只打印参考值，不判定

    if len(metric.title_fonts) > RULES["AI-18"]["threshold"]:
        metric.add_hit("AI-18", f"≥24pt 用了 {len(metric.title_fonts)} 种字体：{', '.join(metric.title_fonts[:4])}")
    if metric.font_sizes_median > RULES["AI-20"]["threshold"]:
        metric.add_hit("AI-20", f"每页字号级数中位 {metric.font_sizes_median} > {RULES['AI-20']['threshold']}")
    repeated = {h: pages for h, pages in image_hashes.items() if len(pages) > RULES["AI-23"]["threshold"]}
    if repeated:
        detail = "; ".join(f"{h}({len(p)} 页)" for h, p in list(repeated.items())[:3])
        metric.add_hit("AI-23", f"同一张图重复：{detail}")
    return metric


# ---------------------------------------------------------------- 输出

def print_report(metric: DeckMetrics) -> None:
    print("=" * 78)
    print(Path(metric.path).name)
    print("=" * 78)
    print(f"页数 {metric.slides}   形状/页 {metric.shapes_per_slide}   有字形状/页 {metric.text_blocks_per_slide}"
          f"   图片 {metric.images} 张")
    print(f"主色相一致度 {metric.hue_consistency:.0%}   色相簇/页中位 {metric.hue_clusters_median}"
          f"   强彩饱和度中位 {metric.saturation_median}%")
    print(f"骨架相似度均值 {metric.skeleton_jaccard}   字号级数中位 {metric.font_sizes_median}"
          f"   标题字体 {len(metric.title_fonts)} 种")
    print("-" * 78)
    if metric.hits:
        print(f"命中 {len(metric.hits)} 条 AI 味条目：")
        for code in sorted(metric.hits):
            for evidence in metric.hits[code]:
                print(f"  ✗ {code} {RULES[code]['name']}：{evidence}")
    else:
        print("未命中任何可机检条目")
    print()


def cmd_report(args: argparse.Namespace) -> int:
    path = Path(args.deck)
    if not path.is_file():
        print(f"✗ 找不到文件：{path}", file=sys.stderr)
        return 2
    metric = analyze(path)
    if args.json:
        print(json.dumps({"path": metric.path, "hits": metric.hits,
                          "metrics": {k: v for k, v in metric.__dict__.items()
                                      if k not in {"hits", "path"}}},
                         ensure_ascii=False, indent=2))
    else:
        print_report(metric)
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    metrics: list[DeckMetrics] = []
    for item in args.decks:
        path = Path(item)
        if not path.is_file():
            print(f"✗ 跳过（不存在）：{path}", file=sys.stderr)
            continue
        try:
            metrics.append(analyze(path))
        except Exception as exc:  # noqa: BLE001
            print(f"✗ 解析失败 {path.name}：{exc}", file=sys.stderr)
    if not metrics:
        return 2
    for metric in metrics:
        print_report(metric)
    print("=" * 78)
    print("对照表（命中条数越少越不像 AI）")
    print("=" * 78)
    header = f"{'文件':<34}{'页数':>4}{'形状/页':>8}{'一致度':>7}{'簇':>4}{'饱和':>6}{'骨架':>7}{'命中':>5}"
    print(header)
    print("-" * 78)
    for m in metrics:
        name = Path(m.path).name[:32]
        print(f"{name:<34}{m.slides:>4}{m.shapes_per_slide:>8}{m.hue_consistency:>7.0%}"
              f"{m.hue_clusters_median:>4}{m.saturation_median:>6}{m.skeleton_jaccard:>7}{len(m.hits):>5}")
    print()
    all_codes = sorted({c for m in metrics for c in m.hits})
    print(f"{'条目':<8}" + "".join(f"{Path(m.path).name[:10]:<12}" for m in metrics))
    for code in all_codes:
        row = f"{code:<8}"
        for m in metrics:
            row += f"{('✗' if code in m.hits else '·'):<12}"
        print(row)
    return 0


def cmd_rules(args: argparse.Namespace) -> int:
    print("阈值与依据（她 = 范本 B，22 页）\n")
    for code, item in RULES.items():
        basis = item.get("basis", "")
        if "threshold" in item:
            print(f"  {code} {item['name']:<14} 阈值 {item['threshold']}（{item['unit']}）  {basis}")
        else:
            print(f"  {code} {item['name']:<14} {item['hit']}  {basis}")
    return 0


# ---------------------------------------------------------------- 像素通道
# 这条通道才是本项目验证过的判据：A/B/C 三方的差异全在像素指标上
# （留白率、彩色/强彩面积、强彩饱和度、色相簇数、全篇主色相一致度）。
BASELINE = {
    "A（被否掉）": {"blank": 83.1, "color": 13.8, "strong": 7.3, "sat": 64, "clusters": 4, "consistency": 45},
    "B（标杆）":   {"blank": 54.6, "color": 27.2, "strong": 20.1, "sat": 62, "clusters": 2, "consistency": 95},
    "C（普通）":   {"blank": 46.6, "color": 26.6, "strong": 19.8, "sat": 69, "clusters": 2, "consistency": 76},
}

PIXEL_RULES = {
    "blank_pct":   {"range": (40, 75), "name": "留白率", "basis": "她 54.6%；A 83.1% 太空、C 46.6% 太满"},
    "color_pct":   {"range": (15, 40), "name": "彩色面积", "basis": "她 27.2%"},
    "strong_pct":  {"range": (10, 30), "name": "强彩面积", "basis": "她 20.1%；AI 常见 <10% 或 >30%"},
    "sat_median":  {"range": (45, 80), "name": "强彩饱和度", "basis": "她 62"},
    "clusters":    {"range": (1, 3), "name": "色相簇数/页中位", "basis": "她 2"},
    "consistency": {"range": (90, 100), "name": "全篇主色相一致度", "basis": "她 95%，A 45%"},
}


def _page_metrics(path: Path):
    import numpy as np
    from PIL import Image

    with Image.open(path) as img:
        img = img.convert("RGB")
        img.thumbnail((900, 900))
        arr = np.asarray(img, dtype=np.float32) / 255.0
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    vmax, vmin = arr.max(axis=2), arr.min(axis=2)
    delta = vmax - vmin
    sat = np.where(vmax > 0, delta / np.maximum(vmax, 1e-6), 0.0)
    # 色相（HSV 标准公式）
    hue = np.zeros_like(vmax)
    safe = delta > 1e-6
    idx = safe & (vmax == r)
    hue[idx] = ((g - b)[idx] / delta[idx]) % 6
    idx = safe & (vmax == g)
    hue[idx] = ((b - r)[idx] / delta[idx]) + 2
    idx = safe & (vmax == b)
    hue[idx] = ((r - g)[idx] / delta[idx]) + 4
    hue *= 60.0

    total = arr.shape[0] * arr.shape[1]
    blank = ((vmax > 0.94) & (sat < 0.08)).sum() / total
    colored = ((sat >= 0.14) & (vmax > 0.12)).sum() / total
    strong_mask = sat >= 0.35
    strong = strong_mask.sum() / total
    strong_sat = float(np.median(sat[strong_mask])) if strong_mask.any() else 0.0
    strong_hue = hue[strong_mask]

    clusters = 0
    if strong_hue.size:
        bins = np.floor(strong_hue / 30).astype(int)
        counts = np.bincount(bins, minlength=12)
        clusters = int((counts / strong_hue.size >= 0.08).sum())
    return {
        "blank_pct": round(blank * 100, 1),
        "color_pct": round(colored * 100, 1),
        "strong_pct": round(strong * 100, 1),
        "sat_median": round(strong_sat * 100, 1),
        "clusters": clusters,
        "strong_hue": strong_hue,
    }


def analyze_pixels(folder: Path, pattern: str = "*.png"):
    import numpy as np

    files = sorted(p for p in folder.glob(pattern) if p.is_file())
    if not files:
        raise SystemExit(f"目录里没有匹配 {pattern} 的图片：{folder}")
    pages = []
    page_dominant: list[int] = []
    for file in files:
        metrics = _page_metrics(file)
        hue = metrics.pop("strong_hue")
        if hue.size:
            bins = np.floor(hue / 30).astype(int)
            page_dominant.append(int(np.bincount(bins, minlength=12).argmax()))
        metrics["file"] = file.name
        pages.append(metrics)
    # 口径与文档一致：先算"每页主色相"，再看全篇有多少页落在同一个色相（±30°）
    consistency = 0.0
    if page_dominant:
        counts = np.bincount(np.array(page_dominant), minlength=12)
        best = int(counts.argmax())
        near = sum(1 for bucket in page_dominant if abs(bucket - best) <= 1)
        consistency = round(near / len(page_dominant) * 100, 1)
    deck = {
        "pages": len(pages),
        "blank_pct": round(float(np.median([p["blank_pct"] for p in pages])), 1),
        "color_pct": round(float(np.median([p["color_pct"] for p in pages])), 1),
        "strong_pct": round(float(np.median([p["strong_pct"] for p in pages])), 1),
        "sat_median": round(float(np.median([p["sat_median"] for p in pages])), 1),
        "clusters": int(np.median([p["clusters"] for p in pages])),
        "consistency": consistency,
    }
    return deck, pages


def cmd_pixels(args: argparse.Namespace) -> int:
    folder = Path(args.dir)
    if not folder.is_dir():
        print(f"✗ 目录不存在：{folder}", file=sys.stderr)
        return 2
    deck, pages = analyze_pixels(folder, args.pattern)
    print("=" * 78)
    print(f"{folder}（{deck['pages']} 页，像素通道）")
    print("=" * 78)
    print("实测（中位）：")
    for key, rule in PIXEL_RULES.items():
        value = deck[key]
        low, high = rule["range"]
        ok = low <= value <= high
        print(f"  {'✓' if ok else '✗'} {rule['name']:<14} {value:>7}  （应在 {low}~{high}）{rule['basis']}")
    print()
    print("与三方基线对照：")
    print(f"  {'稿子':<12}{'留白':>7}{'彩色':>7}{'强彩':>7}{'饱和':>6}{'簇':>4}{'一致度':>7}")
    print(f"  {'本稿实测':<12}{deck['blank_pct']:>7}{deck['color_pct']:>7}{deck['strong_pct']:>7}"
          f"{deck['sat_median']:>6}{deck['clusters']:>4}{deck['consistency']:>7}")
    for name, base in BASELINE.items():
        print(f"  {name:<12}{base['blank']:>7}{base['color']:>7}{base['strong']:>7}"
              f"{base['sat']:>6}{base['clusters']:>4}{base['consistency']:>7}")
    hits = [rule["name"] for key, rule in PIXEL_RULES.items()
            if not (rule["range"][0] <= deck[key] <= rule["range"][1])]
    print()
    print(f"像素通道命中 {len(hits)} 项：" + ("、".join(hits) if hits else "无"))
    if args.pages:
        print()
        for page in pages:
            print(f"  {page['file']:<18} 留白 {page['blank_pct']:>5} 彩色 {page['color_pct']:>5} "
                  f"强彩 {page['strong_pct']:>5} 饱和 {page['sat_median']:>5} 簇 {page['clusters']}")
    return 0 if not hits else 3


def cmd_pixels_register(args):
    return cmd_pixels(args)


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="AI 味取证：可量化的条目")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("report", help="单本体检")
    p.add_argument("deck")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("compare", help="多本对照")
    p.add_argument("decks", nargs="+")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("rules", help="打印阈值与依据")
    p.set_defaults(func=cmd_rules)

    p = sub.add_parser("pixels", help="像素通道：对已渲染的页面图算留白/彩色/强彩/饱和度/一致度")
    p.add_argument("dir")
    p.add_argument("--pattern", default="*.png")
    p.add_argument("--pages", action="store_true", help="逐页打印")
    p.set_defaults(func=cmd_pixels)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
