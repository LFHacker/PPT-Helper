#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""宣讲型专用排版器 + 门禁（speechdeck）。

来历（2026-11-30）：
  宣讲的重点在讲的人身上，PPT 只是衬托。讲到"张大爷把伤员藏进地窖，每天递一碗热小米粥"，
  幕上不该出现那句话 —— 应该是一张地窖/粥碗的图，或者"红薯窖"三个大字。
  但模板只给"框"：没有图、没有大字位 → 框里只能装字 → 装字只能装句子。
  这就是"把宣讲稿搬上屏"的**机械原因**，不是模型偷懒。

  所以本工具做两件事：
    1) build：按 assets/speech_layouts.json 里**我们定死的 5 个配方**重排页面
       （设计权在配方，AI 只填：图 / 主题字 / 引语 / 数字）；
    2) check：反过来验成品是不是真的"衬托" —— 每页必须落在某个配方上、
       文字不许超预算、图页必须有图。**改不了配方，也糊不了门禁。**

用法：
  python speechdeck.py kinds
  python speechdeck.py build --template <已复制好页数的模板.pptx> --plan 13-幕上方案.json \
      --out out/speech.pptx [--fonts 方正北魏楷书_GBK,方正楷体_GBK]
  python speechdeck.py check <deck.pptx> [--strict]

退出码：0 通过 / 2 不通过 / 3 未评估（Pptx 读不了）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).resolve().parent
LAYOUTS = HERE / "speech_layouts.json"

SENT_END = "。！？!?"
POSE_WORDS = ("我们", "大家看", "你想想", "我想说", "同学们")
EMU_IN = 914400


def load_layouts() -> dict:
    if not LAYOUTS.is_file():
        raise SystemExit(f"✗ 缺配方表：{LAYOUTS}")
    return json.loads(LAYOUTS.read_text(encoding="utf-8-sig"))


def rgb(hexstr: str) -> RGBColor:
    return RGBColor.from_string(hexstr.replace("#", "").upper())


# ---------------------------------------------------------------- 基础元素
def _solid(shape, color_hex: str, alpha: int | None = None) -> None:
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(color_hex)
    if alpha is not None:
        # python-pptx 不支持 alpha，直接写 XML（a:alpha 千分比）
        from pptx.oxml.ns import qn
        srgb = shape.fill.fore_color._xFill.find(qn("a:srgbClr"))
        if srgb is not None:
            el = srgb.makeelement(qn("a:alpha"), {"val": str(int(alpha * 1000))})
            srgb.append(el)


def add_rect(slide, spec: dict, color: str, alpha: int | None = None):
    sh = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(spec["x"]), Inches(spec["y"]), Inches(spec["w"]), Inches(spec["h"]))
    sh.line.fill.background()
    sh.shadow.inherit = False
    _solid(sh, color, alpha)
    return sh


def resolve_color(value, pal: dict) -> str:
    """配方里写的是调色板键名（cream/gold/red_deep…），也允许直接写 #RRGGBB。"""
    v = str(value or "white")
    return pal.get(v, v)


def add_text(slide, spec: dict, text: str, font_big: str, font_body: str,
             use_big: bool, pal: dict, align=PP_ALIGN.LEFT):
    tb = slide.shapes.add_textbox(
        Inches(spec["x"]), Inches(spec["y"]), Inches(spec["w"]), Inches(spec["h"]))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    f = run.font
    f.size = Pt(spec.get("pt", 24))
    f.bold = bool(spec.get("bold"))
    f.name = font_big if use_big else font_body
    # 中文字形必须写死 ea/cs 三槽，否则换机跟着主题字体走
    from pptx.oxml.ns import qn
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = rPr.makeelement(qn(tag), {})
            rPr.append(el)
        el.set("typeface", font_big if use_big else font_body)
    f.color.rgb = rgb(resolve_color(spec.get("color"), pal))
    return tb


def resolve_image(rel: str, base: Path) -> Path | None:
    """图片路径解析：绝对路径 → 方案同级 → 方案上一级（项目根）。

    方案文件常放在 <项目>\_demo\ 里，而图在 <项目>\images\ —— 只按同级找会全线"图不存在"。
    """
    if not rel:
        return None
    p = Path(rel)
    if p.is_absolute():
        return p if p.is_file() else None
    for cand in (base / rel, base.parent / rel, Path.cwd() / rel):
        if cand.is_file():
            return cand
    return None


