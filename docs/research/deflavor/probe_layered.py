#!/usr/bin/env python3
"""探针 8b（修正版）：把判据分成 blocking / advisory 两层分别验证。

探针 1~7 的实测结论决定了分层：
  · 姿态性应答、记账式口吻、口语接头词 —— 人类语料 0 命中（加边界后），可做 blocking
  · 路标词（首先/其次/最后/此外/总而言之/值得注意的是）、语态词（表面看是/归根结底/往深了说）
    —— 人写文档里正常出现（实测 6 次路标 + 1 次收尾），只能做 advisory

本脚本验证四件事：
  A1 人类语料上 blocking 词表 0 误报        （要求 0）
  A2 人类语料上 advisory 词表命中情况       （预期 >0，正是不能 block 的原因）
  B1 教程 16 行构造样本，blocking 部分全命中 （要求全中）
  B2 教程 16 行构造样本，advisory 部分全命中 （要求全中）
  C  AI 真实稿上的命中                     （只报，看区分度）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from docx import Document
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

B = r"(?:^|[，。！？；：、\s“”\"'（）()【】\n])"
E = r"(?:[，。！？；：、\s“”\"'（）()【】\n]|$)"

# ---- blocking：独立成句才算八股，人类正式文本不会这么写 ----
BLOCK = {
    "fish-posture-reply": {
        "label": "姿态性应答",
        "items": ["我认", "我不拦", "你去，我跟", "这句话稳", "我记下了", "比之前的都重",
                  "我记住了", "这话我留着", "我收下了", "这话我收下了", "我认了",
                  "认下来", "认这个", "认得实", "这个账我记住了", "我不猜了"],
        "fix": "删掉姿态应答，从事实开始写",
    },
    "fish-ledger-tone": {
        "label": "记账式口吻",
        "items": ["你自己掂量", "你掂量", "问别人还是问自己", "我不催你", "我留着",
                  "这话是ta告诉你的"],
        "fix": "改成明确的判断或动作，不写记账式收尾",
    },
    "fish-habit-phrase": {
        "label": "口语接头词",
        "items": ["这条我认", "这流程我熟", "说到这", "你发现没", "说来有趣",
                  "你不是一个人", "马上去行动"],
        "fix": "删掉口语接头词，直接说内容",
    },
}

# ---- advisory：人类也在用，只能提示 ----
ADVISORY = {
    "fish-road-sign-overuse": {
        "label": "路标词（需看密度，单次不算错）",
        "items": ["总而言之", "首先", "其次", "最后", "此外", "值得注意的是"],
        "fix": "一篇里出现 1~2 次可以；段段都用就删掉，直接写内容",
    },
    "fish-vague-judgement": {
        "label": "语态词（人也在用，看是否当结论）",
        "items": ["表面看是", "归根结底", "归根到底", "往深了说", "说到底", "本质上"],
        "right_boundary": False,
        "fix": "如果这句就是结论，换成具体原因；如果只是过渡，可留",
    },
    "fish-not-but": {
        "label": "对仗句「不是 X 而是 Y」",
        "pattern": r"不是[^。！？；\n]{0,20}?[，,]?\s*(?:而|就是)是",
        "fix": "拆成两个具体陈述；人写的教学设计里也出现过，按密度提示",
    },
}

BLOCK_SAMPLES = [
    ("fish-posture-reply", "这句话稳。"),
    ("fish-posture-reply", "我记下了。"),
    ("fish-posture-reply", "比之前的都重。"),
    ("fish-posture-reply", "我认。"),
    ("fish-posture-reply", "我不拦。"),
    ("fish-posture-reply", "你去，我跟。"),
    ("fish-habit-phrase", "这条我认。"),
    ("fish-habit-phrase", "这流程我熟。"),
    ("fish-habit-phrase", "说到这，我想起一件事。"),
    ("fish-habit-phrase", "你发现没，大家都这样。"),
    ("fish-habit-phrase", "说来有趣，结果反了。"),
    ("fish-habit-phrase", "你不是一个人。"),
    ("fish-habit-phrase", "马上去行动。"),
]
ADVISORY_SAMPLES = [
    ("fish-road-sign-overuse", "总而言之，这样做是对的。"),
    ("fish-road-sign-overuse", "首先，要明确目标。"),
    ("fish-road-sign-overuse", "其次，要拆解任务。"),
    ("fish-road-sign-overuse", "最后，要复盘结果。"),
    ("fish-road-sign-overuse", "此外，还要注意风险。"),
    ("fish-road-sign-overuse", "值得注意的是，成本上升了。"),
    ("fish-vague-judgement", "表面看是这样。"),
    ("fish-vague-judgement", "归根结底是投入不足。"),
    ("fish-vague-judgement", "往深了说，是机制问题。"),
    ("fish-not-but", "这不是巧合，而是一种注定。"),
]

BENCH = [
    r"C:\0.PPT标杆库\副本理论现实知行(1).pptx",
    r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx",
]
HUMAN = BENCH + [
    r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——老楼加装电梯 (2).docx",
    r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——让戈壁的风点亮东部的灯.docx",
    r"D:\0.DSH系统工作区\4.系统工作区\刘飞202430501219疏导教育法.docx",
    r"D:\0.DSH系统工作区\4.系统工作区\docx-format-fix\第23期预备党员转正大会会议记录（规范格式）.docx",
]
AI_DECKS = [
    r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx",
    r"C:\0.Computer\ppt-helper\work37_图片流程测试\out\测试-白衣秉丹心.pptx",
    r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx",
    r"C:\0.Computer\ppt-helper\work40_3.7纯净验证\out\deck.pptx",
]


def walk(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from walk(sh.shapes)
        else:
            yield sh


def read_text(path: Path) -> str:
    if path.suffix.lower() == ".pptx":
        prs = Presentation(str(path))
        parts = []
        for slide in prs.slides:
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
        return "\n".join(parts)
    d = Document(str(path))
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for tb in d.tables:
        for row in tb.rows:
            for c in row.cells:
                if c.text.strip():
                    parts.append(c.text)
    return "\n".join(parts)


def scan_block(text: str) -> list[tuple[str, str]]:
    hits = []
    for code, spec in BLOCK.items():
        for w in spec["items"]:
            if re.search(B + re.escape(w) + E, text):
                hits.append((code, w))
    return hits


def scan_advisory(text: str) -> list[tuple[str, str]]:
    hits = []
    for code, spec in ADVISORY.items():
        if "items" in spec:
            rb = spec.get("right_boundary", True)
            tail = E if rb else ""
            for w in spec["items"]:
                if re.search(B + re.escape(w) + tail, text):
                    hits.append((code, w))
        if "pattern" in spec:
            for m in re.finditer(spec["pattern"], text):
                hits.append((code, m.group(0)))
    return hits


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    print("A. 人类语料（2 标杆 PPT + 4 人写文档）")
    print("-" * 74)
    fp_block = 0
    fp_adv = 0
    for p in HUMAN:
        path = Path(p)
        if not path.is_file():
            print(f"  !! 缺 {path.name}")
            continue
        text = read_text(path)
        chars = len(re.sub(r"\s", "", text))
        hb = scan_block(text)
        ha = scan_advisory(text)
        fp_block += len(hb)
        fp_adv += len(ha)
        print(f"  {path.name[:38]:<40}{chars:>6}字  blocking={len(hb)}  advisory={len(ha)}")
        if ha:
            print(f"      advisory 命中：{[(c, w) for c, w in ha][:6]}")
    print(f"\n  blocking 误报合计 = {fp_block}（要求 0）")
    print(f"  advisory 命中合计 = {fp_adv}（预期 >0，这正是不能 block 的证据）")

    print("\nB. 教程构造样本")
    print("-" * 74)
    b_ok = sum(1 for exp, s in BLOCK_SAMPLES if any(c == exp for c, _ in scan_block(s)))
    a_ok = sum(1 for exp, s in ADVISORY_SAMPLES if any(c == exp for c, _ in scan_advisory(s)))
    for exp, s in BLOCK_SAMPLES:
        got = [w for c, w in scan_block(s) if c == exp]
        print(f"  {'✓' if got else '✗'} block   [{exp}] {s} -> {got}")
    for exp, s in ADVISORY_SAMPLES:
        got = [w for c, w in scan_advisory(s) if c == exp]
        print(f"  {'✓' if got else '✗'} advisory[{exp}] {s} -> {got}")
    print(f"\n  blocking 样本命中 {b_ok}/{len(BLOCK_SAMPLES)}；advisory 样本命中 {a_ok}/{len(ADVISORY_SAMPLES)}")

    print("\nC. AI 真实稿（只报）")
    print("-" * 74)
    ai_rows = []
    for p in AI_DECKS:
        path = Path(p)
        if not path.is_file():
            continue
        text = read_text(path)
        chars = len(re.sub(r"\s", "", text))
        hb, ha = scan_block(text), scan_advisory(text)
        ai_rows.append({"name": path.name, "chars": chars,
                        "blocking": len(hb), "advisory": len(ha),
                        "hits": [w for _, w in hb + ha][:6]})
        print(f"  {path.name[:38]:<40}{chars:>6}字  blocking={len(hb)}  advisory={len(ha)}  {[w for _,w in hb+ha][:4]}")

    total_samples = len(BLOCK_SAMPLES) + len(ADVISORY_SAMPLES)
    verdict = fp_block == 0 and b_ok == len(BLOCK_SAMPLES) and a_ok == len(ADVISORY_SAMPLES)
    print("\n" + "=" * 74)
    print(f"分层规则形态：{'成立' if verdict else '不成立'}")
    print(f"  blocking 误报 {fp_block} / 样本命中 {b_ok}/{len(BLOCK_SAMPLES)}")
    print(f"  advisory 命中 {a_ok}/{len(ADVISORY_SAMPLES)}")

    out = Path(__file__).with_name("probe_layered_result.json")
    out.write_text(json.dumps({
        "human_false_positive_blocking": fp_block,
        "human_hits_advisory": fp_adv,
        "block_hit": b_ok, "block_total": len(BLOCK_SAMPLES),
        "adv_hit": a_ok, "adv_total": len(ADVISORY_SAMPLES),
        "ai_decks": ai_rows,
        "verdict": verdict,
    }, ensure_ascii=False, indent=2), encoding="utf-8-sig")
    print(f"\n结果已存 {out}")
    return 0 if verdict else 2


if __name__ == "__main__":
    raise SystemExit(main())