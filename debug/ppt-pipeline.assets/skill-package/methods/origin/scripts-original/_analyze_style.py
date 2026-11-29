# -*- coding: utf-8 -*-
"""
_analyze_style.py —— 一次性分析工具：精确提取原 PPT 的视觉风格 DNA

功能：
    读取源 PPT，逐页逐元素提取并统计：
        1. 填充：纯色 / 线性渐变（stops 颜色 + 角度）/ 无填充
        2. 阴影：outerShdw 的 模糊半径 / 距离 / 方向 / 颜色 / 透明度
        3. 字体：每个文本 run 的 字体名 / 字号 / 加粗 / 颜色
        4. 几何：元素位置 / 尺寸 / 类型
    输出各页摘要 + 全局统计，供重写网页版 PPT 与内化设计规范使用。

用法：
    python _analyze_style.py <pptx路径>
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from pptx import Presentation

# DrawingML / PresentationML 命名空间
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"


def _sp_pr_of(sp_el):
    """定位形状的 spPr 节点（p:spPr 或 a:spPr，兼容形状/组合/图片）。"""
    sp_pr = sp_el.find(f"{{{P_NS}}}spPr")
    if sp_pr is not None:
        return sp_pr
    return sp_el.find(f"{{{A_NS}}}spPr")


def _local(tag: str) -> str:
    """取 XML 标签本地名。"""
    return tag.rsplit("}", 1)[-1]


def _color_val(el):
    """取 a:srgbClr / a:schemeClr 的十六进制颜色值。"""
    if el is None:
        return None
    srgb = el.find(f"{{{A_NS}}}srgbClr")
    if srgb is not None:
        return "#" + (srgb.get("val") or "").upper()
    scheme = el.find(f"{{{A_NS}}}schemeClr")
    if scheme is not None:
        return "scheme:" + (scheme.get("val") or "")
    return None


def _alpha_of(el):
    """取颜色节点下的透明度 alpha（0-100000），无则 None。"""
    if el is None:
        return None
    alpha = el.find(f"{{{A_NS}}}alpha")
    if alpha is not None:
        try:
            return int(alpha.get("val", "0")) / 1000.0  # 转为百分比
        except (TypeError, ValueError):
            return None
    return None


def _parse_fill(sp_el):
    """解析形状填充：返回 (类型, 描述)。"""
    # 直接定位 spPr 下的填充节点（spPr 可能是形状自身或 style 引用，取最近的）
    sp_pr = _sp_pr_of(sp_el)
    if sp_pr is None:
        return ("none", "")
    solid = sp_pr.find(f"{{{A_NS}}}solidFill")
    if solid is not None:
        color = _color_val(solid)
        return ("solid", color or "?")
    grad = sp_pr.find(f"{{{A_NS}}}gradFill")
    if grad is not None:
        stops = []
        for gs in grad.findall(f"{{{A_NS}}}gsLst/{{{A_NS}}}gs"):
            pos = gs.get("pos")
            color = _color_val(gs)
            stops.append(f"{color}@{pos}")
        lin = grad.find(f"{{{A_NS}}}lin")
        angle = lin.get("ang") if lin is not None else None
        if angle is not None:
            try:
                angle = int(angle) / 60000
            except (TypeError, ValueError):
                pass
        return ("grad", f"[{'->'.join(stops)}] {angle}deg")
    if sp_pr.find(f"{{{A_NS}}}noFill") is not None:
        return ("none", "")
    return ("none", "")


def _parse_shadow(sp_el):
    """解析形状阴影：返回 outerShdw 参数摘要或 None。"""
    sp_pr = _sp_pr_of(sp_el)
    if sp_pr is None:
        return None
    eff = sp_pr.find(f"{{{A_NS}}}effectLst")
    if eff is None:
        return None
    shd = eff.find(f"{{{A_NS}}}outerShdw")
    if shd is None:
        return None
    blur = shd.get("blurRad")
    dist = shd.get("dist")
    direc = shd.get("dir")
    color = _color_val(shd)
    alpha = _alpha_of(shd)
    if blur is not None:
        try:
            blur = int(blur) / 12700  # EMU->pt
        except (TypeError, ValueError):
            pass
    if dist is not None:
        try:
            dist = int(dist) / 12700
        except (TypeError, ValueError):
            pass
    if direc is not None:
        try:
            direc = int(direc) / 60000
        except (TypeError, ValueError):
            pass
    return {"blur_pt": blur, "dist_pt": dist, "dir_deg": direc,
            "color": color, "alpha": alpha}


def _parse_text(sp_el):
    """解析形状文本：返回 (字号列表, 加粗数, 颜色集合, 字体名集合, 文本片段)。"""
    sizes, bold_count, colors, fonts, texts = [], 0, set(), set(), []
    for r in sp_el.findall(f".//{{{A_NS}}}r"):
        r_pr = r.find(f"{{{A_NS}}}rPr")
        size = None
        bold = False
        if r_pr is not None:
            size_raw = r_pr.get("sz")
            if size_raw:
                try:
                    size = int(size_raw) / 100
                except (TypeError, ValueError):
                    size = None
            bold = r_pr.get("b") == "1"
            latin = r_pr.find(f"{{{A_NS}}}latin")
            if latin is not None and latin.get("typeface"):
                fonts.add(latin.get("typeface"))
            ea = r_pr.find(f"{{{A_NS}}}ea")
            if ea is not None and ea.get("typeface"):
                fonts.add(ea.get("typeface"))
            color = _color_val(r_pr)
            if color:
                colors.add(color)
        if size:
            sizes.append(size)
        if bold:
            bold_count += 1
        t_el = r.find(f"{{{A_NS}}}t")
        if t_el is not None and t_el.text:
            texts.append(t_el.text.strip())
    return sizes, bold_count, colors, fonts, "".join(texts)[:20]


def analyze(path: str):
    prs = Presentation(path)
    print(f"=== 画布: {prs.slide_width} x {prs.slide_height} EMU"
          f" ({prs.slide_width / 914400:.0f}in x {prs.slide_height / 914400:.0f}in) ===")
    global_size = Counter()
    global_font = Counter()
    global_grad = Counter()
    global_shadow = Counter()
    total_shapes = 0

    for idx, slide in enumerate(prs.slides, start=1):
        shapes = list(slide.shapes)
        total_shapes += len(shapes)
        print(f"\n--- 第 {idx} 页 ({len(shapes)} 个元素) ---")
        for sh in shapes:
            el = sh._element
            name = sh.name or ""
            sh_type = sh.shape_type
            try:
                geo = f"x={sh.left / 914400 * 96:.0f} y={sh.top / 914400 * 96:.0f} " \
                      f"w={sh.width / 914400 * 96:.0f} h={sh.height / 914400 * 96:.0f}px"
            except (TypeError, ValueError):
                geo = "?"
            fill_type, fill_desc = _parse_fill(el)
            shadow = _parse_shadow(el)
            sizes, bold_n, colors, fonts, text = _parse_text(el)
            for s in sizes:
                global_size[round(s)] += 1
            for f in fonts:
                global_font[f] += 1
            if fill_type == "grad":
                global_grad[fill_desc] += 1
            if shadow:
                global_shadow[str(shadow)] += 1
            info = f"  [{sh_type}] {name[:14]:<16} {geo}"
            if fill_type != "none":
                info += f" | {fill_type}: {fill_desc}"
            if shadow:
                info += (f" | shadow: blur={shadow['blur_pt']}pt "
                         f"dist={shadow['dist_pt']}pt dir={shadow['dir_deg']}deg "
                         f"{shadow['color']} a={shadow['alpha']}%")
            if sizes:
                info += f" | sz={sorted(set(sizes))} b={bold_n} f={sorted(fonts)} c={sorted(colors)}"
            if text:
                info += f" | txt='{text}'"
            print(info)

    print("\n\n===== 全局字号分布 (pt->次数) =====")
    for size, cnt in sorted(global_size.items()):
        print(f"  {size}pt x {cnt}")
    print("\n===== 全局字体分布 =====")
    for font, cnt in global_font.most_common():
        print(f"  {font} x {cnt}")
    print("\n===== 渐变组合分布 =====")
    for g, cnt in global_grad.most_common():
        print(f"  {cnt}x  {g}")
    print("\n===== 阴影参数分布 =====")
    for s, cnt in global_shadow.most_common():
        print(f"  {cnt}x  {s}")
    print(f"\n总元素数: {total_shapes}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python _analyze_style.py <pptx路径>")
        sys.exit(1)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    analyze(sys.argv[1])