SPPR_ORDER = ["a:xfrm", "a:custGeom", "a:prstGeom", "a:noFill", "a:solidFill",
              "a:gradFill", "a:blipFill", "a:pattFill", "a:grpFill", "a:ln",
              "a:effectLst", "a:effectDag", "a:scene3d", "a:sp3d", "a:extLst"]


def _sort_spPr(shape) -> None:
    """按 schema 顺序重排 spPr 子元素。

    踩过的坑：手工把 a:gradFill 追加到末尾 → 落在 a:ln 之后 → PowerPoint 视为无效，
    整块回退成主题蓝（画面上就是一块蓝底）。填充必须排在 a:ln 之前。
    """
    spPr = shape._element.spPr
    idx = {qn(t): i for i, t in enumerate(SPPR_ORDER)}
    kids = list(spPr)
    kids.sort(key=lambda el: idx.get(el.tag, len(SPPR_ORDER)))
    for el in kids:
        spPr.remove(el)
    for el in kids:
        spPr.append(el)


def add_gradient_scrim(slide, spec: dict, color_hex: str, a_top: int, a_bottom: int):
    """竖向渐变压暗：顶部全透 → 底部 88%。

    两个坑（都实测过）：
    · 用实色块会在画面中间切出一条硬线；
    · 手工往 spPr 末尾追加 gradFill 会破坏子元素顺序，PowerPoint 直接回退成主题蓝。
    所以走 python-pptx 的 gradient() 建结构，再往 gsLst 的 srgbClr 里补 alpha。
    """
    from lxml import etree
    sh = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(spec["x"]), Inches(spec["y"]), Inches(spec["w"]), Inches(spec["h"]))
    sh.line.fill.background()
    sh.shadow.inherit = False
    sh.fill.gradient()
    sh.fill.gradient_angle = 90.0
    stops = sh.fill.gradient_stops
    for st in stops:
        st.color.rgb = rgb(color_hex)
    gsLst = sh._element.spPr.find(qn("a:gradFill")).find(qn("a:gsLst"))
    for gs, a in zip(list(gsLst), (a_top, a_bottom)):
        srgb = gs.find(qn("a:srgbClr"))
        if srgb is None:
            continue
        for old in srgb.findall(qn("a:alpha")):
            srgb.remove(old)
        el = etree.SubElement(srgb, qn("a:alpha"))
        el.set("val", str(int(a * 1000)))
    _sort_spPr(sh)
    return sh


def cover_crop(shape, box_w: float, box_h: float, img_w: float, img_h: float) -> None:
    """把图裁成"铺满并居中裁切"（cover），不留白边。"""
    img_ratio = img_w / img_h
    box_ratio = box_w / box_h
    if img_ratio > box_ratio:          # 图更宽 → 左右裁
        frac = (1 - box_ratio / img_ratio) / 2
        shape.crop_left = frac
        shape.crop_right = frac
    elif img_ratio < box_ratio:        # 图更高 → 上下裁
        frac = (1 - img_ratio / box_ratio) / 2
        shape.crop_top = frac
        shape.crop_bottom = frac


def wipe_content(slide) -> int:
    """只留壳：底部绸带（贴底的窄图）。其余内容全部删掉。"""
    keep, gone = [], 0
    for sh in list(slide.shapes):
        is_ribbon = False
        try:
            if sh.shape_type == 13 and sh.top is not None:      # PICTURE
                top_in = sh.top / EMU_IN
                h_in = (sh.height or 0) / EMU_IN
                w_in = (sh.width or 0) / EMU_IN
                if top_in > 6.4 and h_in < 1.2 and w_in > 11.0:
                    is_ribbon = True
        except Exception:
            pass
        if is_ribbon:
            keep.append(sh)
        else:
            sh._element.getparent().remove(sh._element)
            gone += 1
    # 绸带要压在最上层之外 → 放回底部（先画）
    for sh in keep:
        sh._element.getparent().remove(sh._element)
        slide.shapes._spTree.append(sh._element)
    return gone


