#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""template_build —— 以模板页为基底的生产引擎（技能包内置）

设计原则（为什么必须这样）：
  * 模板的 `slideMaster / theme / media / rels` 一律不动，只做三件事：
    选中哪些模板页 → 按顺序保留它们 → 在页内替换文字与图片、删掉多余元素。
  * **禁止从零新建页面**。自建页面会丢掉母版、配色、装饰与版式节奏，
    成品必然"模板被改废 + 一股 AI 味"。

子命令：
  dump   列出模板每一页的结构（页号、元素名、文字预览、图片 rId）
  build  按 plan.json 生成成品
  check  保真自检：主题/母版/媒体是否仍在，每页元素数是否与源模板页同构

退出码：0 通过；2 有问题（会逐条打印）；1 用法/IO 错误

plan.json 结构：
{
  "template": "<模板.pptx>",
  "out": "<输出.pptx>",
  "fonts": {"title": "方正北魏楷书_GBK", "sub": "华文新魏", "body": "方正楷体_GBK"},
  "pages": [
    {"tpl": 3,
     "text": {"标题 1": {"p": ["第一行", "第二行"], "pt": 32, "color": "FFFFFF"}},
     "img":  {"rId4": "images/photo_a.jpg"},
     "drop": ["装饰形状 3"],
     "move": {"副标题 2": [1.2, 3.4]},
     "notes": "口播稿"}
  ]
}
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.util import Pt

EMU = 914400.0
FLOOR_PT = 14.0


# ------------------------------------------------------------------ 基础
def iter_shapes(shapes):
    """递归展开组合形状。"""
    for sh in shapes:
        try:
            st = sh.shape_type
        except NotImplementedError:
            st = None
        if st == 6 and hasattr(sh, "shapes"):
            yield from iter_shapes(sh.shapes)
            continue
        yield sh


def shape_keys(slide):
    """按文档顺序生成 名称 -> 形状（同名用 #2/#3 区分），与 PPT 里看到的一致。"""
    seen, out = {}, []
    for sh in iter_shapes(slide.shapes):
        k = sh.name or "shape"
        seen[k] = seen.get(k, 0) + 1
        key = k if seen[k] == 1 else f"{k}#{seen[k]}"
        out.append((key, sh))
    return out


def set_paragraphs(text_frame, new_paras):
    """替换段落文字，保留第一个 run 的字体格式（不破坏模板排版）。"""
    paras = text_frame.paragraphs
    if not paras:
        return
    if len(new_paras) > len(paras):
        last = paras[-1]._p
        for _ in range(len(new_paras) - len(paras)):
            newp = copy.deepcopy(last)
            last.addnext(newp)
            last = newp
        paras = text_frame.paragraphs
    for i, txt in enumerate(new_paras):
        p = paras[i]
        runs = p.runs
        if runs:
            runs[0].text = str(txt)
            for r in runs[1:]:
                r._r.getparent().remove(r._r)
        else:
            p.add_run().text = str(txt)
    for i in range(len(new_paras), len(paras)):
        for r in paras[i].runs:
            r.text = ""


def set_size(shape, pt):
    for p in shape.text_frame.paragraphs:
        for r in p.runs:
            if r.text.strip():
                r.font.size = Pt(pt)


def set_color(shape, hexrgb):
    rgb = RGBColor.from_string(hexrgb.lstrip("#"))
    for p in shape.text_frame.paragraphs:
        for r in p.runs:
            if r.text.strip():
                r.font.color.rgb = rgb


def replace_image(slide, r_id, path):
    """替换已有图片关系的二进制，几何/裁剪/蒙版全部保留。"""
    rel = slide.part.rels[r_id]
    part = rel.target_part
    with open(path, "rb") as fh:
        data = fh.read()
    part._blob = data
    return len(data)


def add_notes(slide, text):
    if text:
        slide.notes_slide.notes_text_frame.text = text


