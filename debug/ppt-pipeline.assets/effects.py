#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""effects.py —— 把"发光/阴影/柔边/倒影/立体"做成 PPTX 里的**原生形状效果**

为什么要有这个模块（2026-12-01 用户实测后定的路线）：
    之前的做法是把效果烤进像素（PIL 画一层半透明色块）。
    结果用户一看就说："这不是发光，是一个重叠的矩形框。"
    他是对的 —— 像素里没有"发光"这回事。PPT 本身有原生效果，
    写进 pptx 后是可编辑的、跟随形状的、换机也不丢。

两条实现（同一套接口）：
    ooxml  直接往 spPr 注入 <a:effectLst>（主路径，不依赖 Office）
    com    调 PowerPoint COM 设 Shape.Glow/Shadow/...（用来生成"标准答案"反查 ooxml）

用法：
    python effects.py list
    python effects.py demo --src 图.jpg --out 效果对照.pptx      # 5 个效果各一页
    python effects.py apply --deck 成品.pptx --out 加了效果.pptx --effect glow --pages 2,3
    python effects.py apply ... --mode com                       # 走 COM
    python effects.py compare --src 图.jpg                        # ooxml vs com 像素比对

单位：1 pt = 12700 EMU；方向用 1/60000 度（2700000 = 45°）。
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
import sys

# control-console encoding guard: Windows default is GBK, printing checked-mark/Chinese
# raises UnicodeEncodeError and kills the gate even on a pass. Keep ASCII-safe fallback.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import tempfile
from pathlib import Path

try:
    from lxml import etree
except ImportError:
    raise SystemExit("effects.py 需要 lxml：python -m pip install lxml")
try:
    from pptx import Presentation
except ImportError:
    raise SystemExit("effects.py 需要 python-pptx：python -m pip install python-pptx")
from pptx.util import Emu

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
A = NS["a"]
PT = 12700          # 1pt = 12700 EMU

# effectLst 里各元素必须按此顺序出现，否则 PowerPoint 静默丢弃（踩过）
EFFECT_ORDER = ["blur", "fillOverlay", "glow", "innerShdw", "outerShdw",
                "prstShdw", "reflection", "softEdge"]

PRESETS = {
    "glow":       {"radius_pt": 12, "color": "C9A227", "alpha": 0.35},
    "shadow":     {"blur_pt": 20, "dist_pt": 6, "dir_deg": 45, "color": "000000", "alpha": 0.5},
    "softedge":   {"radius_pt": 8},
    "reflection": {"blur_pt": 6, "start_alpha": 0.55, "end_alpha": 0.0, "end_pos": 0.55},
    "threeD":     {"bevel_w_pt": 6, "bevel_h_pt": 10, "depth_pt": 10,
                   "lat_deg": 12, "lon_deg": 22, "material": "matte"},
}


# ---------------------------------------------------------------- XML 构造
def _srgb(color: str, alpha: float | None = None):
    el = etree.SubElement(etree.Element("dummy"), f"{{{A}}}srgbClr")
    el.set("val", color.upper().lstrip("#"))
    if alpha is not None:
        a = etree.SubElement(el, f"{{{A}}}alpha")
        a.set("val", str(int(round(alpha * 100000))))
    return el


