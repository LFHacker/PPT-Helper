#!/usr/bin/env python3
"""探针 2：用户自己写的文档（教学设计 / 汇报材料）里，教程词表会不会误报。

关键问题：教程说禁「首先/其次/最后/此外/总而言之」，但这是聊天口径。
中文书面语里这些是正常路标。如果人写的材料里也高频出现，
那这条在 PPT / 文档场景只能做 advisory，不能 blocking。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from docx import Document

CANDIDATES = [
    r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——老楼加装电梯 (2).docx",
    r"D:\0.DSH系统工作区\4.系统工作区\项目式学习活动设计——让戈壁的风点亮东部的灯.docx",
    r"D:\0.DSH系统工作区\4.系统工作区\刘飞202430501219疏导教育法.docx",
    r"D:\0.DSH系统工作区\4.系统工作区\docx-format-fix\第23期预备党员转正大会会议记录（规范格式）.docx",
]

# 分组统计：路标词 vs 姿态短句 vs 套话
GROUPS = {
    "路标词(书面语常态)": ["首先", "其次", "最后", "此外", "值得注意的是", "总而言之", "综上"],
    "姿态性应答": ["我认", "我不拦", "我记下了", "这句话稳", "你去，我跟"],
    "记账式": ["我记下", "我收下", "这个账我记住"],
    "格言收尾": ["说到底", "本质上", "归根结底", "归根到底", "一句话：", "一句话:"],
    "对仗骨架": [],  # 用正则
}
PATTERNS = {
    "不是X而是Y": r"不是[^。！？；\n]{0,20}?[，,]?\s*(?:而|就是)是",
    "与其说A不如说B": r"与其说[^。！？\n]{0,20}?不如说",
    "表面看是": r"表面(?:上)?看(?:来|上去)?(?:是|像)",
}


def docx_text(path: Path) -> str:
    d = Document(str(path))
    parts = [p.text.strip() for p in d.paragraphs if p.text.strip()]
    for tb in d.tables:
        for row in tb.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    rows = []
    for p in CANDIDATES:
        path = Path(p)
        if not path.is_file():
            print(f"!! 缺 {path}")
            continue
        text = docx_text(path)
        chars = len(re.sub(r"\s", "", text))
        rec = {"file": path.name, "chars": chars, "groups": {}, "patterns": {}}
        for gname, words in GROUPS.items():
            hits = {w: text.count(w) for w in words if text.count(w)}
            rec["groups"][gname] = hits
        for pname, pat in PATTERNS.items():
            found = [m.group(0) for m in re.finditer(pat, text)]
            if found:
                rec["patterns"][pname] = found
        rows.append(rec)

        print("=" * 70)
        print(f"{path.name}  {chars} 字")
        for gname in GROUPS:
            hits = rec["groups"][gname]
            print(f"  {gname}: {hits or '无'}")
        if rec["patterns"]:
            for k, v in rec["patterns"].items():
                print(f"  对仗 {k}: {len(v)} 次 {v[:2]}")
        else:
            print("  对仗句式: 无")

    out = Path(__file__).with_name("probe_human_result.json")
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8-sig")

    print("\n" + "=" * 70)
    print("汇总：路标词在人类文档里的总次数")
    agg: dict[str, int] = {}
    for r in rows:
        for w, c in r["groups"]["路标词(书面语常态)"].items():
            agg[w] = agg.get(w, 0) + c
    print(sorted(agg.items(), key=lambda kv: -kv[1]))
    print(f"\n结果已存 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())