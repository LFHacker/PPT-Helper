#!/usr/bin/env python3
"""designcheck 标题判据（DC-19 / DC-20）自检。

已知答案来自 2026-12-02 的实测（7 份稿）：
  · 人类稿 550 条标题候选：带完成体「了」0 条、带口语推进连接 0 条
  · AI 稿   90 条候选：带「了」6 条、带「也随之」1 条
判据必须在人类稿上零命中，才能上线。本测试用合成 pptx 固化这个方向，
不依赖任何本机真实稿子（换机器也能跑）。

顺带钉住三件容易回归的事：
  1. 词内的「了」不算完成体（为了 / 了解 / 饿了么）
  2. 模板占位残留（单击此处添加标题）不算标题
  3. 超过 30 字的加粗块按正文处理（人类会把正文段落加粗）

用法：python new/tests/test_headline.py
"""

from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

HERE = Path(__file__).resolve().parent
PACK = HERE.parents[1] / "debug" / "ppt-pipeline.assets"
TOOL = PACK / "designcheck.py"

PASSED = 0
FAILED = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED += 1
        print(f"[FAIL] {name}" + (f" —— {detail}" if detail else ""))


def load_tool():
    spec = importlib.util.spec_from_file_location("designcheck", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["designcheck"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def make_deck(path: Path, slides: list[list[tuple[str, bool, float]]]) -> None:
    """slides: 每页是 [(文本, 是否加粗, 字号)]，都写进一个文本框。"""
    from pptx import Presentation
    from pptx.util import Pt, Inches

    prs = Presentation()
    blank = prs.slide_layouts[6]
    for blocks in slides:
        slide = prs.slides.add_slide(blank)
        top = Inches(0.4)
        for text, bold, size in blocks:
            box = slide.shapes.add_textbox(Inches(0.6), top, Inches(12), Inches(0.6))
            para = box.text_frame.paragraphs[0]
            run = para.add_run()
            run.text = text
            run.font.bold = bold
            run.font.size = Pt(size)
            top += Inches(0.7)
    prs.save(str(path))


def codes_of(module, deck: Path) -> list[str]:
    return [f["code"] for f in module.headline_rules(deck)]


def main() -> int:
    if not TOOL.is_file():
        print(f"[FAIL] 找不到 {TOOL}")
        return 3
    dc = load_tool()

    # ---- 单元：词内「了」不算完成体 ----
    check("词内「了」不算完成体：为了", dc._has_completion_le("为了人民") is False)
    check("词内「了」不算完成体：了解", dc._has_completion_le("了解情况") is False)
    check("词内「了」不算完成体：饿了么", dc._has_completion_le("饿了么：率先发声") is False)
    check("完成体「了」要命中：完成了", dc._has_completion_le("完成了任务") is True)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        # ---- 人类式标题：全部合格，必须零命中 ----
        human = tmp / "human.pptx"
        make_deck(human, [
            [("历史背景", True, 21)],
            [("服务的对象：四种人", True, 21)],
            [("艺术源于生活，又高于生活", True, 24)],
            [("统一解放区文艺思想", True, 16)],
            [("以政治标准放在第一位，以艺术标准放在第二位", True, 21)],
            [("在普及基础上提高，在提高指导下普及", True, 24)],
            [("单击此处添加标题", True, 32)],            # 模板残留
            [("42", True, 28)],                           # 纯数字
            [("▲", True, 20)],                            # 纯符号
            [("这一整段是正文，长度明显超过三十个字，人类也会把正文段落加粗，所以不该当成标题来判", True, 18)],
        ])
        got = codes_of(dc, human)
        check("人类式标题零命中", got == [], f"实际命中 {got}")

        # ---- 材料原句占标题位：DC-19 + DC-20 ----
        bad = tmp / "bad.pptx"
        make_deck(bad, [[("队伍壮大了，问题也随之而来", True, 20)]])
        got = codes_of(dc, bad)
        check("叙述句占标题位 → DC-19", "DC-19" in got, f"实际 {got}")
        check("叙述句占标题位 → DC-20", "DC-20" in got, f"实际 {got}")

        # ---- 引文式：只有 DC-19，不该升成 error ----
        cite = tmp / "cite.pptx"
        make_deck(cite, [[("极大改变了中国人民的面貌", True, 20)]])
        got = codes_of(dc, cite)
        check("引文式只报 DC-19", got == ["DC-19"], f"实际 {got}")
        errs = [f for f in dc.headline_rules(cite) if f["level"] == "error"]
        check("引文式不升成 error", errs == [], f"实际 {errs}")

        # ---- 没加粗的正文句不该被判（标题层只认加粗/占位符/形状名）----
        plain = tmp / "plain.pptx"
        make_deck(plain, [[("队伍壮大了，问题也随之而来", False, 15)]])
        check("不加粗的正文句不判", codes_of(dc, plain) == [])

        # ---- 编号冲突：DC-17/DC-18 不该再出现在标题判据里 ----
        all_codes = set(codes_of(dc, bad)) | set(codes_of(dc, cite)) | set(codes_of(dc, human))
        check("标题判据不再占用 DC-17", "DC-17" not in all_codes)
        check("标题判据不再占用 DC-18", "DC-18" not in all_codes)

    print()
    print(f"通过 {PASSED}　失败 {FAILED}")
    return 0 if FAILED == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())