#!/usr/bin/env python3
"""探针 7：PPT 上屏真正的 AI 腔候选判据。

探针 6 目视发现，AI 稿的上屏文字有四类腔调是标杆没有的：
  ① 破折号后接解释性从句（"X——这是 Y"）
  ② 句首因果/推论连接词（由此 / 因此 / 可见 / 从而 / 进而）
  ③ 绝对化与公文套话（必然要求 / 随之而来 / 提上议事日程 / 至关重要）
  ④ 对仗与层递（不只是…也是… / 既…又… / 不仅…而且…）

这里量它们在 6 类语料上的密度，看能不能分开 AI 稿与人类标杆。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

CORPORA = [
    (r"C:\0.PPT标杆库\副本理论现实知行(1).pptx", "标杆A", "bench"),
    (r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx", "标杆B", "bench"),
    (r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx", "AI-work41", "ai"),
    (r"C:\0.Computer\ppt-helper\work37_图片流程测试\out\测试-白衣秉丹心.pptx", "AI-work37", "ai"),
    (r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx", "AI-work38", "ai"),
    (r"C:\0.Computer\ppt-helper\work40_3.7纯净验证\out\deck.pptx", "AI-work40", "ai"),
]

RULES = {
    "破折号+从句": r"——[^。！？\n]{6,}",
    "句首因果词": r"(?:^|[\n。！？；])\s*(?:由此|因此|可见|所以|从而|进而|随即|于是)",
    "绝对化词": r"必然|势必|无疑|显然|至关重要|举足轻重",
    "公文套话": r"随之而来|提上议事日程|应运而生|不可或缺|重中之重|大势所趋|历史必然|现实要求",
    "对仗层递": r"不只是[^。！？\n]{0,20}?也是|不仅[^。！？\n]{0,20}?而且|既[^。！？\n]{0,15}?又",
    "解释性定义": r"所谓[^。！？\n]{0,20}?就是|指的是|即所谓的",
    "抽象名词堆叠": r"性|化",
}


def walk(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from walk(sh.shapes)
        else:
            yield sh


def deck_text(path: Path) -> tuple[str, int]:
    prs = Presentation(str(path))
    parts, n = [], 0
    for slide in prs.slides:
        n += 1
        for sh in walk(slide.shapes):
            if sh.has_text_frame and sh.text_frame.text.strip():
                parts.append(sh.text_frame.text.strip())
        if slide.has_notes_slide:
            try:
                t = slide.notes_slide.notes_text_frame.text.strip()
                if t:
                    parts.append(t)
            except Exception:
                pass
    return "\n".join(parts), n


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    rows = []
    print(f"{'语料':<12}{'类':>4}{'字数':>7}  " +
          "  ".join(f"{k:>12}" for k in RULES))
    print("-" * 110)
    for p, label, kind in CORPORA:
        path = Path(p)
        if not path.is_file():
            print(f"!! 缺 {path}")
            continue
        text, pages = deck_text(path)
        chars = len(re.sub(r"\s", "", text))
        per_k = 1000 / max(chars, 1)
        counts = {k: len(re.findall(pat, text, flags=re.M)) for k, pat in RULES.items()}
        dens = {k: round(v * per_k, 1) for k, v in counts.items()}
        rows.append({"name": label, "kind": kind, "pages": pages, "chars": chars,
                     "counts": counts, "per_k": dens})
        print(f"{label:<12}{kind:>4}{chars:>7}  " +
              "  ".join(f"{dens[k]:>12}" for k in RULES))

    # 区分度检查：每个判据，AI 组最小值 vs 标杆组最大值
    print("\n区分度（AI 组最低 vs 标杆组最高；重叠则不可用）：")
    bench = [r for r in rows if r["kind"] == "bench"]
    ai = [r for r in rows if r["kind"] == "ai"]
    verdict = {}
    for k in RULES:
        bmax = max(r["per_k"][k] for r in bench) if bench else None
        amin = min(r["per_k"][k] for r in ai) if ai else None
        ok = (amin is not None and bmax is not None and amin > bmax)
        verdict[k] = {"bench_max": bmax, "ai_min": amin, "可分": ok}
        print(f"  {k:<12} 标杆最高 {bmax:>6}  AI 最低 {amin:>6}   {'✓ 可分' if ok else '✗ 重叠'}")

    p = Path(__file__).with_name("probe_pptstyle_result.json")
    p.write_text(json.dumps({"rows": rows, "verdict": verdict}, ensure_ascii=False, indent=2),
                 encoding="utf-8-sig")
    print(f"\n结果已存 {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())