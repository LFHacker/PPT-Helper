#!/usr/bin/env python3
"""imageplan —— 把"每页怎么用图"变成可执行的配方（不是判据，是配料单）。

为什么需要它（自建包的真实缺陷）：`imagefind necessity` 只回答"该不该有图"，
但**不回答"怎么摆"**。同一份蓝图，一次出 1 张图、一次出 7 张图，全看临场发挥 ——
这正是用户说的"不会用图片"。

本工具按内容自动分配**配方**（recipe），并给出每页的图数量、尺寸区间、检索词，
产出 `image_plan.json` 的 `items[].recipe / slots / queries`，制作环节照着填即可：

| 配方 | 用于 | 图 |
| --- | --- | --- |
| `background_full` | 封面 / 章节页 / 结尾 | 1 张满版（≥50%），文字压上去要可读性处理 |
| `point_cards` | 并列要点 ≥3（措施/环节/人物/要素） | 每点 1 张小图（占版面 2%~12%，同页等高同宽） |
| `split_side` | 一个点、需要"看见" | 1 张大图（占版面 25%~45%），与文字分栏 |
| `no_photo` | 纯抽象（关系/流程/对比/总结） | 不配照片；**允许**用图形/图标/表格承担画面 |

用法：
    python imageplan.py plan --blueprint 05-内容蓝图.json --out image_plan.json [--necessity image_plan.json]
退出码：0 正常 / 2 蓝图不能用 / 3 缺文件
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REQUIRED_ROLES = {"cover": "封面", "section": "章节页", "ending": "结尾/致谢页", "closing": "结尾/致谢页"}

# 检索词分桶（按"能拍到的东西"给模板，避免把口号丢进搜索引擎）
QUERY_BUCKETS = {
    "器物": ["{x} artifact museum", "{x} 实物 照片", "{x} object close up"],
    "场景": ["{x} landscape china", "{x} 老照片 历史", "{x} site today"],
    "人物": ["{x} portrait historical china", "{x} 人物 老照片"],
    "文献": ["{x} archive document", "{x} 旧报纸 档案"],
}


def classify_points(bullets: list[str]) -> int:
    """判断"并列要点"的个数 —— 要严，否则图位会失控。

    教训：第一版只要"≤24 字的句子 3~6 条"就算并列，结果 20 页里 14 页被判成
    点卡片、算出 **70 个图位**（每页 4~6 张小图），既找不到那么多素材，
    也远超标杆的用图比例。真正"一条条并列"的特征是：**每点都很短（≤14 字）、
    长度彼此接近**（像"密/山/马/火"那种词条），而不是一整句话的要点列表。
    """
    items = [str(b).strip() for b in (bullets or []) if str(b).strip()]
    short = [b for b in items if len(b) <= 14]
    if not (3 <= len(short) <= 5):
        return 0
    lens = sorted(len(b) for b in short)
    # 长度要接近：最长不超过最短的 2.2 倍（否则是"词条 + 句子"混排，不是并列）
    if lens[0] <= 0 or lens[-1] > lens[0] * 2.2:
        return 0
    return len(short)


def guess_bucket(text: str) -> str:
    for kw, bucket in (("报", "文献"), ("令", "文献"), ("账", "文献"), ("档案", "文献"),
                       ("医", "器物"), ("针", "器物"), ("药", "器物"), ("箱", "器物"),
                       ("刀", "器物"), ("船", "器物"), ("筏", "器物"),
                       ("人", "人物"), ("士", "人物"), ("军", "人物"), ("工", "人物"),
                       ("山", "场景"), ("河", "场景"), ("路", "场景"), ("城", "场景"),
                       ("院", "场景"), ("庙", "场景"), ("寺", "场景")):
        if kw in text:
            return bucket
    return "场景"


CONCRETE_HINTS = ("医", "针", "药", "箱", "刀", "船", "筏", "山", "河", "城", "院", "馆",
                   "人", "士", "军", "工", "报", "令", "账", "档案", "碑", "像", "墙", "门")


def _parallel_score(bullets: list[str]) -> tuple[int, float]:
    """返回 (平行短点个数, 整齐度 0~1)；越短越齐越像"词条并列"。"""
    items = [str(b).strip() for b in (bullets or []) if str(b).strip()]
    short = [b for b in items if len(b) <= 12]
    if len(short) < 3:
        return 0, 0.0
    lens = [len(b) for b in short]
    spread = (max(lens) - min(lens)) / max(1, max(lens))
    return len(short), max(0.0, 1.0 - spread)


EVIDENCE_HINTS = ("证书", "奖", "荣誉", "批文", "文件", "截图", "名单", "批复", "成果",
                  "立项", "合同", "照片墙", "成果展示")


def _is_evidence(page: dict) -> bool:
    """证据型页：靠"证书/文件/截图"证明成果 —— 标杆 P23 的做法是成组陈列 + 下配数字。"""
    text = page["title"] + " " + " ".join(map(str, page["bullets"]))
    return any(k in text for k in EVIDENCE_HINTS)


def build_plan(blueprint: dict) -> list[dict]:
    slides = blueprint.get("slides") or blueprint.get("pages") or []
    pages = []
    for sl in slides:
        no = str(sl.get("no") or sl.get("slide") or "").strip()
        if not no:
            continue
        pages.append({
            "no": no,
            "role": str(sl.get("role") or "").strip().lower(),
            "title": str(sl.get("title") or "").strip(),
            "bullets": sl.get("bullets") or [],
            "necessity": str(sl.get("necessity") or "").strip(),
            "full_bleed": bool(sl.get("full_bleed")),
        })

    atmo = [p for p in pages if p["role"] in REQUIRED_ROLES]
    content = [p for p in pages if p["role"] not in REQUIRED_ROLES]

    # ---- 值不值得配图：打分排序 ----
    def score(p):
        s = 0.0
        if p["necessity"] == "visual":
            s += 3
        elif p["necessity"] == "idea":
            s -= 2
        text = p["title"] + " " + " ".join(map(str, p["bullets"]))
        s += 1.5 * sum(1 for kw in CONCRETE_HINTS if kw in text) / 4.0
        n, tidy = _parallel_score(p["bullets"])
        if n:
            s += 0.8 * tidy
        return s

    ranked = sorted(content, key=score, reverse=True)
    budget = max(2, round(len(content) * 0.5))          # 目标：内容页图页率约 50%
    chosen = set(id(p) for p in ranked[:budget])

    card_cap = max(1, len(content) // 3)                # 点卡片不超过内容页 1/3
    card_candidates = sorted(
        [p for p in content if id(p) in chosen and _parallel_score(p["bullets"])[0]],
        key=lambda p: (_parallel_score(p["bullets"])[0], _parallel_score(p["bullets"])[1]),
        reverse=True,
    )
    card_pages = set(id(p) for p in card_candidates[:card_cap])

    items = []
    for p in pages:
        if p["role"] in REQUIRED_ROLES:
            # 模板保真优先（2026-11-27 用户判词"把模板改废了"）：
            # 封面/章节/尾页默认**保留模板自带设计**（红绸+华表+天安门/金色印章），
            # 不再强制铺满版实拍 —— 那条规则会把模板最贵的资产盖掉。
            # 只有在蓝图显式声明 full_bleed=true（作者决定整页重设计）时才铺实拍。
            if p.get("full_bleed"):
                recipe, need, size, slots = "background_full", True, ">=50%", 1
            else:
                recipe, need, size, slots = "template_keep", False, "-", 0
        elif _is_evidence(p):
            recipe, need, size, slots = "evidence_row", True, "每组等高", 3
        elif id(p) in card_pages:
            recipe = "point_cards"
            need, size = True, "2%~12%"
            slots = _parallel_score(p["bullets"])[0]
        elif id(p) in chosen:
            recipe, need, size, slots = "split_side", True, "25%~45%", 1
        else:
            recipe, need, size, slots = "no_photo", False, "-", 0

        bucket = guess_bucket(p["title"] + " ".join(map(str, p["bullets"])))
        queries = []
        if need:
            base = p["title"][:20] or p["no"]
            for tpl in QUERY_BUCKETS[bucket][:2]:
                queries.append(tpl.format(x=base))
        items.append({
            "slide": p["no"], "role": p["role"], "title": p["title"],
            "recipe": recipe, "needs_image": need, "image_slots": slots,
            "size_range": size, "query_bucket": bucket, "queries": queries,
            "icon_fallback": True,
        })
    return items


def cmd_glyphs(args: argparse.Namespace) -> int:
    """按 image_plan 的 point_cards 页，给每个点生成一个单字徽标并登记。

    取每个要点的首字（"密/山/马/火"这种），用 make_glyph_badges 生成 PNG，
    拷进 images/ 并在 image_sources.json 里登记 provider=icon/glyph。
    """
    import json as _json
    import shutil
    import subprocess

    plan_path = Path(args.plan)
    bp_path = Path(args.blueprint)
    images = Path(args.images)
    if not plan_path.is_file() or not bp_path.is_file():
        print("✗ 缺 plan 或 blueprint", file=sys.stderr)
        return 3
    plan = _json.loads(plan_path.read_text(encoding="utf-8-sig"))
    slides = {str(s.get("no") or s.get("slide")): s
              for s in (_json.loads(bp_path.read_text(encoding="utf-8-sig")).get("slides") or [])}
    images.mkdir(parents=True, exist_ok=True)
    src = Path(__file__).resolve().parent / "make_glyph_badges.py"

    entries_path = images / "image_sources.json"
    data = (_json.loads(entries_path.read_text(encoding="utf-8-sig"))
            if entries_path.is_file() else {"items": []})
    existing = {(str(e.get("slide")), e.get("filename")) for e in data.get("items", [])}

    made = 0
    for item in plan.get("items", []):
        if str(item.get("recipe")) != "point_cards":
            continue
        slide = str(item.get("slide"))
        bp = slides.get(slide) or {}
        bullets = [str(b).strip() for b in (bp.get("bullets") or []) if str(b).strip()]
        chars = [b[0] for b in bullets if b][: item.get("image_slots") or len(bullets)]
        if not chars:
            continue
        tmp = images / "_glyph_tmp"
        r = subprocess.run([sys.executable, str(src), "--chars", "".join(chars),
                            "--out", str(tmp)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if r.returncode != 0:
            print(f"  ⚠ 第 {slide} 页徽标生成失败：{(r.stderr or '')[:80]}", file=sys.stderr)
            continue
        for ch in chars:
            fp = tmp / f"glyph_{ch}.png"
            if not fp.is_file():
                continue
            dst = images / f"glyph_p{slide}_{ch}.png"
            shutil.copyfile(fp, dst)
            key = (slide, dst.name)
            if key in existing:
                continue
            data.setdefault("items", []).append({
                "slide": slide, "filename": dst.name, "provider": "icon/glyph",
                "license_name": "内置单字徽标（本工具生成）", "license_tier": "no-attribution",
                "attribution_required": False, "attribution_text": "",
                "role": "point_icon", "note": f"点卡片图标：{ch}",
            })
            existing.add(key)
            made += 1
    entries_path.write_text(_json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已生成并登记 {made} 个单字徽标 → {images}")
    print("  下一步：imagefind check（R2 会认这些 icon/glyph；R1 的照片率仍按真实照片算）")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="按内容生成配图配方（image_plan.json）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pg = sub.add_parser("glyphs", help="按配方给 point_cards 点位生成单字徽标并登记")
    pg.add_argument("--plan", required=True)
    pg.add_argument("--blueprint", required=True)
    pg.add_argument("--images", required=True)
    pg.set_defaults(func=cmd_glyphs)

    p = sub.add_parser("plan")
    p.add_argument("--blueprint", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--necessity", default="", help="已有的 image_plan.json（可继承 necessity 表态）")
    # 2026-11-29 补：SKILL.md 一直写着 --exempt/--exempt-reason，但本脚本从没有这两个参数
    # （旧 imagefind.py plan 有）。照文档跑的 agent 只能事后手改 JSON，这里补齐。
    p.add_argument("--exempt", default="", help="豁免页号，逗号分隔（如 1,3）：这些页不要求配图")
    p.add_argument("--exempt-reason", default="", help="豁免理由（必填，flowcheck 的 A4 认这个字段）")
    a = ap.parse_args(argv)

    if a.cmd == "glyphs":
        return cmd_glyphs(a)

    bp = Path(a.blueprint)
    if not bp.is_file():
        print(f"✗ 找不到蓝图：{bp}", file=sys.stderr)
        return 3
    blueprint = json.loads(bp.read_text(encoding="utf-8-sig"))
    items = build_plan(blueprint)
    if not items:
        print("✗ 蓝图里没有可用页面（需要 no/role/title/bullets）", file=sys.stderr)
        return 2

    if a.necessity:
        npath = Path(a.necessity)
        if npath.is_file():
            old = {str(i.get("slide")): i for i in json.loads(npath.read_text(encoding="utf-8-sig")).get("items", [])}
            for it in items:
                prev = old.get(it["slide"]) or {}
                for key in ("necessity", "necessity_reason", "exempt_reason", "image_sources"):
                    if prev.get(key) is not None:
                        it[key] = prev[key]

    if a.exempt:
        pages = {int(x) for x in a.exempt.replace("，", ",").replace(" ", ",").split(",")
                 if x.strip().isdigit()}
        reason = (a.exempt_reason or "").strip()
        if not reason:
            print("✗ --exempt 必须同时给 --exempt-reason：门禁只认理由，不认页号", file=sys.stderr)
            return 2
        hit = 0
        for it in items:
            if int(it.get("slide") or 0) in pages:
                it["needs_image"] = False
                it["exempt_reason"] = reason
                hit += 1
        print(f"豁免 {hit} 页（{a.exempt}）：{reason}")

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"source": str(bp), "items": items}, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")

    counts: dict[str, int] = {}
    for it in items:
        counts[it["recipe"]] = counts.get(it["recipe"], 0) + 1
    print(f"已写 {out}：{len(items)} 页")
    for it in items:
        s = f"  {it['slide']:>3} {it['recipe']:<16} 图{it['image_slots']}个 {it['size_range']:<9} {it['title'][:22]}"
        print(s)
    print("\n配方分布：" + "、".join(f"{k} {v} 页" for k, v in sorted(counts.items())))
    total_slots = sum(it["image_slots"] for it in items)
    print(f"需要配图的位置共 {total_slots} 处（含封面/章节/结尾的满版）")

    # ---- 用图预算：使用率是否合理 -------------------------------------------------
    # 标杆实测：真正配内容图的内容页约 41%；封面/章节/结尾 100% 要有满版图。
    # 太少 = "不会用图片"，太多 = "为配而配"（每页 4~6 张小图既无素材也无必要）。
    atmosphere = [it for it in items if it["recipe"] == "background_full"]
    content = [it for it in items if it["recipe"] != "background_full"]
    with_img = [it for it in content if it["needs_image"]]
    rate = len(with_img) / len(content) if content else 0
    cards = sum(1 for it in content if it["recipe"] == "point_cards")
    print("")
    print(f"用图预算：氛围页 {len(atmosphere)} 页（100% 要满版）｜"
          f"内容页 {len(content)} 页，其中 {len(with_img)} 页配图 = **{rate:.0%}**"
          f"（标杆 41%，目标 35%~60%）｜点卡片 {cards} 页")
    warn = []
    if rate < 0.30:
        warn.append(f"内容页配图率 {rate:.0%} 偏低（<30%）：会给人「光文字」的感觉")
    if rate > 0.60:
        warn.append(f"内容页配图率 {rate:.0%} 偏高（>60%）：可能是「为配而配」")
    if cards > max(2, len(content) // 3):
        warn.append(f"点卡片 {cards} 页太多（>内容页 1/3）：平行短点的页不会这么多，检查识别是否过宽")
    for w in warn:
        print("  ⚠ " + w)
    if not warn:
        print("  ✓ 用图比例在合理区间")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
