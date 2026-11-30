#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稿子 → 幕上呈现语言（script2stage）。

为什么需要这一步（2026-11-30 用户定的口径）：
  宣讲的重点在讲的人身上，PPT 只是衬托。讲到"张大爷把伤员藏进地窖，每天递一碗小米粥"，
  幕上不该出现那句话 —— 应该是一张地窖/粥碗的图，或者"红薯窖"三个大字。
  但在此之前，管线里没有"把稿子翻译成意象"这一层，段落到版式是直连的，
  于是必然把稿子切段贴上屏（实测：24 页 2017 字，23/24 页与模板几何完全一致）。

本工具只做三件事，**不替人做审美决定**：
  lint      体检稿子：是不是逐字稿？每段能提出什么（数字/专名/原话/场景/动作）
  skeleton  给 `13-幕上呈现稿.json` 打草稿：每页建议页型 + 候选锚点 + 该舍到口头的句子
  check     校验这份呈现稿：主字是否成了句子、有没有做"舍弃"、来源能否追回原段

一条铁律：**skel 出来的只是草稿**，anchor 必须由人（或按规范明确决定）来定；
工具不给意象，只把"这一页的可能素材"摆出来。

用法：
  python script2stage.py lint <稿子.docx|md|txt>
  python script2stage.py skeleton <稿子> --out 13-幕上呈现稿.json [--per-page 1]
  python script2stage.py check 13-幕上呈现稿.json [--script <稿子>]

退出码：0 通过 / 2 不通过 / 3 未评估
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------- 词表
SENT_SPLIT = re.compile(r"[。！？；\n]+")
POSE_WORDS = ["我们", "大家", "你我", "我想说", "我讲", "同学们", "各位", "今天我"]
ABSTRACT = ["精神", "力量", "伟大", "赓续", "奋进", "砥砺", "格局", "体系", "赋能", "引领"]
PLACE_SUFFIX = ("城", "山", "河", "县", "州", "镇", "村", "馆", "医院", "办事处", "路", "关")
ACTION_WORDS = ["接", "藏", "救", "送", "递", "换", "抬", "背", "熬", "撕", "缝", "赶", "跑", "守"]
# 数字只认"数字 + 单位白名单"，不吞后面的字（曾抽出"200多名红"）
NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:多年|个月|余名|余人|多名|多位|多人|余万元|万元|万|年|月|名|人|位|次|天|岁|公里|米|里|多)?")
# 专名候选：以"地名后缀"结尾，但去掉常见虚词/动词开头（曾抽出"了千年丝路""发生在甘州"）
NOUN_STOP_HEAD = "了的是在把被给和与就都也很这那个从到让使有没一二三四五六七八九十将又才还更最而但却如若因为所以如果"
NOUN_STOP_WORD = ("发生", "出现", "走进", "钻入", "来到")
QUOTE_RE = re.compile(r"[“\"「]([^”\"」]{2,60})[”\"」]")

KINDS = ("figure", "bigchar", "number", "quote", "transition")
THEME_BUDGET = {"figure": 8, "bigchar": 10, "number": 14, "quote": 40, "transition": 24}


# ---------------------------------------------------------------- 读稿
def read_script(path: Path) -> list[str]:
    """返回段落列表（已去空行）。支持 docx / md / txt。"""
    if path.suffix.lower() == ".docx":
        try:
            import docx  # type: ignore
        except ImportError:
            raise SystemExit("✗ 缺 python-docx：python -m pip install python-docx")
        d = docx.Document(str(path))
        paras = [p.text.strip() for p in d.paragraphs]
    else:
        paras = [ln.strip() for ln in path.read_text(encoding="utf-8-sig").splitlines()]
    return [p for p in paras if p]


def sentences(para: str) -> list[str]:
    return [s.strip() for s in SENT_SPLIT.split(para) if s.strip()]