# ---------------------------------------------------------------- 5 个配方
def page_figure(slide, page: dict, cfg: dict, pal: dict, fonts: dict, base: Path) -> list[str]:
    warn = []
    L = cfg["layout"]
    img = page.get("image")
    if not img:
        return ["figure 页没有 image —— 满版图页的核心就是那张图"]
    p = resolve_image(img, base)
    if p is None:
        return [f"图不存在：{img}（找过 {base} / {base.parent}）"]
    pic = slide.shapes.add_picture(str(p), Inches(L["image"]["x"]), Inches(L["image"]["y"]),
                                   Inches(L["image"]["w"]), Inches(L["image"]["h"]))
    from PIL import Image
    with Image.open(p) as im:
        iw, ih = im.size
    cover_crop(pic, L["image"]["w"], L["image"]["h"], iw, ih)
    sc = L["scrim"]
    add_rect(slide, sc, resolve_color(sc.get("color"), pal), sc.get("alpha"))
    add_rect(slide, L["rule"], pal["gold"])
    add_text(slide, L["theme_text"], page.get("theme") or "", fonts["big"], fonts["body"], True, pal)
    if page.get("sub"):
        add_text(slide, L["sub_text"], page["sub"], fonts["big"], fonts["body"], False, pal)
    return warn


def page_bigchar(slide, page: dict, cfg: dict, pal: dict, fonts: dict, base: Path) -> list[str]:
    L = cfg["layout"]
    add_rect(slide, L["bg"], pal[L["bg"]["color"]])
    add_text(slide, L["big_text"], page.get("theme") or "", fonts["big"], fonts["body"], True, pal)
    add_rect(slide, L["rule"], pal["gold"])
    if page.get("sub"):
        add_text(slide, L["sub_text"], page["sub"], fonts["big"], fonts["body"], False, pal)
    return []


def page_number(slide, page: dict, cfg: dict, pal: dict, fonts: dict, base: Path) -> list[str]:
    L = cfg["layout"]
    add_rect(slide, L["bg"], pal[L["bg"]["color"]])
    add_text(slide, L["big_text"], str(page.get("number") or page.get("theme") or ""),
             fonts["big"], fonts["body"], True, pal)
    add_rect(slide, L["rule"], pal["gold"])
    if page.get("sub"):
        add_text(slide, L["sub_text"], page["sub"], fonts["big"], fonts["body"], False, pal)
    return []


def page_quote(slide, page: dict, cfg: dict, pal: dict, fonts: dict, base: Path) -> list[str]:
    L = cfg["layout"]
    img = page.get("image")
    if not img:
        return ["quote 页没有 image（左半版是图位）"]
    p = resolve_image(img, base)
    if p is None:
        return [f"图不存在：{img}（找过 {base} / {base.parent}）"]
    pic = slide.shapes.add_picture(str(p), Inches(L["image"]["x"]), Inches(L["image"]["y"]),
                                   Inches(L["image"]["w"]), Inches(L["image"]["h"]))
    from PIL import Image
    with Image.open(p) as im:
        iw, ih = im.size
    cover_crop(pic, L["image"]["w"], L["image"]["h"], iw, ih)
    add_rect(slide, L["panel"], pal[L["panel"]["color"]])
    add_text(slide, L["quote_text"], "“" + (page.get("quote") or "") + "”",
             fonts["big"], fonts["body"], False, pal)
    if page.get("sub"):
        add_text(slide, L["sub_text"], page["sub"], fonts["big"], fonts["body"], False, pal)
    return []


PAGE_IMPL = {"figure": page_figure, "bigchar": page_bigchar,
             "number": page_number, "quote": page_quote}


def finish_page(slide, cfg: dict, pal: dict, fonts: dict, page_no: int, kind: str = "") -> None:
    """收口：①底部绸带（模板壳）回到最上层，不被底色/压暗盖住；
       ②右下角页码 —— 整本连续性的最低保障。"""
    ribbon = None
    for sh in slide.shapes:
        try:
            if sh.shape_type == 13 and sh.top is not None:
                if sh.top / EMU_IN > 6.4 and (sh.height or 0) / EMU_IN < 1.2 \
                        and (sh.width or 0) / EMU_IN > 11.0:
                    ribbon = sh
        except Exception:
            pass
    if ribbon is not None:
        ribbon._element.getparent().remove(ribbon._element)
        slide.shapes._spTree.append(ribbon._element)
    # 生成器签名：不可见的 1x1 矩形，alt 文本记录页型。
    # 为什么不用自报字段：content_bound 那种"自己写 true"的字段已经被证明可以填对而做错；
    # 这个标记由**生成它的工具**写入，人改不了语义（改了 check 会判不认识）。
    tag = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Emu(1), Emu(1))
    tag.fill.background()
    tag.line.fill.background()
    tag.name = "speechkind"
    tag._element.nvSpPr.cNvPr.set("descr", f"SPEECHKIND:{kind}")
    pn = (cfg.get("layout") or {}).get("pageno")
    if pn:
        add_text(slide, pn, f"{page_no:02d}", fonts["body"], fonts["body"], False, pal,
                 align=PP_ALIGN.RIGHT)


