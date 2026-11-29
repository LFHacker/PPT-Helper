# -*- coding: utf-8 -*-
"""
web_skeleton.py —— 逐页 HTML 骨架生成（网页版 Skill 的"模式一骨架"等价物）

背景（这次踩到的真问题）：
    网页版 Skill 只给了 AI「风格 DNA 汇总 + 逐页截图 + layout_spec.json」，
    却**没有要求逐页复刻源模板的版面结构**。结果是每份稿子都长成
    "红方块标题 + 一条红线 + 左要点 / 右卡片或图"——全片一个味道，
    与参考 PPT 的版式严重不符（用户原话："每次做出的 ppt 都是同一种味道"）。

    模式一之所以没这毛病：它的骨架是**用源模板原始幻灯片**生成的，版式天然 1:1。
    本模块把同样的思路补进模式二：从 layout_spec.json 生成
    `references/layout_skeleton.html` —— 源模板每一页的每个元素（色块/文本/图片/
    锁定素材）都按真实坐标换算到 1920×1080 的绝对定位骨架上，
    AI 必须**以它为起点逐页复刻**，只换文字与素材，不得重排结构。

设计要点：
    · 坐标换算：源画布（1280×720）→ 转换约定画布（1920×1080），比例 1.5；
    · 字号换算：pt → px 用同一比例（32pt → 48px），保证视觉密度与源页一致；
    · 组合（group）内部元素在解析产物里是退化几何（约 2×0.4 px），
      无法直接定位：这类元素按"放入同页最大组合框内、自上而下堆叠"处理，
      保证标题/副标题仍落在源页的主视觉区内；
    · 图片按 global_assets 映射成 `assets/images/*.png` 相对路径；
    · 动画按白名单映射（飞入→fly-in + 方向、擦除→wipe-in、缩放→zoom-in、
      淡入→fade-in），时长/延迟沿用源动画；
    · 变量与阈值一律来自 whitelist / design_principles，禁止在本模块另立规则。
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from ..web_converter import whitelist

# 源画布 → 目标画布（1920×1080）的换算比例
SCALE: float = 1.5
# 判定"退化几何"的阈值：解析产物里组合内元素会被压成约 2×0.4 px
DEGENERATE_MIN_PX: float = 6.0
# 组合框最小可用尺寸（小于此值不算可用的容器）
GROUP_MIN_PX: float = 60.0

# 源动画效果 → 白名单动画 class（方向另由 _DIRECTION_MAP 追加）
_EFFECT_MAP: Dict[str, str] = {
    "fly_in": "fly-in",
    "wipe_in": "wipe-in",
    "zoom_in": "zoom-in",
    "fade_in": "fade-in",
    "appear": "appear",
    "split_in": "split-in",
    "wheel": "wheel",
    "bounce_in": "bounce-in",
    "checkerboard_in": "checkerboard-in",
    "random_bars_in": "random-bars-in",
}
_DIRECTION_MAP: Dict[str, str] = {
    "from_bottom": "to-up",
    "from_top": "to-down",
    "from_left": "to-right",
    "from_right": "to-left",
    "vertical": "vertical",
    "horizontal": "horizontal",
}

_FONT_FALLBACK: str = '"Microsoft YaHei", "微软雅黑", Arial, sans-serif'


def _px(value: float) -> int:
    """源坐标 → 目标画布像素（四舍五入取整）。"""
    return int(round(float(value) * SCALE))


def _num(value: object, default: float = 0.0) -> float:
    """安全取数（解析产物里偶见 None）。"""
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _solid_color(style: Dict) -> Optional[str]:
    """取元素的纯色填充色；非纯色（none/background/渐变/无）返回 None。"""
    fill = (style or {}).get("fill") or {}
    if str(fill.get("type", "")).lower() != "solid":
        return None
    colors = fill.get("colors") or []
    if not colors:
        return None
    return str(colors[0])


def _css_color(value: Optional[str], default: str = "transparent") -> str:
    """把解析产物里的颜色值规范成 CSS 颜色。"""
    if not value:
        return default
    text = str(value).strip()
    if text.startswith("#") or text.startswith("rgb"):
        return text
    if text.lower() == "none":
        return default
    return text


def _animation_classes(effect: Optional[Dict], allow_animation: bool) -> str:
    """把源动画映射成白名单 class 串（不允许动画时返回空串）。"""
    if not allow_animation or not effect:
        return ""
    effect_key = str(effect.get("effect") or "").strip().lower()
    cls = _EFFECT_MAP.get(effect_key)
    if not cls:
        return ""
    parts = [cls]
    direction = _DIRECTION_MAP.get(str(effect.get("direction") or "").strip().lower())
    if direction:
        parts.append(direction)
    duration = effect.get("duration_ms")
    if isinstance(duration, (int, float)) and duration > 0:
        parts.append(f"animate-duration-[{int(duration)}]")
    delay = effect.get("delay_ms")
    if isinstance(delay, (int, float)) and delay > 0:
        parts.append(f"animate-delay-[{int(delay)}]")
    # 校验：映射结果必须落在白名单内，否则宁可不加动画（防止自造 class）
    for item in parts:
        if item in whitelist.ALLOWED_ANIMATION_CLASSES:
            continue
        if any(item.startswith(p) for p in whitelist.ANIMATION_PREFIXES):
            continue
        return ""
    return " ".join(parts)


def _group_boxes(elements: Sequence[Dict]) -> List[Tuple[float, float, float, float]]:
    """收集同页可用的组合容器框（按面积从大到小）。"""
    boxes = []
    for el in elements:
        if str(el.get("type")) != "group":
            continue
        geom = el.get("geom") or {}
        w, h = _num(geom.get("width")), _num(geom.get("height"))
        if w >= GROUP_MIN_PX and h >= GROUP_MIN_PX:
            boxes.append((_num(geom.get("x")), _num(geom.get("y")), w, h))
    return sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)


def _decorative(el: Dict) -> bool:
    """是否是可忽略的装饰碎片（无填充、无线条、无文本、无图片且几何退化）。"""
    geom = el.get("geom") or {}
    small = (_num(geom.get("width")) < DEGENERATE_MIN_PX
             or _num(geom.get("height")) < DEGENERATE_MIN_PX)
    if not small:
        return False
    style = el.get("style") or {}
    has_fill = _solid_color(style) is not None
    has_line = _num((style.get("line") or {}).get("width")) > 0
    has_text = bool(str(el.get("default_text") or "").strip())
    has_image = bool(el.get("image_ref"))
    return not (has_fill or has_line or has_text or has_image)


def _element_html(el: Dict, *, box: Optional[Tuple[float, float, float, float]],
                  anim_cls: str, index: int,
                  page_png: Optional[Path] = None,
                  src_w: float = 1280.0, src_h: float = 720.0,
                  palette: Sequence[str] = ()) -> Optional[str]:
    """
    生成单个元素的骨架 HTML（绝对定位 + 内联样式）。

    参数：
        el (Dict): 解析产物里的元素。
        box (Optional[Tuple]): 覆盖用的位置框（源坐标）；None 表示用元素自身几何。
        anim_cls (str): 已映射好的白名单动画 class 串。
        index (int): 元素序号（用于生成注释里的稳定 id）。
        page_png (Optional[Path]): 源页截图；用于给缺失文字色的槽位反推颜色。
        src_w (float): 源画布宽。
        src_h (float): 源画布高。
        palette (Sequence[str]): 模板主色板（采样色吸附用）。

    返回值：
        Optional[str]: HTML 片段；元素被判定为装饰碎片时返回 None。
    """
    if _decorative(el):
        return None
    geom = el.get("geom") or {}
    if box is not None:
        x, y, w, h = box
    else:
        x, y, w, h = (_num(geom.get("x")), _num(geom.get("y")),
                      _num(geom.get("width")), _num(geom.get("height")))
    if w < DEGENERATE_MIN_PX or h < DEGENERATE_MIN_PX:
        return None
    # 完全落在画布之外的元素（源模板里常见于"飞入"动画的起始位或废弃对象）
    # 在源页里本来就看不见，骨架里保留只会干扰 AI 判断版面，直接跳过。
    if x >= src_w or y >= src_h or x + w <= 0 or y + h <= 0:
        return None
    style = el.get("style") or {}
    el_type = str(el.get("type") or "")
    name = str(el.get("name") or el.get("id") or "")
    element_id = str(el.get("id") or f"el_{index}")
    cls_attr = f' class="{anim_cls}"' if anim_cls else ""
    pos = (f"position: absolute; left: {_px(x)}px; top: {_px(y)}px; "
           f"width: {_px(w)}px; height: {_px(h)}px;")

    # 图片元素：走 Skill 内的本地素材（相对路径）
    image_ref = el.get("image_ref")
    if image_ref:
        src = f"assets/images/image_{image_ref}.png"
        return (f'      <!-- {element_id} · {name} · 图片素材（可替换为同风格素材，'
                f'但位置与尺寸必须保持不变） -->\n'
                f'      <img{cls_attr} src="{src}" alt="{name}" '
                f'style="{pos} object-fit: cover;" />')

    font = style.get("font") or {}
    text = str(el.get("default_text") or "").strip()

    # 文本元素：保留源字号/颜色/对齐，写出占位符文字
    if el_type == "textbox" or text:
        font_size = _num(font.get("size"), 18.0)
        color = _css_color(font.get("color"), "")
        if not color:
            # 源样式没有记录文字色（多为继承自母版或在组合内的封面标题）：
            # 从源页截图反推文字色，避免"深灰字压红底"这类错色。
            color = (_text_color_from_page(page_png, (x, y, w, h), src_w, src_h, palette)
                     or "#333333")
        weight = "700" if font.get("bold") else "400"
        italic = "italic" if font.get("italic") else "normal"
        align = {"center": "center", "right": "right"}.get(
            str(style.get("alignment") or "").lower(), "left")
        label = text or "（文本）"
        return (f'      <!-- {element_id} · {name} · 文本槽位：'
                f'容量约 {((el.get("constraints") or {}).get("max_chars"))} 字'
                f'×{((el.get("constraints") or {}).get("max_lines"))} 行 -->\n'
                f'      <div{cls_attr} style="{pos} margin: 0; '
                f'font-size: {_px(font_size)}px; font-weight: {weight}; '
                f'font-style: {italic}; color: {color}; text-align: {align}; '
                f'font-family: {_FONT_FALLBACK}; display: flex; '
                f'align-items: center; justify-content: '
                f'{ {"center": "center", "right": "flex-end"}.get(align, "flex-start") };'
                f'">{label}</div>')

    # 形状元素：纯色填充 + 可选描边（保留源色，符合风格 DNA）
    color = _solid_color(style)
    line = style.get("line") or {}
    line_width = _num(line.get("width"))
    if color is None and line_width <= 0:
        return None
    background = _css_color(color, "transparent")
    border = (f" border: {_px(line_width)}px solid "
              f"{_css_color(line.get('color'), '#FFFFFF')};"
              if line_width > 0 else "")
    shadow = (" box-shadow: 0 10px 28px rgba(0, 0, 0, 0.18);"
              if style.get("shadow") else "")
    return (f'      <!-- {element_id} · {name} · 形状（色块/线条，颜色与位置必须保持不变） -->\n'
            f'      <div style="{pos} background: {background};{border}{shadow}"></div>')


def _quantize(region) -> Dict[Tuple[int, int, int], int]:
    """把区域像素量化成 16 级并统计频次。"""
    counts: Dict[Tuple[int, int, int], int] = {}
    for px in region.getdata():
        key = (px[0] // 16 * 16, px[1] // 16 * 16, px[2] // 16 * 16)
        counts[key] = counts.get(key, 0) + 1
    return counts


def _dist(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> float:
    """两个量化色的欧氏距离。"""
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


def _snap_to_palette(hex_color: str, palette: Sequence[str]) -> str:
    """
    把采样到的颜色吸附到模板主色板（距离足够近时才吸附）。

    说明：
        采样会受抗锯齿与半透明叠加影响，得到近似色（例如 #982B2B）；
        吸附到模板色板后回归精确主色 #981A1B，风格一致性更好。

    参数：
        hex_color (str): 采样色 `#RRGGBB`。
        palette (Sequence[str]): 模板主色板（`#RRGGBB` 列表）。

    返回值：
        str: 吸附后的颜色；色板为空或距离过远时原样返回。
    """
    if not palette:
        return hex_color
    try:
        src = (int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16))
    except (ValueError, IndexError):
        return hex_color
    best: Optional[Tuple[float, str]] = None
    for item in palette:
        text = str(item).strip()
        if len(text) != 7 or not text.startswith("#"):
            continue
        try:
            cand = (int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16))
        except ValueError:
            continue
        d = _dist(src, cand)
        if best is None or d < best[0]:
            best = (d, text.upper())
    if best is not None and best[0] <= 48.0:
        return best[1]
    return hex_color


def _sample_region(page_png: Optional[Path],
                   box: Tuple[float, float, float, float],
                   src_w: float, src_h: float, size: Tuple[int, int] = (48, 27)):
    """按源画布坐标从源页截图裁出区域并缩小（失败返回 None）。"""
    if page_png is None or not page_png.is_file():
        return None
    try:
        from PIL import Image
    except Exception:  # pragma: no cover - Pillow 缺失时静默降级
        return None
    x, y, w, h = box
    with Image.open(page_png) as raw:
        img = raw.convert("RGB")
        sx, sy = img.width / src_w, img.height / src_h
        left, top = max(0, int(x * sx)), max(0, int(y * sy))
        right, bottom = min(img.width, int((x + w) * sx)), min(img.height, int((y + h) * sy))
        if right - left < 4 or bottom - top < 4:
            return None
        return img.crop((left, top, right, bottom)).resize(size)


def _group_fill_color(page_png: Optional[Path], box: Tuple[float, float, float, float],
                      src_w: float, src_h: float,
                      palette: Sequence[str] = ()) -> Optional[str]:
    """
    从源页截图里采样某区域的主色，用于还原"组合图形"的底色。

    说明：
        组合内部元素无法从解析产物拆解，但源页截图是有的。这里只取**颜色**
        （量化后取众数、忽略接近白色的像素），不搬运任何像素，
        因而不会把源模板的文字/图片内容带进新稿；得到的是"那块区域是什么底色"。

    参数：
        page_png (Optional[Path]): 源页截图路径；不存在时返回 None。
        box (Tuple[float, float, float, float]): 区域（源画布坐标 x/y/w/h）。
        src_w (float): 源画布宽。
        src_h (float): 源画布高。
        palette (Sequence[str]): 模板主色板，用于把采样色吸附回精确主色。

    返回值：
        Optional[str]: `#RRGGBB` 主色；区域基本空白或主色占比过低时返回 None。
    """
    region = _sample_region(page_png, box, src_w, src_h)
    if region is None:
        return None
    counts: Dict[Tuple[int, int, int], int] = {}
    for px in region.getdata():
        if min(px) > 235:          # 忽略空白
            continue
        key = (px[0] // 16 * 16, px[1] // 16 * 16, px[2] // 16 * 16)
        counts[key] = counts.get(key, 0) + 1
    if not counts:
        return None
    key = max(counts, key=lambda k: counts[k])
    total = region.width * region.height
    if counts[key] / total < 0.15:  # 主色不明确（细节图为主）→ 不猜
        return None
    return _snap_to_palette("#%02X%02X%02X" % key, palette)


def _text_color_from_page(page_png: Optional[Path],
                          box: Tuple[float, float, float, float],
                          src_w: float, src_h: float,
                          palette: Sequence[str] = ()) -> Optional[str]:
    """
    为"源样式里没有记录文字颜色"的文本槽位，从源页截图反推文字色。

    说明：
        解析产物里个别文本框不带 `font.color`（多为继承自母版或在组合内的封面标题）。
        此前一律回落成深灰，结果在红底色块上出现"深灰字压红底"的错色。
        这里采样该文本所在区域：取区域主色为**底色**，再在"最暗一端"与"最亮一端"
        里取**离底色更远**的那一端作为文字色——红底白字得到白色，浅底深字得到深色。
        之所以不按"占比最大的非底色"取：小字的抗锯齿灰边像素数量远多于文字本体，
        按占比会选出 #B0B0B0 这类灰边色（实测踩到：浅灰条上的深灰小字被采成中灰，
        结果与底色几乎分不开）。同样只取颜色、不搬运像素。

    参数：
        page_png (Optional[Path]): 源页截图路径。
        box (Tuple[float, float, float, float]): 文本区域（源画布坐标）。
        src_w (float): 源画布宽。
        src_h (float): 源画布高。
        palette (Sequence[str]): 模板主色板，用于吸附回精确主色。

    返回值：
        Optional[str]: `#RRGGBB` 文字色；无法判定时返回 None。
    """
    region = _sample_region(page_png, box, src_w, src_h, size=(160, 90))
    if region is None:
        return None
    pixels = list(region.getdata())
    if not pixels:
        return None
    counts = _quantize(region)
    background = max(counts, key=lambda k: counts[k])
    # 取最暗 1% / 最亮 1% 处的**实际像素颜色**（取分位点，不做平均）：
    # 平均会被抗锯齿与底色稀释（实测把深灰小字平均成 #9E8F7E 这类"脏色"），
    # 取分位点拿到的才是文字本体色。
    ordered = sorted(pixels, key=lambda px: px[0] + px[1] + px[2])
    dark = ordered[max(0, len(ordered) // 100)]
    light = ordered[min(len(ordered) - 1, len(ordered) * 99 // 100)]
    far = max((dark, light), key=lambda m: _dist(m, background))
    if _dist(far, background) < 60:      # 两端都贴着底色 → 认不出文字色
        return None
    return _snap_to_palette("#%02X%02X%02X" % far, palette)


def _group_marker_html(el: Dict, index: int, page_no: int,
                       fill_color: Optional[str] = None) -> str:
    """
    为组合（group）元素生成区域标记 + 说明注释。

    背景：
        解析产物无法拆解组合内部结构（组合内元素的几何被压成约 2×0.4 px），
        而源模板的整幅色块标题区、装饰图形往往就在组合里。若直接跳过，
        AI 就会以为那块地方是空白，进而自己"补"一个版式——这正是此前
        "全片一个味道"的成因之一。
        因此这里保住该区域：能采到主色就用纯色块还原底色（只取颜色、不搬像素），
        并在注释里写清该区域在源模板里是什么、请对照第 N 页截图照抄外观。

    参数：
        el (Dict): 组合元素。
        index (int): 元素序号。
        page_no (int): 源页序号（1 起）。
        fill_color (Optional[str]): 采样的主色；None 表示只留区域说明。

    返回值：
        str: 注释 + 区域标记的 HTML 片段。
    """
    geom = el.get("geom") or {}
    x, y = _num(geom.get("x")), _num(geom.get("y"))
    w, h = _num(geom.get("width")), _num(geom.get("height"))
    element_id = str(el.get("id") or f"group_{index}")
    name = str(el.get("name") or element_id)
    background = f" background: {fill_color};" if fill_color else ""
    color_note = (f"已按源页截图采样出该区域底色 {fill_color}（只取颜色，未搬运像素）。"
                  if fill_color else "该区域没有明显底色，请完全以截图为准。")
    return (f'      <!-- {element_id} · {name} · 【组合图形区域（程序无法拆解内部元素）】\n'
            f'           该区域在源模板里承载整幅色块标题带/装饰图形等主视觉，'
            f'位置约 left {_px(x)}px / top {_px(y)}px / {_px(w)}×{_px(h)}px。\n'
            f'           {color_note}\n'
            f'           请打开 `references/pages/page_{page_no:03d}.png` 对照该区域外观，'
            f'用色块/形状照抄复刻（其中的文字请替换为新稿内容），\n'
            f'           复刻完成后删除下面这个占位块。 -->\n'
            f'      <div style="position: absolute; left: {_px(x)}px; top: {_px(y)}px; '
            f'width: {_px(w)}px; height: {_px(h)}px;{background}"></div>')


def build_layout_skeleton_html(spec: Dict, *, allow_animation: bool = True,
                               pages_dir: Optional[str] = None) -> str:
    """
    依据 layout_spec.json 生成逐页 HTML 骨架。

    参数：
        spec (Dict): `build_layout_spec()` 的产物（含 meta/slides/global_assets）。
        allow_animation (bool): 是否把源动画映射成白名单动画 class。
        pages_dir (Optional[str]): 源页截图目录（references/pages）。
            提供时，会给"组合图形区域"采样一个底色用于还原主视觉；
            不提供（或截图缺失）时仅保留区域说明注释。

    返回值：
        str: 完整的 HTML 文档（每页一个 .slide，1920×1080，元素绝对定位）。
    """
    meta = spec.get("meta") or {}
    src_w = _num(meta.get("slide_width"), 1280.0)
    src_h = _num(meta.get("slide_height"), 720.0)
    target_w = whitelist.SLIDE_WIDTH
    target_h = whitelist.SLIDE_HEIGHT
    template_name = str(meta.get("template_name") or "模板")
    pages_path = Path(pages_dir) if pages_dir else None
    palette = [str(c) for c in (meta.get("dna_palette") or meta.get("theme_colors") or [])]

    lines: List[str] = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN">',
        "<head>",
        '  <meta charset="UTF-8" />',
        f"  <title>{template_name} · 逐页版式骨架</title>",
        "  <!--",
        "    ============================================================",
        "    逐页版式骨架（由程序从源模板解析产物自动生成，请勿手工改结构）",
        "    ------------------------------------------------------------",
        f"    源模板画布：{src_w:.0f} × {src_h:.0f} px；本骨架已按 {SCALE} 倍换算到",
        f"    转换约定画布 {target_w} × {target_h} px。",
        "",
        "    用法（AI 制作网页时**必须**遵守）：",
        "      1. 把本文件复制成你交付工程根目录的 `index.html`，作为**起点**"
        "（本文件与 assets/ 同级，复制后图片路径无需改动）；",
        "      2. 逐页只做两件事：替换文本槽位里的【标题】/【副标题】/【正文】，",
        "         以及把图片素材换成同位置同尺寸的本地素材；",
        "      3. **不得**改动任何元素的位置/尺寸/层级，**不得**自创统一的",
        "         页头页脚或把所有页面重排成“左标题右内容”这类自造版式；",
        "      4. 若某页版式确实不适合新内容，请改选**另一页源版式**（照抄其结构），",
        "         而不是自己发明版式；",
        "      5. 内容装不下时优先精简文字或拆页，不要挤压/移动元素；",
        "      6. 每页顶部注释里的 `references/pages/page_00N.png` 是源页截图，",
        "         遇到组合图形区域（程序无法拆解）请对照截图照抄外观。",
        "    ============================================================",
        "  -->",
        "</head>",
        "<body>",
        '  <div class="slide-stage">',
    ]

    for slide in spec.get("slides") or []:
        slide_index = int(slide.get("slide_id") or 0) + 1
        page_type = str(slide.get("page_type") or "")
        scenario = str(slide.get("scenario") or "")
        elements = slide.get("elements") or []
        effects = {str(a.get("target_id")): a for a in (slide.get("animations") or [])
                   if isinstance(a, dict)}
        groups = _group_boxes(elements)
        container = groups[0] if groups else None

        lines.append("")
        lines.append(f"    <!-- ════════ 源第 {slide_index} 页 · {page_type} ════════ -->")
        lines.append(f"    <!-- 版式用途：{scenario} -->")
        lines.append(f'    <div class="slide slide-transition-fade" style="width: {target_w}px; '
                     f'height: {target_h}px; position: relative; overflow: hidden; '
                     f'background: #FFFFFF;">')

        # 退化几何的文本元素：按顺序堆叠进同页最大组合框内（保留源页主视觉区）
        stacked = 0
        stack_total = sum(
            1 for el in elements
            if el.get("type") == "textbox"
            and (_num((el.get("geom") or {}).get("width")) < DEGENERATE_MIN_PX
                 or _num((el.get("geom") or {}).get("height")) < DEGENERATE_MIN_PX))

        page_png = (pages_path / f"page_{slide_index:03d}.png") if pages_path else None
        for index, el in enumerate(elements):
            box = None
            geom = el.get("geom") or {}
            small = (_num(geom.get("width")) < DEGENERATE_MIN_PX
                     or _num(geom.get("height")) < DEGENERATE_MIN_PX)
            anim_cls = _animation_classes(effects.get(str(el.get("id"))), allow_animation)
            # 组合图形：无法拆解内部元素，但要留下区域说明（否则 AI 会在该处自创版式）
            if str(el.get("type")) == "group":
                gw, gh = _num(geom.get("width")), _num(geom.get("height"))
                if gw >= GROUP_MIN_PX and gh >= GROUP_MIN_PX:
                    fill_color = _group_fill_color(
                        page_png,
                        (_num(geom.get("x")), _num(geom.get("y")), gw, gh),
                        src_w, src_h, palette)
                    lines.append(_group_marker_html(el, index, slide_index, fill_color))
                continue
            if small and el.get("type") == "textbox" and container is not None:
                gx, gy, gw, gh = container
                slot_h = gh / max(1, stack_total)
                box = (gx + gw * 0.06, gy + slot_h * stacked + slot_h * 0.15,
                       gw * 0.88, slot_h * 0.6)
                stacked += 1
            html = _element_html(el, box=box, anim_cls=anim_cls, index=index,
                                 page_png=page_png, src_w=src_w, src_h=src_h,
                                 palette=palette)
            if html:
                lines.append(html)

        lines.append("    </div>")

    lines += ["", "  </div>", "</body>", "</html>", ""]
    return "\n".join(lines)


def skeleton_stats(html: str) -> Dict[str, int]:
    """
    统计骨架规模（供回归测试断言用）。

    参数：
        html (str): `build_layout_skeleton_html()` 的产物。

    返回值：
        Dict[str, int]: {"slides": 页数, "elements": 元素数}。
    """
    return {"slides": html.count('class="slide '), "elements": html.count("position: absolute;")}