def classify_material(paras: list[str]) -> dict:
    """判材料类型：逐字稿 / 提纲 / 文章。判定要给依据，不能只说结论。"""
    text = "".join(paras)
    sents = [s for p in paras for s in sentences(p)]
    if not sents:
        return {"kind": "unknown", "why": ["读不到句子"]}
    avg_len = sum(len(s) for s in sents) / len(sents)
    pose_hits = [w for w in POSE_WORDS if w in text]
    short_paras = sum(1 for p in paras if len(p) <= 20)
    headings = sum(1 for p in paras if len(p) <= 12 and not SENT_SPLIT.search(p))

    why, kind = [], ""
    if avg_len >= 26 and len(paras) >= 5 and len(pose_hits) >= 2:
        kind = "verbatim_script"
        why = [f"平均句长 {avg_len:.0f} 字（≥26）", f"含讲者姿态词 {'/'.join(pose_hits[:4])}",
               f"{len(paras)} 个长段落、几乎没有小标题"]
    elif short_paras >= len(paras) * 0.5 or headings >= 3:
        kind = "outline"
        why = [f"短段/小标题占多数（短段 {short_paras}、疑似标题 {headings}）", f"平均句长 {avg_len:.0f} 字"]
    else:
        kind = "article"
        why = [f"平均句长 {avg_len:.0f} 字", "句长介于提纲与口播稿之间，按文章处理"]
    return {"kind": kind, "why": why, "paras": len(paras), "sentences": len(sents),
            "avg_sentence_len": round(avg_len, 1), "pose_words": pose_hits}


def extract(para: str) -> dict:
    """从一段里抽'可上屏的东西'。抽不出来就说不出来 —— 不编。"""
    nums = []
    for m in NUM_RE.finditer(para):
        tok = m.group(0).strip()
        if tok and tok not in nums:
            nums.append(tok)
    quotes = [q.strip().rstrip("。！？；，、") for q in QUOTE_RE.findall(para)]
    places = sorted({w for w in ACTION_WORDS if w in para})
    # 不做"专名猜词"：中文实体靠正则一定抽出垃圾（实测抽出过"怖笼罩的张掖城"），
    # 脏提示比没提示更糟 —— 它会教下一轮把废话放上屏。主语由人来定。
    sents = sentences(para)
    keep = [s for s in sents if NUM_RE.search(s) or QUOTE_RE.search(s)]
    oral = [s for s in sents if s not in keep]
    return {"numbers": nums[:6], "quotes": quotes[:3], "nouns": [],
            "verbs": places[:6], "sentences": len(sents), "chars": len(para),
            "keep_candidates": keep[:6], "to_oral": oral}


# ---------------------------------------------------------------- 命令
def cmd_lint(args) -> int:
    path = Path(args.script)
    if not path.is_file():
        print(f"  ✗ 找不到稿子：{path}")
        return 1
    paras = read_script(path)
    info = classify_material(paras)
    print(f"稿子：{path.name}")
    print(f"  段落 {info['paras']}　句子 {info['sentences']}　平均句长 {info['avg_sentence_len']} 字")
    print(f"  材料类型：{info['kind']}")
    for w in info["why"]:
        print(f"    · {w}")
    if info["kind"] == "verbatim_script":
        print("  ⚠ 这是**逐字稿**：禁止整段/整句搬上屏，必须先出《13-幕上呈现稿》")
    print()
    print("  逐段可提取素材（前 8 段）：")
    for i, p in enumerate(paras[:8], 1):
        e = extract(p)
        bits = []
        if e["numbers"]:
            bits.append("数字 " + "/".join(e["numbers"][:3]))
        if e["quotes"]:
            bits.append("原话 " + str(e["quotes"][0])[:14])
        if e["verbs"]:
            bits.append("动作 " + "".join(e["verbs"][:4]))
        split_hint = f"，建议拆 {-(-len(p) // 60)} 页" if len(p) > 110 else ""
        print(f"    段{i:>2}（{len(p)} 字{split_hint}）"
              + ("：" + "；".join(bits) if bits else "：**抽不出可上屏的东西，这一段只能口头**"))
    return 0


def guess_kind(e: dict, para: str) -> str:
    if e["quotes"]:
        return "quote"
    if e["numbers"] and len(para) <= 80:
        return "number"
    if e["nouns"] or e["verbs"]:
        return "figure"
    return "bigchar"


