#!/usr/bin/env python3
"""探针 5：AI 生成稿 vs 标杆稿的文本指纹对照（PPT 上屏层）。

探针 4 已证明「空转大词」在标杆里密度最高，不能当判据。
这里换一批候选，看哪些真能分开 AI 稿与人类标杆：
  引号密度 / 破折号密度 / 冒号密度 / 元话语（本页结论等）/
  对仗句 / 抽象名词 / 句长波动
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

CORPORA = [
    (r"C:\0.PPT标杆库\副本理论现实知行(1).pptx", "标杆A"),
    (r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx", "标杆B"),
    (r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx", "AI-work41"),
    (r"C:\0.Computer\ppt-helper\work37_图片流程测试\out\测试-白衣秉丹心.pptx", "AI-work37"),
    (r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx", "AI-work38"),
    (r"C:\0.Computer\ppt-helper\work40_3.7纯净验证\out\deck.pptx", "AI-work40"),
]

META = ["本页结论", "本节结论", "小结：", "综上", "由此可见", "话又说回来"]
PATTERNS = {
    "不是X而是Y": r"不是[^。！？；\n]{0,20}?[，,]?\s*(?:而|就是)是",
    "与其说A不如说B": r"与其说[^。！？\n]{0,20}?不如说",
    "表面看是": r"表面(?:上)?看(?:来|上去)?(?:是|像)",
    "这不X而不Y": r"这不[^。！？\n]{0,20}?而不",
}


def walk(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from walk(sh.shapes)
        else:
            yield sh


def deck_text(path: Path) -> tuple[str, list[str], int]:
    prs = Presentation(str(path))
    parts, per_slide, n = [], [], 0
    for slide in prs.slides:
        n += 1
        cur = []
        for sh in walk(slide.shapes):
            if sh.has_text_frame and sh.text_frame.text.strip():
                cur.append(sh.text_frame.text.strip())
        parts.extend(cur)
        per_slide.append("\n".join(cur))
    return "\n".join(parts), per_slide, n


def sentence_lens(text: str) -> dict:
    """句长波动：真人长短交错，AI 句长偏均匀。"""
    sents = [s.strip() for s in re.split(r"[。！？\n]", text) if len(s.strip()) >= 4]
    if len(sents) < 5:
        return {"n": len(sents), "cv": None, "mean": None}
    lens = [len(s) for s in sents]
    mean = statistics.mean(lens)
    return {
        "n": len(sents),
        "mean": round(mean, 1),
        "cv": round(statistics.pstdev(lens) / mean, 3) if mean else None,
    }


def measure(name: str, text: str, per_slide: list[str], pages: int) -> dict:
    chars = len(re.sub(r"\s", "", text))
    per_k = 1000 / max(chars, 1)
    punct = {
        "引号": len(re.findall(r"[“”\"「」『』]", text)),
        "破折号": len(re.findall(r"——", text)),
        "冒号": len(re.findall(r"[：:]", text)),
        "句号": len(re.findall(r"。", text)),
        "分号": len(re.findall(r"[；;]", text)),
    }
    pat = {k: len(re.findall(v, text)) for k, v in PATTERNS.items()}
    meta = {w: text.count(w) for w in META if text.count(w)}
    # 每页字数
    page_chars = [len(re.sub(r"\s", "", s)) for s in per_slide if s.strip()]
    rec = {
        "name": name, "pages": pages, "chars": chars,
        "punct_per_k": {k: round(v * per_k, 1) for k, v in punct.items()},
        "punct_raw": punct,
        "patterns": {k: v for k, v in pat.items() if v},
        "meta": meta,
        "page_chars_median": round(statistics.median(page_chars), 1) if page_chars else None,
        "page_chars_max": max(page_chars) if page_chars else None,
        "sentence": sentence_lens(text),
    }
    return rec


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    out = []
    print(f"{'语料':<12}{'页':>4}{'字数':>7}{'引号/K':>9}{'破折号/K':>10}{'冒号/K':>9}"
          f"{'对仗数':>8}{'元话语':>8}{'页字中位':>9}{'句长CV':>9}")
    print("-" * 100)
    for p, label in CORPORA:
        path = Path(p)
        if not path.is_file():
            print(f"!! 缺 {path}")
            continue
        text, per_slide, pages = deck_text(path)
        rec = measure(label, text, per_slide, pages)
        out.append(rec)
        cv = rec["sentence"]["cv"]
        print(f"{label:<12}{pages:>4}{rec['chars']:>7}"
              f"{rec['punct_per_k']['引号']:>9}{rec['punct_per_k']['破折号']:>10}"
              f"{rec['punct_per_k']['冒号']:>9}{sum(rec['patterns'].values()):>8}"
              f"{sum(rec['meta'].values()):>8}"
              f"{str(rec['page_chars_median']):>9}{str(cv):>9}")

    print("\n明细：")
    for rec in out:
        bits = []
        if rec["patterns"]:
            bits.append("句式=" + json.dumps(rec["patterns"], ensure_ascii=False))
        if rec["meta"]:
            bits.append("元话语=" + json.dumps(rec["meta"], ensure_ascii=False))
        bits.append(f"句数={rec['sentence']['n']}")
        print(f"  {rec['name']}: " + "; ".join(bits))

    p = Path(__file__).with_name("probe_deck_result.json")
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8-sig")
    print(f"\n结果已存 {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())