def raise_small_body(prs, floor=FLOOR_PT):
    """投影上小于 floor 点的正文是糊的（标杆最小 14pt）。"""
    n = 0
    for slide in prs.slides:
        for sh in iter_shapes(slide.shapes):
            if not getattr(sh, "has_text_frame", False):
                continue
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    if not r.text.strip() or not r.font.size:
                        continue
                    if r.font.size.pt < floor:
                        r.font.size = Pt(floor)
                        n += 1
    return n


def apply_fonts(prs, fonts):
    """三档字体：每页最大字号=大标题体，其余按 20pt 分界。"""
    f_title = fonts.get("title")
    f_sub = fonts.get("sub") or f_title
    f_body = fonts.get("body") or f_sub
    report = []
    for idx, slide in enumerate(prs.slides, 1):
        runs = []
        for sh in iter_shapes(slide.shapes):
            if not getattr(sh, "has_text_frame", False):
                continue
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    if not r.text.strip():
                        continue
                    sz = r.font.size.pt if r.font.size else 0
                    runs.append((sz, r))
        if not runs:
            continue
        mx = max(r[0] for r in runs)
        for sz, r in runs:
            fam = f_title if sz >= mx - 0.6 else (f_sub if sz >= 20 else f_body)
            if not fam:
                continue
            r.font.name = fam
            r_pr = r._r.get_or_add_rPr()
            for tag in ("a:ea", "a:cs"):
                el = r_pr.find(qn(tag))
                if el is None:
                    el = r_pr.makeelement(qn(tag), {})
                    r_pr.append(el)
                el.set("typeface", fam)
        report.append((idx, round(mx, 1)))
    return report


def reorder_slides(prs, keep_tpl_order):
    """只保留 keep_tpl_order 指定的原始页号，并按其顺序重排。"""
    sld_id_lst = prs.slides._sldIdLst
    ids = list(sld_id_lst)
    wanted = set(keep_tpl_order)
    for i in range(len(ids) - 1, -1, -1):
        if (i + 1) not in wanted:
            r_id = ids[i].get(qn("r:id"))
            prs.part.drop_rel(r_id)
            sld_id_lst.remove(ids[i])
    ids = list(sld_id_lst)
    if len(ids) != len(keep_tpl_order):
        raise RuntimeError(f"保留页数不符：模板剩 {len(ids)}，计划要 {len(keep_tpl_order)}")
    survivors = sorted(wanted)
    by_tpl = {tpl: el for tpl, el in zip(survivors, ids)}
    for el in list(ids):
        sld_id_lst.remove(el)
    for tpl in keep_tpl_order:
        sld_id_lst.append(by_tpl[tpl])


# ------------------------------------------------------------------ 子命令
def cmd_dump(args):
    prs = Presentation(args.template)
    pages = []
    for idx, slide in enumerate(prs.slides, 1):
        shapes = []
        for key, sh in shape_keys(slide):
            item = {
                "key": key,
                "type": str(sh.shape_type),
                "name": sh.name,
            }
            if getattr(sh, "has_text_frame", False):
                txt = sh.text_frame.text.strip()
                item["text"] = txt[:80]
                item["paras"] = len(sh.text_frame.paragraphs)
                sizes = [r.font.size.pt for p in sh.text_frame.paragraphs
                         for r in p.runs if r.font.size]
                if sizes:
                    item["max_pt"] = round(max(sizes), 1)
            shapes.append(item)
        imgs = []
        for r_id, rel in slide.part.rels.items():
            if "image" in rel.reltype:
                imgs.append({"rId": r_id, "target": os.path.basename(rel.target_ref)})
        pages.append({
            "tpl": idx,
            "layout": slide.slide_layout.name,
            "shapes": shapes,
            "images": imgs,
            "notes": (slide.notes_slide.notes_text_frame.text.strip()[:120]
                      if slide.has_notes_slide else ""),
        })
    data = {"template": str(Path(args.template).resolve()), "slide_count": len(pages), "pages": pages}
    out = Path(args.out or "template_inventory.json")
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"页数 {len(pages)} -> {out}")
    for pg in pages:
        kinds = {}
        for s in pg["shapes"]:
            kinds[s["type"]] = kinds.get(s["type"], 0) + 1
        print(f"  P{pg['tpl']:02d} [{pg['layout']}] 元素 {len(pg['shapes']):2d} 图 {len(pg['images'])} "
              + " ".join(f"{k}×{v}" for k, v in kinds.items()))
    return 0