def cmd_skeleton(args) -> int:
    path = Path(args.script)
    if not path.is_file():
        print(f"  ✗ 找不到稿子：{path}")
        return 1
    paras = read_script(path)
    per = max(1, int(args.per_page))
    pages, pno = [], 0
    for i in range(0, len(paras), per):
        chunk = paras[i:i + per]
        pno += 1
        merged = "".join(chunk)
        e = extract(merged)
        kind = guess_kind(e, merged)
        # 草稿只给"候选"，并明确标 todo
        anchor = ""
        if kind == "number":
            anchor = (e["numbers"] or [""])[0]
        elif kind == "quote":
            anchor = (e["quotes"] or [""])[0]
        elif kind == "figure":
            anchor = ""   # 图页的主体是人定的：工具不猜
        pages.append({
            "page": pno,
            "kind": kind,
            "anchor": anchor,
            "image": "" if kind not in ("figure", "quote") else "",
            "image_license": "",
            "source_paras": [i + 1, i + len(chunk)],
            "to_oral": e["to_oral"][:4],
            "todo": "填 anchor（≤8 字，是『东西的名字』不是句子）；figure/quote 还要填 image 与授权",
        })
    doc = {"deck_type": "宣讲型", "script": str(path), "pages": pages,
           "note": "这是**草稿**：anchor 必须人来定；to_oral 不准删空（删空=打算全搬上屏）"}
    out = Path(args.out)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已生成草稿：{out}（{len(pages)} 页）")
    print("下一步：逐页把 anchor 改成『东西的名字』，把该口头讲的写进 to_oral。")
    return 0


def cmd_check(args) -> int:
    path = Path(args.plan)
    if not path.is_file():
        print(f"  ✗ 找不到方案：{path}")
        return 3
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    pages = doc.get("pages") or []
    if not pages:
        print("  ✗ 方案里没有 pages")
        return 2

    script_paras = None
    src = args.script or doc.get("script")
    if src and Path(src).is_file():
        script_paras = read_script(Path(src))

    errors, warns = [], []
    for p in pages:
        n = p.get("page", "?")
        kind = p.get("kind")
        label = f"[第{n}页]"
        if kind not in KINDS:
            errors.append(f"{label} 页型 {kind!r} 不在 {KINDS}")
            continue
        anchor = str(p.get("anchor") or "").strip()
        if not anchor:
            errors.append(f"{label} 没填 anchor（这一页让人看见什么？）")
        else:
            budget = THEME_BUDGET[kind]
            if len(anchor) > budget:
                errors.append(f"{label} anchor {len(anchor)} 字，超 {kind} 上限 {budget} 字"
                              f" —— 它是『东西的名字』，不是句子：{anchor[:20]}")
            if kind != "quote" and re.search(r"[。！？；]", anchor):
                errors.append(f"{label} anchor 里带句末标点 —— 完整句只能进 quote 页（真原话）")
            if any(w in anchor for w in POSE_WORDS):
                errors.append(f"{label} anchor 含讲者姿态词 —— 这话归嘴，不上屏")

        srcs = p.get("source_paras") or []
        if not srcs:
            errors.append(f"{label} 没写 source_paras（这段话来自原稿第几段？）")
        elif script_paras and not all(1 <= int(s) <= len(script_paras) for s in srcs):
            errors.append(f"{label} source_paras {srcs} 越界（原稿只有 {len(script_paras)} 段）")

        to_oral = p.get("to_oral") or []
        if not to_oral:
            errors.append(f"{label} to_oral 是空的 —— 没做『舍弃』就等于打算把这段全搬上屏")

        if kind in ("figure", "quote"):
            if not p.get("image"):
                errors.append(f"{label} {kind} 页没有 image")
            elif not p.get("image_license"):
                errors.append(f"{label} 有图但没写 image_license（授权要能核实）")

    for e in errors:
        print(f"  ✗ {e}")
    if errors:
        print(f"呈现稿未通过（{len(errors)} 项）")
        return 2
    print(f"呈现稿通过（{len(pages)} 页）")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="稿子 → 幕上呈现语言")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("lint", help="体检稿子：材料类型 + 每段可提取素材")
    a.add_argument("script")
    a.set_defaults(func=cmd_lint)

    b = sub.add_parser("skeleton", help="生成 13-幕上呈现稿.json 草稿")
    b.add_argument("script")
    b.add_argument("--out", required=True)
    b.add_argument("--per-page", default="1", help="每页合并几个原稿段落（默认 1）")
    b.set_defaults(func=cmd_skeleton)

    c = sub.add_parser("check", help="校验呈现稿")
    c.add_argument("plan")
    c.add_argument("--script", help="原稿（不传则用方案里记的 script）")
    c.set_defaults(func=cmd_check)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())