def build_effect(effect: str, **kw) -> list:
    """返回该效果对应的元素列表（已按顺序）。"""
    p = {**PRESETS.get(effect, {}), **{k: v for k, v in kw.items() if v is not None}}
    if effect == "glow":
        el = etree.Element(f"{{{A}}}glow")
        el.set("rad", str(int(p["radius_pt"] * PT)))
        el.append(_srgb(p["color"], p["alpha"]))
        return [el]
    if effect == "shadow":
        el = etree.Element(f"{{{A}}}outerShdw")
        el.set("blurRad", str(int(p["blur_pt"] * PT)))
        el.set("dist", str(int(p["dist_pt"] * PT)))
        el.set("dir", str(int(p["dir_deg"] * 60000)))
        el.set("algn", "ctr")
        el.set("rotWithShape", "0")
        el.append(_srgb(p["color"], p["alpha"]))
        return [el]
    if effect == "softedge":
        el = etree.Element(f"{{{A}}}softEdge")
        el.set("rad", str(int(p["radius_pt"] * PT)))
        return [el]
    if effect == "reflection":
        el = etree.Element(f"{{{A}}}reflection")
        el.set("blurRad", str(int(p["blur_pt"] * PT)))
        el.set("stA", str(int(p["start_alpha"] * 100000)))
        el.set("endA", str(int(p["end_alpha"] * 100000)))
        el.set("endPos", str(int(p["end_pos"] * 100000)))
        el.set("dist", "0")
        el.set("dir", "5400000")
        el.set("sy", "-100000")     # 垂直翻转
        el.set("algn", "bl")
        el.set("rotWithShape", "0")
        return [el]
    if effect == "threeD":
        # 只给 sp3d 没有视角 → 正面看不出厚度。必须同时给 scene3d（相机+光源）
        scene = etree.Element(f"{{{A}}}scene3d")
        cam = etree.SubElement(scene, f"{{{A}}}camera")
        cam.set("prst", "orthographicFront")
        rot = etree.SubElement(cam, f"{{{A}}}rot")
        rot.set("lat", str(int(p["lat_deg"] * 60000)))
        rot.set("lon", str(int(p["lon_deg"] * 60000)))
        rot.set("rev", "0")
        rig = etree.SubElement(scene, f"{{{A}}}lightRig")
        rig.set("rig", "threePt")
        rig.set("dir", "t")
        lr = etree.SubElement(rig, f"{{{A}}}rot")
        lr.set("lat", "0")
        lr.set("lon", "0")
        lr.set("rev", "0")

        sp3d = etree.Element(f"{{{A}}}sp3d")
        bevel = etree.SubElement(sp3d, f"{{{A}}}bevelT")
        bevel.set("w", str(int(p["bevel_w_pt"] * PT)))
        bevel.set("h", str(int(p["bevel_h_pt"] * PT)))
        bevel.set("prst", "circle")
        if p.get("depth_pt"):
            ext = etree.SubElement(sp3d, f"{{{A}}}extrusionH")
            ext.set("val", str(int(p["depth_pt"] * PT)))
        mat = etree.SubElement(sp3d, f"{{{A}}}prstMaterial")
        mat.set("val", str(p.get("material", "matte")))
        return [scene, sp3d]             # scene3d 必须排在 sp3d 之前
    raise SystemExit(f"未知效果 {effect}（可用：{', '.join(PRESETS)}）")


def ensure_effect_lst(spPr, new_elems: list, effect: str):
    """把效果元素写进 spPr。

    schema 顺序（错了 PowerPoint 会静默丢元素）：effectLst → scene3d → sp3d → extLst
    """
    sp3d = [e for e in new_elems if etree.QName(e).localname == "sp3d"]
    scene = [e for e in new_elems if etree.QName(e).localname == "scene3d"]
    flat = [e for e in new_elems
            if etree.QName(e).localname not in ("sp3d", "scene3d")]

    if flat:
        lst = spPr.find(f"{{{A}}}effectLst")
        if lst is None:
            lst = etree.SubElement(spPr, f"{{{A}}}effectLst")
        for e in flat:
            name = etree.QName(e).localname
            for old in lst.findall(f"{{{A}}}{name}"):
                lst.remove(old)          # 同名效果替换，不叠加
            # 按 schema 顺序插到正确位置
            prev = [c for c in lst if EFFECT_ORDER.index(etree.QName(c).localname) < EFFECT_ORDER.index(name)]
            if prev:
                prev[-1].addnext(e)
            else:
                lst.insert(0, e)

    for e in scene:
        for old in spPr.findall(f"{{{A}}}scene3d"):
            spPr.remove(old)
        lst = spPr.find(f"{{{A}}}effectLst")
        (lst.addnext(e) if lst is not None else spPr.append(e))
    for e in sp3d:
        for old in spPr.findall(f"{{{A}}}sp3d"):
            spPr.remove(old)
        sc = spPr.find(f"{{{A}}}scene3d")
        lst = spPr.find(f"{{{A}}}effectLst")
        if sc is not None:
            sc.addnext(e)
        elif lst is not None:
            lst.addnext(e)
        else:
            spPr.append(e)
    return spPr


