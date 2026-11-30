#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""specgate 的夹具矩阵（开发用，不进生产包）。

每个用例 = 一份 11/12 JSON + 期望退出码；跑子进程取真实 exit code。
用法：python debug/validation/test_specgate.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE = HERE.parent / "ppt-pipeline.assets" / "specgate.py"
TYPE_MD = (HERE.parent / "ppt-pipeline.assets" / "skill-package"
           / "PPT技能包-带模板" / "通用（未指定类型）" / "PPT技能包-通用（未指定类型）.md")


def real_lines() -> list[tuple[int, str]]:
    """从真实类型文件里挑三行可引用的原文（保证夹具用的是真引用）。"""
    lines = TYPE_MD.read_text(encoding="utf-8").splitlines()
    picked = []
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if 20 <= len(s) <= 60 and not s.startswith(("#", "|", "---", "```", "!")):
            picked.append((i, s))
        if len(picked) >= 6:
            break
    if len(picked) < 3:
        raise SystemExit("类型文件里挑不到可引用行")
    return picked[:3]


CITES = real_lines()
TF = "通用（未指定类型）/PPT技能包-通用（未指定类型）.md"

OVERVIEWS = list((HERE.parent / "ppt-pipeline.assets" / "skill-package"
                  / "PPT技能包-带模板").rglob("*总览.jpg"))
OVERVIEW_REL = None
if OVERVIEWS:
    OVERVIEW_REL = str(OVERVIEWS[0].relative_to(
        HERE.parent / "ppt-pipeline.assets" / "skill-package"))


def spec_ok() -> dict:
    return {
        "type": "宣讲型",
        "type_file": TF,
        "read_lines": 1200,
        "citations": [
            {"id": f"C{i+1}", "file": TF, "line": ln, "quote": q, "used_for": "版式轮换"}
            for i, (ln, q) in enumerate(CITES)
        ],
        "samples": [{"overview": OVERVIEW_REL or TF, "borrow": "满版页与纯文字页交替的节奏"}],
    }


def pages_ok(n: int = 6, container: int = 1) -> dict:
    pages = []
    for i in range(1, n + 1):
        if i <= container:
            pages.append({"page": i, "role": "section", "anchor_type": "structure",
                          "anchor": "第壹章", "content_bound": False,
                          "layout_reason": "章节页只负责分隔与换气", "to_oral": []})
        else:
            pages.append({"page": i, "role": "content", "anchor_type": "number",
                          "anchor": "200 余人", "content_bound": True,
                          "layout_reason": "这一页只讲一个数字，用大字号压住版面",
                          "to_oral": ["接回的路线"], "onscreen_chars": 24})
    return {"deck_type": "宣讲型", "pages": pages}


def write(d: Path, spec, pages) -> None:
    if spec is not None:
        (d / "11-规范引用.json").write_text(
            json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    if pages is not None:
        (d / "12-页锚点.json").write_text(
            json.dumps(pages, ensure_ascii=False), encoding="utf-8")


def run(d: Path, extra: list[str] | None = None) -> tuple[int, str]:
    p = subprocess.run([sys.executable, str(GATE), "check", str(d), *(extra or [])],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=120)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main() -> int:
    cases: list[tuple[str, dict | None, dict | None, int, list[str], str]] = []

    cases.append(("01 完整合规", spec_ok(), pages_ok(), 0, [], "规范关通过"))

    s = spec_ok(); s["citations"][0]["line"] = 999999
    cases.append(("02 引用行号越界", s, pages_ok(), 2, [], "行号越界"))

    s = spec_ok(); s["citations"][0]["quote"] = "这句话类型文件里绝对没有"
    cases.append(("03 引用原文编造", s, pages_ok(), 2, [], "对不上"))

    s = spec_ok(); s["citations"] = s["citations"][:2]
    cases.append(("04 引用不足3条", s, pages_ok(), 2, [], "至少要 3 条"))

    s = spec_ok(); s["samples"] = []
    cases.append(("05 没写示范图", s, pages_ok(), 2, [], "没写 samples"))

    s = spec_ok(); s["samples"][0]["overview"] = "不存在/总览.jpg"
    cases.append(("06 示范图不存在", s, pages_ok(), 2, [], "示范图 S1 不存在"))

    s = spec_ok(); s["samples"][0]["borrow"] = "好看"
    cases.append(("07 借什么写太短", s, pages_ok(), 2, [], "没写借什么"))

    s = spec_ok(); s["type"] = "脱口秀型"
    cases.append(("08 类型没落档", s, pages_ok(), 2, [], "不在类型档案里"))

    p = pages_ok(); p["pages"][2]["anchor_type"] = "vibes"
    cases.append(("09 锚点类型非法", spec_ok(), p, 2, [], "不在本类型白名单"))

    p = pages_ok(); p["pages"][2]["layout_reason"] = "好"
    cases.append(("10 版式理由太短", spec_ok(), p, 2, [], "layout_reason 太短"))

    p = pages_ok(); p["deck_type"] = "讲课比赛型"
    cases.append(("11 两处类型不一致", spec_ok(), p, 2, [], "两处类型不一致"))

    cases.append(("12 老工程（两件都没有）", None, None, 3, [], "未评估"))

    cases.append(("13 只有规范引用没有页锚点", spec_ok(), None, 2, [], "缺 12-页锚点"))

    p = pages_ok(n=10, container=9)   # 90% 容器页
    cases.append(("14 容器页超限(默认=提示)", spec_ok(), p, 0, [], "容器页"))
    cases.append(("15 容器页超限(--strict=拦)", spec_ok(), p, 2, ["--strict"], "容器页"))

    p = pages_ok(); p["pages"][0]["anchor_type"] = "number"   # 声明数字却没 content_bound
    del p["pages"][0]["content_bound"]
    cases.append(("16 声明了锚点却没标content_bound", spec_ok(), p, 2, [], "content_bound"))

    p = pages_ok(); p["pages"] = []
    cases.append(("17 页锚点是空的", spec_ok(), p, 2, [], "没有 pages"))

    fails = 0
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for name, spec, pages, want, extra, must in cases:
            d = root / name.split()[0]
            d.mkdir()
            write(d, spec, pages)
            code, out = run(d, extra)
            ok = code == want and (must in out)
            if not ok:
                fails += 1
            print(f"{'✓' if ok else '✗'} {name:<32} exit={code}（期望 {want}）"
                  + ("" if must in out else f"  ← 输出里没有「{must}」"))
            if not ok:
                for ln in out.strip().splitlines()[-6:]:
                    print(f"      {ln}")

    print()
    print(f"合计 {len(cases)} 例，通过 {len(cases)-fails}，失败 {fails}")
    return 2 if fails else 0


if __name__ == "__main__":
    sys.exit(main())