def cmd_build(args):
    plan_path = Path(args.plan)
    plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    base = plan_path.parent

    tpl = args.template or plan.get("template")
    out = args.out or plan.get("out")
    if not tpl or not out:
        print("缺少 template / out", file=sys.stderr)
        return 1
    if not Path(tpl).is_file():
        print(f"模板不存在：{tpl}", file=sys.stderr)
        return 1

    pages = plan.get("pages") or []
    if not pages:
        print("plan 里没有 pages", file=sys.stderr)
        return 1

    prs = Presentation(tpl)
    total = len(prs.slides)
    order = [int(p["tpl"]) for p in pages]
    bad = [p for p in order if p < 1 or p > total]
    if bad:
        print(f"页号越界：{bad}（模板共 {total} 页）", file=sys.stderr)
        return 1

    reorder_slides(prs, order)

    problems = []
    for out_no, (pg, slide) in enumerate(zip(pages, prs.slides), 1):
        keys = dict(shape_keys(slide))
        for key, item in (pg.get("text") or {}).items():
            if key not in keys:
                problems.append(f"P{out_no:02d} 找不到元素 {key!r}（模板页 {pg['tpl']}）")
                continue
            sh = keys[key]
            if not getattr(sh, "has_text_frame", False):
                problems.append(f"P{out_no:02d} {key!r} 不是文本框")
                continue
            set_paragraphs(sh.text_frame, item.get("p") or [])
            if item.get("pt"):
                set_size(sh, item["pt"])
            if item.get("color"):
                set_color(sh, item["color"])
        for key, pt in (pg.get("size") or {}).items():
            if key in keys:
                set_size(keys[key], pt)
        for key, (tx, ty) in (pg.get("move") or {}).items():
            if key in keys:
                if tx is not None:
                    keys[key].left = int(tx * EMU)
                if ty is not None:
                    keys[key].top = int(ty * EMU)
        for key in (pg.get("drop") or []):
            if key in keys:
                el = keys[key]._element
                el.getparent().remove(el)
            else:
                problems.append(f"P{out_no:02d} 无法删除 {key!r}")
        for r_id, fn in (pg.get("img") or {}).items():
            path = fn if os.path.isabs(fn) else str(base / fn)
            if not os.path.isfile(path):
                problems.append(f"P{out_no:02d} 图片不存在：{path}")
                continue
            try:
                replace_image(slide, r_id, path)
            except KeyError:
                problems.append(f"P{out_no:02d} 没有图片关系 {r_id}")
        add_notes(slide, pg.get("notes", ""))

    if problems:
        print("!! 有问题：")
        for x in problems:
            print("   " + x)
        return 2

    floor_fixed = raise_small_body(prs)
    font_report = apply_fonts(prs, plan.get("fonts") or {})

    Path(out).parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    print(f"已生成 {out}")
    print(f"  页数 {len(prs.slides)}  （来自模板 {total} 页，选 {len(order)} 页）")
    if floor_fixed:
        print(f"  正文最小字号抬到 {FLOOR_PT}pt：{floor_fixed} 处")
    if font_report:
        print("  每页最大字号：" + ", ".join(f"P{i}:{pt}" for i, pt in font_report))
    return 0