# ---------------------------------------------------------------- 命令：build
def cmd_build(args) -> int:
    lay = load_layouts()
    plan_path = Path(args.plan)
    plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    base = plan_path.parent
    pal = {k: v for k, v in lay["palette"].items()}
    fonts = {"big": lay["roles"]["big"], "body": lay["roles"]["body"]}
    if args.fonts:
        b, _, o = args.fonts.partition(",")
        fonts["big"], fonts["body"] = b.strip(), (o.strip() or b.strip())

    tpl = args.template or plan.get("template")
    out = args.out or plan.get("out")
    if not tpl or not out:
        print("缺 --template 或 --out", file=sys.stderr)
        return 1
    prs = Presentation(tpl)
    pages = plan.get("pages") or []
    if len(pages) > len(prs.slides):
        print(f"计划 {len(pages)} 页 > 模板 {len(prs.slides)} 页：先把模板页复制够再 build", file=sys.stderr)
        return 1

    problems = []
    for i, (page, slide) in enumerate(zip(pages, prs.slides), 1):
        kind = page.get("kind") or ""
        label = f"P{i:02d}"
        if kind == "transition" or (lay["kinds"].get(kind) or {}).get("keep_template"):
            if page.get("title"):
                pass  # 过渡页保留模板原样，只在需要时另做
            continue
        cfg = lay["kinds"].get(kind)
        if not cfg:
            problems.append(f"{label} 未知页型 {kind!r}（可选：{'/'.join(lay['kinds'])}）")
            continue
        wipe_content(slide)
        problems += [f"{label} {m}" for m in PAGE_IMPL[kind](slide, page, cfg, pal, fonts, base)]
        finish_page(slide, cfg, pal, fonts, i, kind)
        if page.get("notes"):
            slide.notes_slide.notes_text_frame.text = page["notes"]

    prs.save(out)
    for p in problems:
        print(f"  ✗ {p}", file=sys.stderr)
    print(f"已生成：{out}（{len(pages)} 页）" + (f"，{len(problems)} 处问题" if problems else ""))
    return 2 if problems else 0


# ---------------------------------------------------------------- 命令：check
def read_marker(slide) -> str | None:
    """读生成器签名：speechdeck 在收口时写入的不可见标记。

    为什么不用"自报字段"：content_bound 那种自己写 true 的字段已被证明
    可以填对而做错（96% 几何同构却自报 29% 容器）。签名由**生成它的工具**
    写入，语义改了就判不出来 —— 至少不会假装通过。
    """
    for sh in slide.shapes:
        try:
            if sh.name == "speechkind":
                d = sh._element.nvSpPr.cNvPr.get("descr") or ""
                if d.startswith("SPEECHKIND:"):
                    return d.split(":", 1)[1] or None
        except Exception:
            pass
    return None


def measure(slide) -> dict:
    """量一页：总字数、最大字、是否有满版图。全部量几何/字号，不读自报字段。"""
    lay = load_layouts()
    W, H = lay["canvas"]["w_in"], lay["canvas"]["h_in"]
    chars, biggest_pt, biggest_txt = 0, 0.0, ""
    all_text, has_cover = [], False
    for sh in slide.shapes:
        try:
            if sh.shape_type == 13 and sh.width and sh.height:
                if (sh.width / EMU_IN) >= W * 0.8 and (sh.height / EMU_IN) >= H * 0.8:
                    has_cover = True
            if getattr(sh, "has_text_frame", False):
                t = sh.text_frame.text.strip()
                if not t:
                    continue
                all_text.append(t)
                chars += len(t)
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        pt = r.font.size.pt if r.font.size else 0
                        if pt > biggest_pt:
                            biggest_pt, biggest_txt = pt, t
        except Exception:
            pass
    return {"chars": chars, "biggest_pt": biggest_pt, "biggest_txt": biggest_txt,
            "all_text": " ".join(all_text), "has_cover": has_cover}