def iter_pictures(slide):
    """遍历一页里的图片形状（含组合内）。"""
    def walk(shapes):
        for sh in shapes:
            if sh.shape_type == 6:                     # GROUP
                yield from walk(sh.shapes)
            elif sh.shape_type == 13:                  # PICTURE
                yield sh
    yield from walk(slide.shapes)


# ---------------------------------------------------------------- ooxml 模式
def apply_ooxml(deck: Path, out: Path, effect: str, pages: list[int] | None,
                params: dict) -> dict:
    prs = Presentation(str(deck))
    applied = []
    for i, slide in enumerate(prs.slides, 1):
        if pages and i not in pages:
            continue
        for pic in iter_pictures(slide):
            spPr = pic._element.spPr
            ensure_effect_lst(spPr, build_effect(effect, **params), effect)
            applied.append({"page": i, "shape": pic.name})
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return {"ok": True, "mode": "ooxml", "effect": effect, "out": str(out),
            "applied": applied, "count": len(applied)}


# ---------------------------------------------------------------- com 模式
def apply_com(deck: Path, out: Path, effect: str, pages: list[int] | None,
              params: dict) -> dict:
    import win32com.client as win32
    p = {**PRESETS.get(effect, {}), **{k: v for k, v in params.items() if v is not None}}
    app = win32.Dispatch("PowerPoint.Application")
    pres = app.Presentations.Open(str(deck.resolve()), ReadOnly=False, WithWindow=False)
    applied = []
    try:
        for idx in (pages or range(1, pres.Slides.Count + 1)):
            slide = pres.Slides(idx)
            for sh in slide.Shapes:
                if sh.Type != 13:                      # msoPicture
                    continue
                if effect == "glow":
                    sh.Glow.Radius = float(p["radius_pt"])
                    sh.Glow.Color.RGB = int(str(p["color"]), 16)
                    sh.Glow.Transparency = float(1 - p["alpha"])
                elif effect == "shadow":
                    sh.Shadow.Visible = True
                    sh.Shadow.Blur = float(p["blur_pt"])
                    sh.Shadow.Distance = float(p["dist_pt"])
                    sh.Shadow.Direction = float(p["dir_deg"])
                    sh.Shadow.Transparency = float(1 - p["alpha"])
                    sh.Shadow.ForeColor.RGB = int(str(p["color"]), 16)
                elif effect == "softedge":
                    sh.SoftEdge.Radius = float(p["radius_pt"])
                elif effect == "reflection":
                    sh.Reflection.Blur = float(p["blur_pt"])
                    sh.Reflection.Transparency = float(1 - p["start_alpha"])
                    sh.Reflection.Offset = 0
                    sh.Reflection.Size = float(p["end_pos"])
                elif effect == "threeD":
                    sh.ThreeD.BevelTopType = 1              # msoBevelCircle
                    sh.ThreeD.BevelTopInset = float(p["bevel_w_pt"])
                    sh.ThreeD.BevelTopDepth = float(p["bevel_h_pt"])
                applied.append({"page": idx, "shape": sh.Name})
        out.parent.mkdir(parents=True, exist_ok=True)
        pres.SaveAs(str(out.resolve()))
    finally:
        pres.Close()
        app.Quit()
    return {"ok": True, "mode": "com", "effect": effect, "out": str(out),
            "applied": applied, "count": len(applied)}


def apply(deck: Path, out: Path, effect: str, pages=None, mode="ooxml", **params) -> dict:
    if mode == "com":
        return apply_com(deck, out, effect, pages, params)
    return apply_ooxml(deck, out, effect, pages, params)


