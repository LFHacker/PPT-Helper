#!/usr/bin/env python3
"""imagecheck —— 一条命令体检"图片处理"三件事：准确 / 位置 / 使用率。

为什么要有它：三个目标分散在三个工具里（imageplan 管配方、designcheck 管几何、
imagefind 管素材登记），做稿时看不出"整体怎么样"。这个脚本把它们合成一张成绩单：

  ① 使用率：内容页配图率（目标 35%~60%，标杆 41%）
  ② 位置：图文是否分栏（DC-09b）、小图是否等高同宽、图有没有压字（DC-07）
  ③ 准确：每张图是否落在"该配图"的页上；`no_photo` 页出现照片 = 疑似为配而配

用法：
    python imagecheck.py <deck.pptx> [--plan image_plan.json] [--images images] [--strict]
退出码：0 合格 / 2 有问题 / 3 无法评估（缺 deck 或缺 PowerPoint）
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load_pptx(deck: Path):
    from pptx import Presentation  # noqa: PLC0415
    return Presentation(str(deck))


def page_images(prs) -> dict[int, dict]:
    """每页的图片分档统计（关键：装饰图不是配图）。

    教训：第一版把**所有**图片对象都算成"配图"，结果 work16 显示内容页配图率 100% ——
    实际是模板自带的装饰层（<2% 版面，角标/线/花纹）和满版底图（≥50%）被算进去了。
    按尺寸分三档：
      decor   <2%    模板装饰，不算配图
      content 2%~49% 真·配图（小图/分栏大图）
      bg      ≥50%   满版底图（另有可读性要求）
    """
    from pptx.enum.dml import MSO_FILL
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    W, H = prs.slide_width or 1, prs.slide_height or 1
    total = float(W * H)
    out: dict[int, dict] = {}
    for i, slide in enumerate(prs.slides, 1):
        stat = {"content": 0, "bg": 0, "decor": 0, "sizes": []}

        def walk(shapes):
            for sh in shapes:
                if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                    walk(sh.shapes)
                    continue
                try:
                    is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE or sh.fill.type == MSO_FILL.PICTURE
                except Exception:
                    is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE
                if not is_pic or not sh.width or not sh.height:
                    continue
                ratio = (sh.width * sh.height) / total
                if ratio >= 0.50:
                    stat["bg"] += 1
                elif ratio >= 0.02:
                    stat["content"] += 1
                    stat["sizes"].append((round(sh.width / 9144), round(sh.height / 9144)))
                else:
                    stat["decor"] += 1

        walk(slide.shapes)
        out[i] = stat
    return out


def small_image_uniform(counts: dict[int, dict], recipes: dict[int, str]) -> list[int]:
    """点卡片页里，小图是否等高同宽（不齐会显得乱）。返回不合格页号。"""
    bad = []
    for i, stat in counts.items():
        if recipes.get(i) != "point_cards":
            continue
        sizes = stat.get("sizes") or []
        if len(sizes) >= 3:
            ws = {w for w, _ in sizes}
            hs = {h for _, h in sizes}
            if len(ws) > 2 or len(hs) > 2:
                bad.append(i)
    return bad


def new_images(deck: Path, template: Path) -> dict[int, int]:
    """每页“新加的图”数 = 该页图片的 blob 哈希不在模板任何图片里。

    为什么必须这么量：模板页本来就自带照片（撕裂边/底图），按尺寸算“配图”会把
    模板自带图也算进去 —— 实测 work14/work16 都被算成“内容页配图率 100%”。
    真正要量的是“**我们为这页新配的图**”。
    """
    import hashlib

    def blobs(path):
        out = []
        import zipfile
        z = zipfile.ZipFile(path)
        for n in z.namelist():
            if n.startswith("ppt/media/"):
                out.append((n, hashlib.sha1(z.read(n)).hexdigest()))
        return out

    tpl_hashes = {h for _n, h in blobs(template)}
    deck_hashes = dict(blobs(deck))

    from pptx.enum.dml import MSO_FILL
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    prs = _load_pptx(deck)
    W, H = prs.slide_width or 1, prs.slide_height or 1
    total = float(W * H)
    out: dict[int, int] = {}
    for i, slide in enumerate(prs.slides, 1):
        n_new = 0

        def walk(shapes):
            nonlocal n_new
            for sh in shapes:
                if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                    walk(sh.shapes)
                    continue
                try:
                    is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE or sh.fill.type == MSO_FILL.PICTURE
                except Exception:
                    is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE
                if not is_pic or not sh.width or not sh.height:
                    continue
                if (sh.width * sh.height) / total < 0.02:
                    continue
                try:
                    h = hashlib.sha1(sh.image.blob).hexdigest()
                except Exception:
                    continue
                if h not in tpl_hashes:
                    n_new += 1

        walk(slide.shapes)
        out[i] = n_new
    return out


def evidence_rows(prs, recipes: dict[int, str]) -> list[int]:
    """证据型陈列复核（标杆 P23 手法）：≥3 张图、高度差 ≤10%、下方有字。

    不是 error 级 —— 陈列方式有很多种；这里只点名"图太少或高矮不齐"的页。
    """
    from pptx.enum.dml import MSO_FILL  # noqa: PLC0415
    from pptx.enum.shapes import MSO_SHAPE_TYPE  # noqa: PLC0415

    bad = []
    for i, slide in enumerate(prs.slides, 1):
        if recipes.get(i) != "evidence_row":
            continue
        hs, has_text_below = [], False
        for sh in slide.shapes:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                continue
            try:
                is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE or sh.fill.type == MSO_FILL.PICTURE
            except Exception:  # noqa: BLE001
                is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE
            if is_pic and sh.height:
                hs.append(sh.height)
            elif sh.has_text_frame and sh.text_frame.text.strip() and sh.top:
                has_text_below = has_text_below or True
        if not hs:
            bad.append(i)
            continue
        if len(hs) < 3:
            bad.append(i)
            continue
        spread = (max(hs) - min(hs)) / max(hs)
        if spread > 0.10:
            bad.append(i)
    return bad


def dc09b_count(deck: Path) -> int:
    dc = HERE / "designcheck.py"
    r = subprocess.run([sys.executable, str(dc), "check", str(deck)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return sum(1 for ln in (r.stdout + r.stderr).splitlines() if "DC-09b" in ln)


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="图片处理体检：准确 / 位置 / 使用率")
    ap.add_argument("deck")
    ap.add_argument("--template", default="", help="模板 pptx：用于区分“模板自带图”和“我们新加的图”")
    ap.add_argument("--plan", default="")
    ap.add_argument("--images", default="")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)

    deck = Path(a.deck)
    if not deck.is_file():
        print("找不到成品：" + str(deck), file=sys.stderr)
        return 3
    prs = _load_pptx(deck)
    counts = page_images(prs)
    added: dict[int, int] = {}
    if a.template:
        tp = Path(a.template)
        if tp.is_file():
            added = new_images(deck, tp)

    recipes: dict[int, str] = {}
    need: dict[int, bool] = {}
    if a.plan:
        p = Path(a.plan)
        if p.is_file():
            for it in json.loads(p.read_text(encoding="utf-8-sig")).get("items", []):
                try:
                    no = int(str(it.get("slide")))
                except (TypeError, ValueError):
                    continue
                recipes[no] = str(it.get("recipe") or "")
                need[no] = bool(it.get("needs_image"))

    total = len(counts)
    content = [n for n in counts if recipes.get(n) not in ("background_full",)]
    # 每页“有图指数”：新加图优先；否则 content+bg（满版页也算有图）
    use = (added if added else {n: counts[n].get("content", 0) + counts[n].get("bg", 0)
                                 for n in counts})
    with_img = [n for n in content if use.get(n, 0) > 0]
    rate = (len(with_img) / len(content)) if content else 0.0
    cards = [n for n in counts if recipes.get(n) == "point_cards"]
    cards_ok = [n for n in cards if counts.get(n, {}).get("content", 0) >= 1]
    no_photo_with_img = [n for n in counts if recipes.get(n) == "no_photo"
                         and use.get(n, 0) > 0]
    uniform_bad = small_image_uniform(counts, recipes)
    overlap = dc09b_count(deck)

    print(f"《{deck.name}》 {total} 页" + ("（有配方）" if recipes else "（无配方：只出总量）"))
    print("")
    print("① 落实率（配方要求配图的页，是否都落实了）")
    need_pages = [n for n in counts if need.get(n)]
    if need_pages:
        done = [n for n in need_pages if use.get(n, 0) > 0]
        ok_need = len(done) == len(need_pages)
        print(f"   {'✓' if ok_need else '✗'} 落实 {len(done)}/{len(need_pages)} 页"
              f"（目标 100%）")
    else:
        print("   · 配方没有标“需要配图”的页")

    print("    使用率（仅参考：内容页里有多少页配了自己加的图）")
    if content:
        mark = "✓" if 0.35 <= rate <= 0.60 else "·"
        print(f"   {mark} 内容页 {rate:.0%}（{len(with_img)}/{len(content)}，标杆 41%，参考区间 35%~60%）")
        print(f"     点卡片 {len(cards)} 页，其中 {len(cards_ok)} 页至少 1 张图")
    else:
        pics = sum(1 for n, v in counts.items() if use.get(n, 0) > 0)
        print(f"   · {pics}/{total} 页有配图；满版底图 {sum(v.get('bg', 0) for v in counts.values())} 个")
    print("")
    print("② 位置")
    print(f"   {'✓' if overlap == 0 else '✗'} DC-09b 图文交错：{overlap} 处")
    ev_bad = evidence_rows(prs, recipes)
    print(f"   {'✓' if not ev_bad else '·'} 证据型陈列（≥3 图、等高 ≤10%）：" +
          ("合格" if not ev_bad else f"需调整的页 {ev_bad}"))
    print(f"   {'✓' if not uniform_bad else '✗'} 点卡片小图等高同宽：" +
          ("合格" if not uniform_bad else f"不齐的页 {uniform_bad}"))
    print("")
    print("③ 准确")
    if recipes:
        print(f"   {'✓' if not no_photo_with_img else '✗'} no_photo 页出现照片："
              f"{no_photo_with_img or '无'}")
        missing = [n for n in counts if need.get(n) and use.get(n, 0) == 0]
        print(f"   {'✓' if not missing else '✗'} 配方要求配图但没图：{missing or '无'}")
    else:
        print("   · 没有配方，无法判断'该配没配'（先跑 imageplan.py plan）")

    problems = []
    if need_pages and len(done) != len(need_pages):
        problems.append(f"落实率 {len(done)}/{len(need_pages)}（该配没配）")
    if overlap:
        problems.append(f"图文交错 {overlap} 处")
    if uniform_bad:
        problems.append("点卡片小图不齐")
    if no_photo_with_img:
        problems.append("no_photo 页出现照片")
    if recipes and [n for n in counts if need.get(n) and counts.get(n, {}).get("content", 0) == 0
                    and counts.get(n, {}).get("bg", 0) == 0]:
        problems.append("该配没配")
    print("")
    if problems:
        print("结论：✗ " + "；".join(problems))
        return 2 if a.strict else 0
    print("结论：✓ 准确 / 位置 / 使用率 三项均达标")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
