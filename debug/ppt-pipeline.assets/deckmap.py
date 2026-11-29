#!/usr/bin/env python3
"""deckmap —— 生成/校正 `06-页面对应.json`（成品页 ↔ 模板页 ↔ 用途）。

为什么需要它：交付闸（delivercheck.py）要求账本逐页可查，但没有生成器就等于
永远拦着。手工填 21 条既烦又容易错，所以这里**用几何指纹自动把成品页对回模板页**：
复制模板页时形状的 (left, top, width, height) 是原样保留的（只改了文字），
所以按"几何元组集合的 Jaccard"匹配，几乎不会错。

用法：
    python deckmap.py init --deck <成品.pptx> --template <模板.pptx> -o <项目>/06-页面对应.json
    python deckmap.py check <项目>/06-页面对应.json     # 只看账本完整性
退出码：0 正常 / 2 有页对不上（需要人工补）/ 3 缺文件
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

EMU_IN = 914400


def slide_geometry(prs, idx: int) -> set[tuple[int, int, int, int]]:
    """一页的几何指纹：所有形状（递归进组）的 (l,t,w,h) 按 0.5 英寸取整。"""
    out: set[tuple[int, int, int, int]] = set()

    def walk(shapes):
        for sh in shapes:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                walk(sh.shapes)
                continue
            if sh.left is None or sh.width is None:
                continue
            out.add((round(sh.left / (EMU_IN / 2)), round(sh.top / (EMU_IN / 2)),
                     round(sh.width / (EMU_IN / 2)), round(sh.height / (EMU_IN / 2))))

    walk(prs.slides[idx].shapes)
    return out


def main_title(prs, idx: int) -> str:
    """该页最大字号那行文字（自动填 purpose 用；填错也能人工改）。"""
    best, size0 = "", 0.0
    for sh in prs.slides[idx].shapes:
        if not sh.has_text_frame or not sh.text_frame.text.strip():
            continue
        for para in sh.text_frame.paragraphs:
            for run in para.runs:
                if run.font.size and run.font.size.pt > size0 and run.text.strip():
                    size0, best = run.font.size.pt, run.text.strip()
    return best[:40]


def build_map(deck: Path, template: Path) -> list[dict]:
    from pptx import Presentation  # noqa: PLC0415

    prs_d = Presentation(str(deck))
    prs_t = Presentation(str(template))
    tpl = {}
    for i in range(len(prs_t.slides)):
        tpl[i + 1] = slide_geometry(prs_t, i)

    rows = []
    for i in range(len(prs_d.slides)):
        mine = slide_geometry(prs_d, i)
        best, score = None, 0.0
        for no, theirs in tpl.items():
            if not mine or not theirs:
                continue
            j = len(mine & theirs) / len(mine | theirs)
            if j > score:
                best, score = no, j
        # purpose 默认取"最大字号那行文字"（通常就是本页标题），人再改
        rows.append({
            "page": i + 1,
            "template": best if score >= 0.5 else "?",
            "match": round(score, 3),
            "purpose": main_title(prs_d, i) or "",
            "_auto": True,
        })
    return rows


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="生成/检查 06-页面对应.json")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="自动推导成品页 → 模板页，写出账本")
    p.add_argument("--deck", required=True)
    p.add_argument("--template", required=True)
    p.add_argument("-o", "--out", required=True)

    p = sub.add_parser("check", help="检查账本完整性")
    p.add_argument("plan")

    a = ap.parse_args(argv)

    if a.cmd == "check":
        f = Path(a.plan)
        if not f.is_file():
            print(f"✗ 找不到账本：{f}", file=sys.stderr)
            return 3
        items = json.loads(f.read_text(encoding="utf-8-sig")).get("pages") or []
        bad = [i for i in items if str(i.get("template")) in ("", "?") or not i.get("purpose")]
        print(f"账本 {len(items)} 条；待补 {len(bad)} 条")
        for i in bad[:12]:
            print(f"  · 第 {i.get('page')} 页  template={i.get('template')!r}  purpose={i.get('purpose')!r}")
        return 0 if not bad else 2

    deck, tpl = Path(a.deck), Path(a.template)
    for p in (deck, tpl):
        if not p.is_file():
            print(f"✗ 找不到文件：{p}", file=sys.stderr)
            return 3
    rows = build_map(deck, tpl)
    unknown = [r["page"] for r in rows if r["template"] == "?"]
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "deck": deck.name,
        "template": tpl.name,
        "note": "template=模板第几页；purpose=这页干什么用（必填）；match=几何匹配度（1.0 最稳）",
        "pages": rows,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"已写 {out}：{len(rows)} 页")
    for r in rows:
        flag = "✓" if r["match"] >= 0.8 else ("△" if r["template"] != "?" else "✗")
        print(f"  {flag} 第{r['page']:>2}页 → 模板第{str(r['template']):>2}页  匹配 {r['match']:.2f}")
    if unknown:
        print(f"\n⚠ 这 {len(unknown)} 页对不上模板（<0.5）：{unknown} —— 手工填 template 与 purpose")
    print("\n下一步：补每页 purpose 后跑 delivercheck.py 才会放行")
    return 0 if not unknown else 2


if __name__ == "__main__":
    raise SystemExit(main())