# ---------------------------------------------------------------- 造对照稿
def build_demo(src: Path, out: Path, mode: str = "ooxml") -> dict:
    """一张图 × 5 个效果，各一页，用来肉眼验收。"""
    prs = Presentation()
    prs.slide_width = Emu(int(13.333 * 914400))
    prs.slide_height = Emu(int(7.5 * 914400))
    blank = prs.slide_layouts[6]
    labels = {"原图（无效果）": None, "发光": "glow", "阴影": "shadow",
              "柔化边缘": "softedge", "倒影": "reflection", "立体": "threeD"}
    for title, eff in labels.items():
        s = prs.slides.add_slide(blank)
        tb = s.shapes.add_textbox(Emu(int(0.4 * 914400)), Emu(int(0.2 * 914400)),
                                  Emu(int(6 * 914400)), Emu(int(0.5 * 914400)))
        tb.text_frame.text = title
        tb.text_frame.paragraphs[0].font.size = Emu(0) or None
        pic = s.shapes.add_picture(str(src), Emu(int(0.8 * 914400)), Emu(int(0.9 * 914400)),
                                   width=Emu(int(5.6 * 914400)))
        if eff:
            ensure_effect_lst(pic._element.spPr, build_effect(eff), eff)
    tmp = out.with_name(out.stem + "_ooxml.pptx")
    prs.save(str(tmp))
    if mode == "com":
        # 用 ooxml 版当底稿，再用 COM 重新设一遍（验证两者是否等价）
        res = apply_com(tmp, out, "glow", [2], {})
        res["note"] = "COM 版只重设了发光页，其余沿用 ooxml"
        return res
    shutil.move(str(tmp), str(out))
    return {"ok": True, "out": str(out), "pages": len(labels)}


# ---------------------------------------------------------------- 渲染比对
def render(deck: Path, outdir: Path) -> list[Path]:
    import win32com.client as win32
    outdir.mkdir(parents=True, exist_ok=True)
    for f in outdir.glob("*.PNG"):
        f.unlink()
    app = win32.Dispatch("PowerPoint.Application")
    pres = app.Presentations.Open(str(deck.resolve()), ReadOnly=True, WithWindow=False)
    try:
        pres.Export(str(outdir.resolve()), "PNG", 1280, 720)
    finally:
        pres.Close()
        app.Quit()
    return sorted(outdir.glob("*.PNG"))


def compare(src: Path, workdir: Path) -> dict:
    """同一张图、同一个效果，分别用 ooxml 与 com 写，渲染后比像素差。"""
    from PIL import Image
    import numpy as np
    workdir.mkdir(parents=True, exist_ok=True)
    a = workdir / "cmp_ooxml.pptx"
    b = workdir / "cmp_com.pptx"
    build_demo(src, a, "ooxml")
    build_demo(src, b, "com")
    ra = render(a, workdir / "r_ooxml")
    rb = render(b, workdir / "r_com")
    # 第 2 页是发光页
    pa, pb = ra[1], rb[1]
    ia = np.asarray(Image.open(pa).convert("RGB"), np.int16)
    ib = np.asarray(Image.open(pb).convert("RGB"), np.int16)
    diff = float(np.abs(ia - ib).mean())
    return {"ok": True, "pixel_mean_abs_diff": round(diff, 3),
            "ooxml_page": str(pa), "com_page": str(pb),
            "verdict": "一致（<3）" if diff < 3 else ("接近（<10）" if diff < 10 else "不一致")}


# ══════════════════════════════════════════════════════════════════════
# 立体（3D）预设 —— 2026-12-01 从实测样例固化进来
#
# 三条必须守住的实测结论（都踩过）：
#   1) a:rot 的 lat/lon/rev 是 ST_PositiveFixedAngle(0~360°)：
#      写负数 PowerPoint 会【拒绝打开整个 pptx】且不提示修复。-15° 必须写 20700000。
#   2) spPr 子元素顺序必须 xfrm → geometry → fill → ln → effectLst → scene3d → sp3d，
#      顺序错了 PowerPoint 静默丢弃，元素等于没写。
#   3) WPS(12.1) 不支持原生 3D：scene3d/sp3d 会被静默丢弃变平面；
#      更糟的是 sp3d 里带 contourClr/contourW 时【打开即崩】。
#      所以给 WPS 场景必须 wps_safe=True（自动不写 contour），或改用位图路线
#      （imagetool.py perspective / tilt）。
# ══════════════════════════════════════════════════════════════════════
PT = 12700
DEG = 60000