def cmd_check(args) -> int:
    lay = load_layouts()
    deck = Path(args.deck)
    if not deck.is_file():
        print(f"  ✗ 找不到 {deck}")
        return 3
    prs = Presentation(str(deck))
    errors, warns = [], []
    marked = 0
    for i, slide in enumerate(prs.slides, 1):
        kind = read_marker(slide)
        m = measure(slide)
        if not kind:
            warns.append(f"[第{i}页] 没有生成器签名（不是 speechdeck 生成的页）—— 未评估")
            print(f"  第{i:>2}页  {'未评估':<10} 最大字 {m['biggest_pt']:>5.0f}pt  文字 {m['chars']:>3} 字")
            continue
        marked += 1
        cfg = lay["kinds"].get(kind)
        print(f"  第{i:>2}页  {kind:<10} 最大字 {m['biggest_pt']:>5.0f}pt  文字 {m['chars']:>3} 字")
        if not cfg:
            errors.append(f"[第{i}页] 页型签名 {kind!r} 不在配方表里（签名被人改过？）")
            continue
        theme_len = len(m["biggest_txt"].strip())
        if theme_len > cfg["theme_budget"]:
            errors.append(f"[第{i}页] {kind} 的主字 {theme_len} 字，超上限 {cfg['theme_budget']} 字"
                          f" —— 主字是『一个东西的名字』，不是一句话：{m['biggest_txt'][:24]}")
        if m["chars"] > cfg["total_budget"]:
            errors.append(f"[第{i}页] {kind} 整页 {m['chars']} 字，超上限 {cfg['total_budget']} 字"
                          f" —— 宣讲页文字只是标签，信息归讲者的嘴")
        if kind != "quote":
            hit = [c for c in SENT_END if c in m["all_text"]]
            if hit:
                errors.append(f"[第{i}页] {kind} 页出现句末标点 {''.join(hit)!r}"
                              f" —— 完整句只能留在 quote 页（真原话）")
            pose = [w for w in POSE_WORDS if w in m["all_text"]]
            if pose:
                errors.append(f"[第{i}页] 出现讲者姿态词 {'/'.join(pose)} —— 这些话归嘴，不上屏")
        if cfg.get("must_have_image") and not m["has_cover"]:
            errors.append(f"[第{i}页] {kind} 页必须有满版图，实际没有（图位空着就是框+字）")

    for w in warns:
        print(f"  · {w}")
    for e in errors:
        print(f"  ✗ {e}")
    if errors:
        print(f"宣讲页型未通过（{len(errors)} 项）")
        return 2
    if marked == 0:
        print("未评估：这本不是 speechdeck 生成的，没有任何页型签名")
        return 3
    print(f"宣讲页型通过（{marked} 页有签名）")
    return 0


def cmd_kinds(args) -> int:
    lay = load_layouts()
    print(f"画布 {lay['canvas']['w_in']}×{lay['canvas']['h_in']} 英寸　"
          f"大标题 {lay['roles']['big']}　正文 {lay['roles']['body']}\n")
    for name, cfg in lay["kinds"].items():
        print(f"  {name:<11} {cfg['what']}")
        print(f"  {'':<11} 文字预算 {cfg['text_budget']} 字"
              f"{'；必须有图' if cfg.get('must_have_image') else ''}"
              f"{'；保留模板原样' if cfg.get('keep_template') else ''}")
        print(f"  {'':<11} 判据：{cfg['tell']}\n")
    print("禁用：")
    for b in lay["bans"]:
        print(f"  · {b}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="宣讲型专用排版器 / 门禁")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="按 5 个配方重排页面")
    b.add_argument("--template", help="已复制好页数的模板 pptx（pages 数 ≥ plan 页数）")
    b.add_argument("--plan", required=True, help="13-幕上方案.json")
    b.add_argument("--out", help="输出 pptx")
    b.add_argument("--fonts", help="大标题字体,正文字体")
    b.set_defaults(func=cmd_build)

    c = sub.add_parser("check", help="验成品是不是'衬托'")
    c.add_argument("deck")
    c.add_argument("--strict", action="store_true")
    c.set_defaults(func=cmd_check)

    k = sub.add_parser("kinds", help="列出 5 个配方")
    k.set_defaults(func=cmd_kinds)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())