def cmd_check(args):
    """保真自检：成品必须仍是"同一份模板"的产物。"""
    tpl = Presentation(args.template)
    deck = Presentation(args.deck)

    def sig(prs):
        return {
            "masters": len(prs.slide_masters),
            "layouts": sum(len(m.slide_layouts) for m in prs.slide_masters),
            "theme": [m.part.package is not None for m in prs.slide_masters],
            "media": sorted({p.partname.split("/")[-1] for p in prs.part.package.iter_parts()
                             if "media" in str(p.partname)}),
        }

    st, sd = sig(tpl), sig(deck)
    issues, notes = [], []

    if sd["masters"] < st["masters"]:
        issues.append(f"母版丢失：模板 {st['masters']} → 成品 {sd['masters']}")
    if sd["layouts"] < st["layouts"]:
        issues.append(f"版式丢失：模板 {st['layouts']} → 成品 {sd['layouts']}")

    # 图片比对：只看**所选模板页**本来有没有图，避免"选了两页纯文字页"被误判
    want_pages = list(args.pages or [])
    expected_imgs = 0
    if want_pages:
        tpl_list = list(tpl.slides)
        for n in want_pages:
            if 1 <= n <= len(tpl_list):
                expected_imgs += sum(1 for rel in tpl_list[n - 1].part.rels.values()
                                     if "image" in rel.reltype)
        if expected_imgs > 0 and not sd["media"]:
            issues.append(f"所选模板页共有 {expected_imgs} 张图，成品里一张都没有（媒体被丢弃）")
    elif not sd["media"] and st["media"]:
        notes.append("成品无图片：若本单确实不需要配图可忽略")

    # 每页元素数 vs 源模板页
    tpl_shapes = {}
    for idx, slide in enumerate(tpl.slides, 1):
        tpl_shapes[idx] = len(list(iter_shapes(slide.shapes)))

    totals = []
    for pg in (args.pages or []):
        totals.append(pg)
    page_report = []
    for i, slide in enumerate(deck.slides, 1):
        n = len(list(iter_shapes(slide.shapes)))
        src = totals[i - 1] if i - 1 < len(totals) else None
        page_report.append({"page": i, "shapes": n, "tpl_page": src,
                            "tpl_shapes": tpl_shapes.get(src) if src else None})
        if src and src in tpl_shapes:
            base = tpl_shapes[src]
            if base and n < base * 0.5:
                issues.append(f"P{i:02d} 元素数骤降：模板第 {src} 页 {base} → 成品 {n}"
                              f"（可能整页重画了）")
    lost_text = 0
    for slide in deck.slides:
        has_text = any(getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip()
                       for sh in iter_shapes(slide.shapes))
        if not has_text:
            lost_text += 1
    if lost_text:
        notes.append(f"{lost_text} 页没有任何文字")

    print(json.dumps({
        "ok": not issues,
        "template": str(tpl_path(args)),
        "deck": str(args.deck),
        "masters": sd["masters"],
        "layouts": sd["layouts"],
        "media_count": len(sd["media"]),
        "pages": page_report,
        "issues": issues,
        "notes": notes,
    }, ensure_ascii=False, indent=2))
    return 0 if not issues else 2


def tpl_path(args):
    return Path(args.template)


def main(argv=None):
    ap = argparse.ArgumentParser(description="以模板页为基底生成 PPT（技能包内置引擎）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("dump", help="列出模板每页结构")
    d.add_argument("--template", required=True)
    d.add_argument("--out", default="template_inventory.json")
    d.set_defaults(func=cmd_dump)

    b = sub.add_parser("build", help="按 plan.json 生成成品")
    b.add_argument("--plan", required=True)
    b.add_argument("--template")
    b.add_argument("--out")
    b.set_defaults(func=cmd_build)

    c = sub.add_parser("check", help="保真自检")
    c.add_argument("--deck", required=True)
    c.add_argument("--template", required=True)
    c.add_argument("--pages", type=int, nargs="*", help="成品的每页对应的模板页号（按顺序）")
    c.set_defaults(func=cmd_check)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001
        print(f"[template_build] 失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