PRESETS_3D = {
    "card3d":  {"geom": "roundRect", "adj": 6500, "bevel": (6, 10), "material": "plastic",
                "contour": 0.5, "cam": (6, 350, None),
                "outer": (30, 14, 45, 42), "inner": None},
    "tilt-left":  {"geom": "roundRect", "adj": 6000, "bevel": (2, 3), "material": "matte",
                   "contour": None, "cam": (2, 345, 45),
                   "outer": (26, 10, 45, 40), "inner": None},
    "tilt-right": {"geom": "roundRect", "adj": 6000, "bevel": (2, 3), "material": "matte",
                   "contour": None, "cam": (2, 15, 45),
                   "outer": (26, 10, 135, 40), "inner": None},
    "persp":   {"geom": "roundRect", "adj": 4000, "bevel": (2, 4), "material": "matte",
                "contour": None, "cam": (7, 20, 55),
                "outer": (28, 12, 45, 42), "inner": None},
    "frame3d": {"geom": "roundRect", "adj": 2500, "bevel": (12, 12), "material": "matte",
                "contour": None, "cam": (0, 0, None),
                "outer": (30, 14, 45, 42), "inner": (8, 0, 270, 55)},
}

# 预设的标定尺寸：样例里的卡片是 7.0×4.67 in（1920px 画布 / 144dpi）
REF_SHORT_IN = 4.67


def _pos_angle(v: float) -> int:
    """任意角度 → [0,360°) 的 1/60000 度。负角度必须折成正角度（见上）。"""
    return int(round(v * DEG)) % (360 * DEG)


def _srgb(parent, color: str, alpha: float | None = None):
    from lxml import etree
    from pptx.oxml.ns import qn as _qn
    clr = etree.SubElement(parent, _qn("a:srgbClr"))
    clr.set("val", color.lstrip("#").upper()[:6])
    if alpha is not None:
        a = etree.SubElement(clr, _qn("a:alpha"))
        a.set("val", str(int(alpha * 100000)))
    return clr


def _outer_shdw(blur_pt, dist_pt, dir_deg, alpha_pct, color="000000"):
    from lxml import etree
    from pptx.oxml.ns import qn as _qn
    el = etree.Element(_qn("a:outerShdw"))
    el.set("blurRad", str(int(blur_pt * PT)))
    el.set("dist", str(int(dist_pt * PT)))
    el.set("dir", str(int(dir_deg * DEG)))
    el.set("algn", "ctr")
    el.set("rotWithShape", "0")
    _srgb(el, color, alpha_pct / 100.0)
    return el


def _inner_shdw(blur_pt, dist_pt, dir_deg, alpha_pct, color="000000"):
    from lxml import etree
    from pptx.oxml.ns import qn as _qn
    el = etree.Element(_qn("a:innerShdw"))
    el.set("blurRad", str(int(blur_pt * PT)))
    el.set("dist", str(int(dist_pt * PT)))
    el.set("dir", str(int(dir_deg * DEG)))
    _srgb(el, color, alpha_pct / 100.0)
    return el


def _scene3d(lat, lon, fov):
    from lxml import etree
    from pptx.oxml.ns import qn as _qn
    sc = etree.Element(_qn("a:scene3d"))
    cam = etree.SubElement(sc, _qn("a:camera"))
    cam.set("prst", "perspectiveFront" if fov else "orthographicFront")
    if fov:
        cam.set("fov", str(int(fov * DEG)))
    rot = etree.SubElement(cam, _qn("a:rot"))
    rot.set("lat", str(_pos_angle(lat)))
    rot.set("lon", str(_pos_angle(lon)))
    rot.set("rev", "0")
    lr = etree.SubElement(sc, _qn("a:lightRig"))
    lr.set("rig", "threePt")
    lr.set("dir", "t")
    lrot = etree.SubElement(lr, _qn("a:rot"))
    lrot.set("lat", "0")
    lrot.set("lon", "0")
    lrot.set("rev", "0")
    return sc


