#!/usr/bin/env python3
"""contentgate 自检：照搬 / 密度 / 条目 / 口播稿 / 跨页重复。

核心要守住的一条：**整段搬材料 → 必须 error**（照搬率 ≥0.70）；
真概括 → 不得误报（照搬率低、无 error）。

用法：python new/tests/test_contentgate.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL_DIR = HERE.parent / "contentgate"
TOOL = TOOL_DIR / "contentgate.py"

PASSED = 0
FAILED = 0

SOURCE = (
    "党的二十大报告指出，全面从严治党永远在路上，党的自我革命永远在路上。"
    "必须持之以恒推进全面从严治党，深入推进新时代党的建设新的伟大工程，"
    "以党的自我革命引领社会革命。我们要落实新时代党的建设总要求，"
    "健全全面从严治党体系，全面推进党的自我净化、自我完善、自我革新、自我提高。"
)


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED += 1
        print(f"[FAIL] {name}" + (f" —— {detail}" if detail else ""))


def load_tool():
    spec = importlib.util.spec_from_file_location("contentgate", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["contentgate"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def codes(findings) -> set[str]:
    return {f.code for f in findings}


def main() -> int:
    m = load_tool()
    budget = m.load_budget(None)
    sh = m.shingles(SOURCE, budget["copy_paste"]["shingle"])

    print("=" * 70)
    print("1. 照搬率：整段搬运 vs 真概括")
    print("=" * 70)
    copied = {"no": "01", "title": "全面从严治党", "bullets": [SOURCE[:110]],
              "notes": "照着原文念。"}
    summarized = {"no": "02", "title": "两个永远在路上",
                  "bullets": ["全面从严治党：永远在路上", "自我革命：永远在路上",
                              "以自我革命引领社会革命", "落脚点：长期执政能力"],
                  "notes": "总书记用两个「永远在路上」说明长期性：管党治党没有完成时，"
                           "自我革命也没有完成时。所以它不是一次活动，而是持续状态，"
                           "落到我们身上就是每年都要有可检验的改进。"}
    f_copy = m.check_slide(copied, sh, budget)
    f_summ = m.check_slide(summarized, sh, budget)
    ratio_copy = m.copy_ratio(copied["bullets"][0], sh, 12)
    ratio_summ = m.copy_ratio("\n".join(summarized["bullets"]), sh, 12)
    check("搬运段落照搬率 ≥0.70", ratio_copy >= 0.70, str(ratio_copy))
    check("搬运段落被判 verbatim_copy", "verbatim_copy" in codes(f_copy), str(codes(f_copy)))
    check("概括版照搬率 ≤0.30", ratio_summ <= 0.30, str(ratio_summ))
    check("概括版没有 verbatim_copy", "verbatim_copy" not in codes(f_summ), str(codes(f_summ)))
    check("概括版没有 error", not [f for f in f_summ if f.level == "error"],
          str([f.code for f in f_summ if f.level == "error"]))

    print()
    print("=" * 70)
    print("2. 密度：两头都要管（太多是搬运，太少是空页）")
    print("=" * 70)
    dense = {"no": "03", "title": "要点", "bullets": ["要" * 70, "点" * 70, "多" * 70], "notes": "x" * 400}
    f = m.check_slide(dense, sh, budget)
    check("上屏过长 → slide_too_dense", "slide_too_dense" in codes(f), str(codes(f)))
    thin = {"no": "04", "title": "要点", "bullets": ["一词"], "notes": "解释得比上屏多很多很多很多"}
    f = m.check_slide(thin, sh, budget)
    check("上屏过短 → 提示 slide_too_sparse", "slide_too_sparse" in codes(f), str(codes(f)))
    check("过短只是提示不是 error", not [x for x in f if x.level == "error"], str(codes(f)))

    print()
    print("=" * 70)
    print("3. 条目与标题长度")
    print("=" * 70)
    many = {"no": "05", "title": "多", "bullets": [f"第{i}个要点" for i in range(9)], "notes": "n" * 300}
    f = m.check_slide(many, sh, budget)
    check("9 条 → too_many_bullets", "too_many_bullets" in codes(f), str(codes(f)))
    longb = {"no": "06", "title": "长条", "bullets": ["这是一条非常长的要点它超过三十二个字所以应该被拦下来因为它已经是一段话了差不多"], "notes": "n" * 200}
    f = m.check_slide(longb, sh, budget)
    check("单条过长 → bullet_too_long", "bullet_too_long" in codes(f), str(codes(f)))
    longt = {"no": "07", "title": "这是一个特别长的标题它明显超过了二十个字的限制需要缩短", "bullets": ["甲", "乙"], "notes": "n" * 200}
    f = m.check_slide(longt, sh, budget)
    check("标题过长 → title_too_long", "title_too_long" in codes(f), str(codes(f)))

    print()
    print("=" * 70)
    print("4. 口播稿：上屏概括、口播展开")
    print("=" * 70)
    no_notes = {"no": "08", "title": "无稿", "bullets": ["要点一", "要点二"], "notes": ""}
    f = m.check_slide(no_notes, sh, budget)
    check("没有口播稿 → 提示 missing_notes", "missing_notes" in codes(f), str(codes(f)))
    thin_notes = {"no": "09", "title": "稿太短", "bullets": ["这是要点一的内容", "这是要点二的内容"],
                  "notes": "短。"}
    f = m.check_slide(thin_notes, sh, budget)
    check("口播稿太短 → 提示 notes_thin", "notes_thin" in codes(f), str(codes(f)))

    print()
    print("=" * 70)
    print("4.5 页面角色豁免（封面/章节页本来字少，不该误报）")
    print("=" * 70)
    cover = {"no": "00", "title": "全面从严治党", "bullets": ["给全州中小学教师的一堂思政课"],
             "notes": "", "role": "cover"}
    f = m.check_slide(cover, sh, budget)
    check("封面不报 slide_too_sparse", "slide_too_sparse" not in codes(f), str(codes(f)))
    check("封面不报 missing_notes", "missing_notes" not in codes(f), str(codes(f)))
    content_short = {"no": "01", "title": "要点", "bullets": ["一词"], "notes": "", "role": "content"}
    f = m.check_slide(content_short, sh, budget)
    check("正片页仍报 slide_too_sparse", "slide_too_sparse" in codes(f), str(codes(f)))
    dense_cover = dict(cover, bullets=["字" * 200], role="cover")
    f = m.check_slide(dense_cover, sh, budget)
    check("封面也受上限约束", "slide_too_dense" in codes(f), str(codes(f)))

    print()
    print("=" * 70)
    print("5. 跨页重复")
    print("=" * 70)
    dup = {"slides": [
        {"no": "10", "title": "甲", "bullets": ["以党的自我革命引领社会革命"], "notes": "n" * 200},
        {"no": "11", "title": "乙", "bullets": ["以党的自我革命引领社会革命"], "notes": "n" * 200},
    ]}
    findings = m.run_check(dup, SOURCE, budget)
    check("同一要点出现两页 → duplicate_bullet", "duplicate_bullet" in codes(findings), str(codes(findings)))

    print()
    print("=" * 70)
    print("6. CLI：读材料原文算照搬率")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "材料.md").write_text(SOURCE, encoding="utf-8")
        bp = root / "05-内容蓝图.json"
        bp.write_text(json.dumps({"slides": [{"no": "01", "title": "全面从严治党",
                                             "bullets": [SOURCE[:110]], "notes": "照着念"}]},
                                 ensure_ascii=False), encoding="utf-8")
        r = run("check", "--blueprint", str(bp), "--source", str(root / "材料.md"))
        check("搬运稿 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("报出 verbatim_copy", "verbatim_copy" in (r.stdout + r.stderr), r.stdout)
        check("报出统计行", "上屏合计" in r.stdout, r.stdout)

        bp.write_text(json.dumps({"slides": [
            {"no": "01", "title": "两个永远在路上",
             "bullets": ["全面从严治党永远在路上", "自我革命永远在路上", "以自我革命引领社会革命"],
             "notes": "总书记讲的是长期性，不是一次性活动；所以每年都要有可检验的改进，"
                      "这也是我们把学习贯彻落到推动发展上的理由。"}]}, ensure_ascii=False), encoding="utf-8")
        r = run("check", "--blueprint", str(bp), "--source", str(root / "材料.md"))
        check("概括稿 → exit 0", r.returncode == 0, r.stdout + r.stderr)

        r = run("check", "--blueprint", str(root / "不存在.json"))
        check("蓝图不存在 → exit 2", r.returncode == 2, r.stdout)

        r = run("init", "--pages", "3", "--out", str(root / "bp.json"))
        check("init 生成空蓝图", r.returncode == 0 and (root / "bp.json").is_file(), r.stdout)

    print()
    print("=" * 70)
    print("7. 阈值可覆盖（单一真源仍是一份 budget）")
    print("=" * 70)
    strict = m.load_budget(None)
    strict["slide_text_chars"]["max"] = 60
    f = m.check_slide({"no": "12", "title": "t", "bullets": ["甲" * 40, "乙" * 40], "notes": "n" * 300},
                      sh, strict)
    check("自定义上限生效", "slide_too_dense" in codes(f), str(codes(f)))

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
