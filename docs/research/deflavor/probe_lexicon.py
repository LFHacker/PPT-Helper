#!/usr/bin/env python3
"""探针：在真实语料上量教程 16 条的命中密度，为 deflavor 定阈值。

不写规则、不改包，只回答三个问题：
  1. 教程词表在两份标杆 PPT 上命中多少？（这决定阈值能不能用"出现即命中"）
  2. 路标词（首先/其次/最后/此外/总而言之）在标杆里是不是正常书面语？
  3. 已知有 AI 味的成品文案命中多少？（这决定规则分不分得开）

用法：python probe_lexicon.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

BENCH = [
    (r"C:\0.PPT标杆库\副本理论现实知行(1).pptx", "A标杆-理论现实知行"),
    (r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx", "B标杆-价值判断"),
]
AI_TAINTED = [
    r"D:\0.computer\1.Python\ppt-helper\_material_now.txt",
]

# ---- 教程第二部分词表 -------------------------------------------------
# (一) 高频短句套话，6 条
L1_SHORT = ["这句话稳", "我记下了", "比之前的都重", "我认", "我不拦", "你去，我跟"]
# (二) AI 习惯短句，18 条
L2_HABIT = [
    "这条我认", "这流程我熟", "说到这", "你发现没", "说来有趣",
    "我理解你的痛苦", "我理解你的焦虑", "你不是一个人",
    "按照这个方案", "马上去行动",
    "总而言之", "首先", "其次", "最后", "此外", "值得注意的是",
    "表面看是", "归根结底", "往深了说",
]
# (三) 转折套话句式，5 条（骨架）
L3_PATTERN = {
    "不是X而是Y":       r"不是[^。！？；\n]{0,20}?[，,]\s*(?:而|就是)是",
    "与其说A不如说B":   r"与其说[^。！？\n]{0,20}?不如说",
    "表面看是":         r"表面(?:上)?看(?:来|上去)?(?:是|像)",
    "这不X而不Y":       r"这不[^。！？\n]{0,20}?而不",
    "然而X不过Y":       r"然而[^。！？\n]{0,30}?(?:，|,)?\s*不过",
    # 补充：格言收尾（方案 §1 第七类，教程未列但会话里实际出现）
    "一句话：":         r"一句话[：:]",
    "说到底/本质上":     r"说到底|本质上|归根到底",
}
# 标点类（教程四·1，需分场景）
PUNCT = {
    "破折号": r"——|--",
    "引号":   r"[“”\"「」『』]",
    "冒号":   r"[：:]",
    "句号":   r"。" ,
    "星号井号": r"[*#]",
}


def iter_shapes(shapes):
    """递归展开组合，模板文字 90% 在组合里，不展开会漏。"""
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from iter_shapes(sh.shapes)
        else:
            yield sh


def deck_text(path: Path) -> tuple[str, int, str]:
    prs = Presentation(str(path))
    parts: list[str] = []
    n = 0
    for slide in prs.slides:
        n += 1
        for sh in iter_shapes(slide.shapes):
            if sh.has_text_frame:
                t = sh.text_frame.text.strip()
                if t:
                    parts.append(t)
        if slide.has_notes_slide:
            try:
                nt = slide.notes_slide.notes_text_frame.text.strip()
                if nt:
                    parts.append(nt)
            except Exception:
                pass
    return "\n".join(parts), n, "pptx"


def count_hits(text: str, words: list[str]) -> dict[str, int]:
    return {w: text.count(w) for w in words if text.count(w)}


def count_patterns(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for name, pat in L3_PATTERN.items():
        found = [m.group(0) for m in re.finditer(pat, text)]
        if found:
            out[name] = found
    return out


def count_punct(text: str) -> dict[str, int]:
    return {name: len(re.findall(pat, text)) for name, pat in PUNCT.items()}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    report: dict = {}

    corpora = []
    for p, label in BENCH:
        corpora.append((Path(p), label, "bench"))
    for p in AI_TAINTED:
        corpora.append((Path(p), Path(p).stem, "tainted"))

    for path, label, kind in corpora:
        if not path.is_file():
            print(f"!! 缺文件 {path}")
            continue
        if path.suffix.lower() == ".pptx":
            text, pages, how = deck_text(path)
        else:
            text, pages, how = path.read_text(encoding="utf-8-sig"), 0, "txt"

        chars = len(re.sub(r"\s", "", text))
        rec = {
            "kind": kind, "how": how, "pages": pages, "chars": chars,
            "L1": count_hits(text, L1_SHORT),
            "L2": count_hits(text, L2_HABIT),
            "L3": count_patterns(text),
            "punct": count_punct(text),
        }
        report[label] = rec

        print("=" * 72)
        print(f"{label}   [{how}] 页={pages} 有效字数={chars}")
        print(f"  (一)高频短句命中: {rec['L1'] or '无'}")
        print(f"  (二)习惯短句命中: {rec['L2'] or '无'}")
        if rec["L3"]:
            print("  (三)+格言 句式命中:")
            for k, v in rec["L3"].items():
                print(f"      {k}: {len(v)} 次  {v[:3]}")
        else:
            print("  (三)+格言 句式命中: 无")
        pc = {k: v for k, v in rec["punct"].items() if v}
        print(f"  标点计数: {pc}")
        if chars:
            print(f"  对仗句密度: {sum(len(v) for v in rec['L3'].values()) / chars * 1000:.2f} /千字")

    out = Path(__file__).with_name("probe_result.json")
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8-sig")
    print(f"\n结果已存 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())