def _sp3d(bevel, material, contour_pt, wps_safe):
    from lxml import etree
    from pptx.oxml.ns import qn as _qn
    sp = etree.Element(_qn("a:sp3d"))
    bw, bh = bevel
    if bw or bh:
        bt = etree.SubElement(sp, _qn("a:bevelT"))
        bt.set("w", str(int(bw * PT)))
        bt.set("h", str(int(bh * PT)))
        bt.set("prst", "circle")
    # contour 会让 WPS 打开即崩 —— wps_safe 时不写
    if contour_pt and not wps_safe:
        _srgb(etree.SubElement(sp, _qn("a:contourClr")), "FFFFFF", 0.6)
        cw = etree.SubElement(sp, _qn("a:contourW"))
        cw.set("val", str(int(contour_pt * PT)))
    if material:
        m = etree.SubElement(sp, _qn("a:prstMaterial"))
        m.set("val", material)
    return sp


def _walk_shapes(shapes):
    """递归展开组合 —— 模板里的照片常在组合里，不进去就处理不到。"""
    for sh in shapes:
        try:
            if sh.shape_type == 6:
                yield from _walk_shapes(sh.shapes)
                continue
        except Exception:
            pass
        yield sh


def apply_3d(shape, preset: str, wps_safe: bool = False, scale: float | None = None) -> dict:
    """给一张图（或形状）套立体预设。返回实际用了什么参数，便于记录。"""
    from lxml import etree
    from pptx.oxml.ns import qn as _qn

    if preset not in PRESETS_3D:
        raise KeyError(f"没有预设 {preset!r}，可用：{sorted(PRESETS_3D)}")
    cfg = PRESETS_3D[preset]

    if scale is None:                                  # 按形状大小缩放（相对标定尺寸）
        try:
            short_in = min(shape.width, shape.height) / 914400.0
            scale = max(0.5, min(2.0, short_in / REF_SHORT_IN))
        except Exception:
            scale = 1.0

    spPr = shape._element.find(_qn("p:spPr"))
    if spPr is None:
        raise ValueError("这个形状没有 spPr")

    # 1) 几何：圆角
    geom = spPr.find(_qn("a:prstGeom"))
    if geom is not None and cfg.get("geom") == "roundRect":
        geom.set("prst", "roundRect")
        for c in list(geom):
            geom.remove(c)
        av = etree.SubElement(geom, _qn("a:avLst"))
        gd = etree.SubElement(av, _qn("a:gd"))
        gd.set("name", "adj")
        gd.set("fmla", "val %d" % int(cfg.get("adj", 6500)))

    # 2) effectLst（先清旧的）
    old = spPr.find(_qn("a:effectLst"))
    if old is not None:
        spPr.remove(old)
    lst = etree.Element(_qn("a:effectLst"))
    if cfg.get("inner"):
        b, d, ang, al = cfg["inner"]
        lst.append(_inner_shdw(b * scale, d * scale, ang, al))
    if cfg.get("outer"):
        b, d, ang, al = cfg["outer"]
        lst.append(_outer_shdw(b * scale, d * scale, ang, al))
    if len(lst):
        spPr.append(lst)

    # 3) scene3d / sp3d（顺序必须在 effectLst 之后）
    lat, lon, fov = cfg["cam"] if not isinstance(cfg["cam"], tuple) else cfg["cam"]
    scene = _scene3d(float(lat), float(lon), fov)
    sp3d = _sp3d(cfg["bevel"], cfg.get("material"), cfg.get("contour"), wps_safe)

    for tag, node in (("a:scene3d", scene), ("a:sp3d", sp3d)):
        old = spPr.find(_qn(tag))
        if old is not None:
            spPr.remove(old)
        spPr.append(node)

    return {"preset": preset, "scale": round(scale, 3), "wps_safe": wps_safe,
            "bevel_pt": list(cfg["bevel"]), "contour": None if wps_safe else cfg.get("contour")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PPTX 原生图片效果注入")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="列出支持的效果")

    d = sub.add_parser("demo", help="生成 5 个效果的对照稿")
    d.add_argument("--src", required=True)
    d.add_argument("--out", required=True)
    d.add_argument("--mode", default="ooxml", choices=["ooxml", "com"])

    a = sub.add_parser("apply", help="给成品里的图片加效果")
    a.add_argument("--deck", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--effect", required=True, choices=list(PRESETS))
    a.add_argument("--pages", default="")
    a.add_argument("--mode", default="ooxml", choices=["ooxml", "com"])
    for k in ("radius_pt", "color", "alpha", "blur_pt", "dist_pt", "dir_deg",
              "start_alpha", "end_alpha", "end_pos", "bevel_w_pt", "bevel_h_pt", "depth_pt"):
        a.add_argument(f"--{k.replace('_', '-')}", dest=k, default=None)

    d3 = sub.add_parser("apply3d", help="给成品里的图套立体（3D）预设")
    d3.add_argument("--deck", required=True)
    d3.add_argument("--out", required=True)
    d3.add_argument("--preset", required=True, choices=list(PRESETS_3D))
    d3.add_argument("--shape", default="", help="只处理名字含该串的形状；留空=所有图片")
    d3.add_argument("--pages", default="", help="如 1,3-5；留空=全部")
    d3.add_argument("--wps-safe", dest="wps_safe", action="store_true",
                    help="不写 contour（WPS 打开会崩）")
    d3.add_argument("--scale", type=float, default=None, help="强制缩放系数（默认按图大小自动）")

    c = sub.add_parser("compare", help="ooxml 与 com 的像素比对")
    c.add_argument("--src", required=True)
    c.add_argument("--workdir", default=str(Path(__file__).parent / "out" / "_effectcmp"))

    args = ap.parse_args(argv)

    if args.cmd == "list":
        print(f"effects {len(PRESETS)} 个：")
        for k, v in PRESETS.items():
            print(f"  {k:<12} {json.dumps(v, ensure_ascii=False)}")
        return 0

    if args.cmd == "apply3d":
        prs = Presentation(args.deck)
        want = set()
        if args.pages:
            for part in args.pages.split(","):
                part = part.strip()
                if "-" in part:
                    a0, b0 = part.split("-", 1)
                    want.update(range(int(a0), int(b0) + 1))
                elif part:
                    want.add(int(part))
        report = []
        for i, sl in enumerate(prs.slides, 1):
            if want and i not in want:
                continue
            for sh in _walk_shapes(sl.shapes):
                try:
                    if sh.shape_type != 13:            # 只处理图片
                        continue
                except Exception:
                    continue
                if args.shape and args.shape not in str(sh.name):
                    continue
                info = apply_3d(sh, args.preset, wps_safe=args.wps_safe, scale=args.scale)
                info.update({"page": i, "shape": str(sh.name)})
                report.append(info)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        prs.save(args.out)
        print(json.dumps({"ok": bool(report), "applied": len(report), "items": report},
                         ensure_ascii=False, indent=2))
        return 0 if report else 2

    if args.cmd == "demo":
        print(json.dumps(build_demo(Path(args.src), Path(args.out), args.mode),
                         ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "apply":
        pages = [int(x) for x in args.pages.split(",") if x.strip()] or None
        kw = {k: getattr(args, k) for k in (
            "radius_pt", "color", "alpha", "blur_pt", "dist_pt", "dir_deg",
            "start_alpha", "end_alpha", "end_pos", "bevel_w_pt", "bevel_h_pt", "depth_pt")
            if getattr(args, k) is not None}
        for k in ("radius_pt", "blur_pt", "dist_pt", "dir_deg", "bevel_w_pt",
                  "bevel_h_pt", "depth_pt"):
            if k in kw:
                kw[k] = float(kw[k])
        for k in ("alpha", "start_alpha", "end_alpha", "end_pos"):
            if k in kw:
                kw[k] = float(kw[k])
        print(json.dumps(apply(Path(args.deck), Path(args.out), args.effect, pages,
                               args.mode, **kw), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "compare":
        print(json.dumps(compare(Path(args.src), Path(args.workdir)),
                         ensure_ascii=False, indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
