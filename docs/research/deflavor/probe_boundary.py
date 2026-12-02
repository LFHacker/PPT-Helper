#!/usr/bin/env python3
"""探针 8（原型验证）：唯一能站住的判据形态——精确词形 + 边界 + 出现即命中。

为什么只验这一种：探针 1~7 已把其余候选全部否掉——
  · 教程词表裸匹配：人写语料 3 次命中，全部是「我认识到」子串误报
  · 对仗句：人写教学设计里有 4 次，不能当硬判据
  · 路标词：人写文档 6 次，正常书面语
  · 空转大词：标杆密度最高（1.74/K vs 人写 0.45/K），方向反了
  · 标点密度、句长波动、破折号从句：AI 稿样本仅 391~3174 字，全部重叠

本脚本验证：
  A. 加边界后，人类语料（2 标杆 + 3 人写）是否 0 误报
  B. 教程 16 条构造样本是否全命中
若 A=0 且 B=16，则这套规则可以当 blocking 判据。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from docx import Document
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

# ---------------------------------------------------------------- 边界
# 左右边界 = 标点 / 空白 / 行首行尾。带边界的词才是"独立成句"，才算八股。
B = r"(?:^|[，。！？；：、\s“”\"'（）()【】\n])"
E = r"(?:[，。！？；：、\s“”\"'（）()【】\n]|$)"

# 教程（一）高频短句套话 6 条 + （二）习惯短句里的姿态/记账类
# 只收"人不会在正式文本里独立成句说出来"的词。路标词、大词已排除（探针实测）。
FISH = {
    # 组 1：姿态性应答（教程 一）
    "fish-posture-reply": {
        "label": "姿态性应答",
        "items": ["我认", "我不拦", "你去，我跟", "这句话稳", "我记下了", "比之前的都重",
                  "我记住了", "我记着", "这话我留着", "我收下了", "这话我收下了",
                  "这个账我记住了", "认下来", "认这个", "认得实", "我认了"],
        "fix": "删掉姿态应答，直接从事实开始写",
    },
    # 组 2：记账式口吻
    "fish-ledger-tone": {
        "label": "记账式口吻",
        "items": ["这话我记下了", "这话是ta告诉你的", "你自己掂量", "你掂量",
                  "问别人还是问自己", "我不催你", "不催", "我留着"],
        "fix": "改成明确的判断或动作，不写记账式收尾",
    },
    # 组 3：AI 习惯短句（教程 二）里人不会独立成句用的
    "fish-habit-phrase": {
        "label": "AI 习惯短句",
        "items": ["这条我认", "这流程我熟", "说到这", "你发现没", "说来有趣",
                  "你不是一个人", "马上去行动", "说的是"],
        "fix": "删掉口语化接头词，直接说内容",
    },
}

# 教程 16 条构造样本（用于 B 项验收；每条给一个必然命中的句子）
SAMPLES = [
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
    ("fish-habit-phrase", "总而言之，这样做是对的。"),
    ("fish-habit-phrase", "首先，要明确目标。"),
    ("fish-habit-phrase", "其次，要拆解任务。"),
    ("fish-habit-phrase", "最后，要复盘结果。"),
    ("fish-habit-phrase", "此外，还要注意风险。"),
    ("fish-habit-phrase", "值得注意的是，成本上升了。"),
    ("fish-posture-reply", "表面看是这样。"),
    ("fish-posture-reply", "归根结底是投入不足。"),
    ("fish-posture-reply", "往深了说，是机制问题。"),
]

BENCH = [
    r"C:\0.PPT标杆库\副本理论现实知行(1).pptx",
    r"C:\0.Computer\ppt-helper\new\inputs\B-朋友做的-价值判断和价值选择.pptx",
]
AI_DECKS = [
    r"C:\0.Computer\ppt-helper\work41_延安文艺座谈会\out\延安文艺座谈会.pptx",
    r"C:\0.Computer\ppt-helper\work37_图片流程测试\out\测试-白衣秉丹心.pptx",
    r"C:\0.Computer\ppt-helper\work38_图区规则重做\out\班会破冰-图区规则版_v4效果随图缩放.pptx",
    r"C:\0.Computer\ppt-helper\work40_3.7纯净验证\out\deck.pptx",
]
HUMAN_DOCX = [
    r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——老楼加装电梯 (2).docx",
    r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——让戈壁的风点亮东部的灯.docx",
    r"D:\0.DSH系统工作区\4.系统工作区\刘飞202430501219疏导教育法.docx",
    r"D:\0.DSH系统工作区\4.系统工作区\docx-format-fix\第23期预备党员转正大会会议记录（规范格式）.docx",
]


def walk(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from walk(sh.shapes)
        else:
            yield sh


def deck_text(path: Path) -> str:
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


def docx_text(path: Path) -> str:
    d = Document(str(path))
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for tb in d.tables:
        for row in tb.rows:
            for c in row.cells:
                if c.text.strip():
                    parts.append(c.text)
    return "\n".join(parts)


def scan(text: str) -> list[tuple[str, str, str]]:
    hits = []
    for code, spec in FISH.items():
        for word in spec["items"]:
            pat = B + re.escape(word) + E
            for m in re.finditer(pat, text):
                hits.append((code, word, m.group(0).strip()))
    return hits


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    print("A. 人类语料误报检查（要求全 0）")
    print("-" * 70)
    total_fp = 0
    for p in BENCH + HUMAN_DOCX:
        path = Path(p)
        if not path.is_file():
            print(f"  !! 缺 {path.name}")
            continue
        text = deck_text(path) if path.suffix.lower() == ".pptx" else docx_text(path)
        chars = len(re.sub(r"\s", "", text))
        hits = scan(text)
        total_fp += len(hits)
        mark = "✓ 0 误报" if not hits else f"✗ {len(hits)} 误报"
        print(f"  {mark}  {path.name[:40]:<42}{chars:>6} 字  {[h[1] for h in hits][:5]}")

    print(f"\n  人类语料误报合计：{total_fp}")

    print("\nB. 教程构造样本命中检查（要求全命中）")
    print("-" * 70)
    hit_n = 0
    for expect, sentence in SAMPLES:
        hits = scan(sentence)
        ok = any(h[0] == expect for h in hits)
        hit_n += 1 if ok else 0
        print(f"  {'✓' if ok else '✗'}  [{expect}] {sentence}  ->  {[h[1] for h in hits]}")

    print(f"\n  构造样本命中：{hit_n}/{len(SAMPLES)}")

    print("\nC. AI 稿实际命中（只报，不作验收）")
    print("-" * 70)
    for p in AI_DECKS:
        path = Path(p)
        if not path.is_file():
            continue
        text = deck_text(path)
        hits = scan(text)
        print(f"  {path.name[:40]:<42}{len(hits)} 次  {[h[1] for h in hits][:6]}")

    verdict = total_fp == 0 and hit_n == len(SAMPLES)
    print("\n" + "=" * 70)
    print(f"结论：{'规则形态成立（可做 blocking）' if verdict else '规则形态不成立，需要调整词表或边界'}")
    print(f"  人类语料误报 = {total_fp}（要求 0）")
    print(f"  构造样本命中 = {hit_n}/{len(SAMPLES)}（要求全中）")

    out = Path(__file__).with_name("probe_boundary_result.json")
    out.write_text(json.dumps({
        "false_positives": total_fp,
        "hits": hit_n, "total_samples": len(SAMPLES),
        "verdict": verdict,
    }, ensure_ascii=False, indent=2), encoding="utf-8-sig")
    return 0 if verdict else 2


if __name__ == "__main__":
    raise SystemExit(main())