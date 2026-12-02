#!/usr/bin/env python3
"""rework 自检：解析 / 返工单 / 打转 / 回归 / 签收。

要守住四件事：
  · 门禁不过 → 出返工单，且每条 error 都带「改什么」
  · 一个字没改再跑 → 判打转（exit 3），不许假装在进步
  · 改完之后 → exit 0，能签收
  · 越改越差 → 明确标"回归"

用法：python new/tests/test_rework.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL_DIR = HERE.parent / "rework"
TOOL = TOOL_DIR / "rework.py"

PASSED = 0
FAILED = 0

SOURCE = ("党的二十大报告指出，全面从严治党永远在路上，党的自我革命永远在路上。"
          "必须持之以恒推进全面从严治党，深入推进新时代党的建设新的伟大工程，"
          "以党的自我革命引领社会革命。")


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED += 1
        print(f"[FAIL] {name}" + (f" —— {detail}" if detail else ""))


def load_tool():
    spec = importlib.util.spec_from_file_location("rework", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rework"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def write_spec(root: Path) -> None:
    spec = json.loads((root / "02-需求规格.json").read_text(encoding="utf-8"))
    spec["context"].update({"topic": "全面从严治党", "audience": "教师", "occasion": "宣讲",
                            "duration_min": 45, "pages_target": 2, "deck_type": "宣讲"})
    # 环境关是硬门禁：fixture 必须有 00-环境自检.json（pass=true）
    (root / "00-环境自检.json").write_text(json.dumps({
        "schema": "ppt-pipeline.envcheck.v1",
        "ppt_master_enabled": True,
        "ppt_master_version": "6.10.0",
        "pass": True,
        "items": [{"key": "python_version", "label": "Python 版本", "ok": True,
                   "required": True, "detail": "fixture"}],
    }, ensure_ascii=False), encoding="utf-8")
    (root / "02-需求规格.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")


def write_bad_blueprints(root: Path) -> None:
    (root / "materials").mkdir(exist_ok=True)
    (root / "materials" / "原文.md").write_text(SOURCE, encoding="utf-8")
    (root / "05-内容蓝图.json").write_text(json.dumps({"slides": [
        {"no": "01", "title": "从严治党", "bullets": ["给教师的思政课"], "notes": ""},
        {"no": "02", "title": "两个永远在路上", "bullets": [SOURCE], "notes": "照着念。"},
    ]}, ensure_ascii=False), encoding="utf-8")
    (root / "06-逻辑蓝图.json").write_text(json.dumps({
        "promise": "", "payoff": "",
        "slides": [
            {"no": "01", "role": "cover", "pov": "从严治党", "relation": "open",
             "structure": "list", "visual": "cards", "elements": []},
            {"no": "02", "role": "content", "pov": "五个方面", "relation": "parallel",
             "structure": "list", "visual": "cards", "elements": [{"kind": "卡片", "expresses": "list"}]},
        ]}, ensure_ascii=False), encoding="utf-8")


def write_good_blueprints(root: Path) -> None:
    (root / "05-内容蓝图.json").write_text(json.dumps({"slides": [
        {"no": "01", "title": "从严治党", "bullets": ["给教师的思政课"],
         "notes": "今天只讲一件事：把它当成长期状态，而不是一次活动。"},
        {"no": "02", "title": "两个「永远在路上」",
         "bullets": ["管党治党：没有完成时", "自我革命：没有完成时", "落点：以自我革命引领社会革命"],
         "notes": "总书记用两个「永远在路上」说明长期性：管党治党不是一次集中学习，"
                  "自我革命也不是一次整顿，它是持续状态；落到我们身上，就是每年都有可检验的改进。"},
    ]}, ensure_ascii=False), encoding="utf-8")
    (root / "06-逻辑蓝图.json").write_text(json.dumps({
        "promise": "全面从严治党不是一次活动，而是长期自我革命",
        "payoff": "所以落到我们身上，是每年可检验的改进",
        "slides": [
            {"no": "01", "role": "cover", "pov": "管党治党没有完成时", "relation": "open",
             "structure": "evidence", "visual": "quote",
             "elements": [{"kind": "引文块", "expresses": "evidence"}]},
            {"no": "02", "role": "content", "pov": "两个「永远在路上」说明它是长期状态",
             "relation": "evidence", "ref": "01", "structure": "cause", "visual": "arrow-chain",
             "elements": [{"kind": "因果链", "expresses": "cause"}]},
        ]}, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    m = load_tool()

    print("=" * 70)
    print("1. 输出解析（门禁文本 → 结构化条目）")
    print("=" * 70)
    sample = """  · 提示 [第03页] notes_thin：口播稿只有上屏的 1.20 倍
  ✗ [第02页] verbatim_copy：照搬率 1.00 ≥ 0.7：这段几乎原样来自材料
  ✗ [全篇] missing_promise：没有写出全篇承诺
"""
    parsed = m.parse_output(sample)
    check("解析出 3 条", len(parsed) == 3, str(parsed))
    levels = [p[0] for p in parsed]
    check("级别正确", levels == ["warn", "error", "error"], str(levels))
    check("页码正确", parsed[0][1] == "第03页", str(parsed[0]))
    check("code 正确", parsed[1][2] == "verbatim_copy", str(parsed[1]))
    check("message 保留", "照搬率" in parsed[1][3], str(parsed[1]))

    print()
    print("=" * 70)
    print("2. 改法提示（fix-hint）")
    print("=" * 70)
    check("有 fix 提示", bool(m.fix_for("verbatim_copy", ""))
          and "拆" in m.fix_for("verbatim_copy", ""))
    check("逻辑码有提示", "promise" in m.fix_for("missing_promise", ""))
    check("像素码有提示", "降饱和" in m.fix_for("强彩饱和度", ""))
    check("未知码给兜底", "复验" in m.fix_for("某个没见过的码", ""))

    print()
    print("=" * 70)
    print("3. 端到端：不过 → 打回 → 打转 → 修好 → 签收")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "proj"
        run("init", str(root)) if False else None
        # 用 flowcheck 建骨架（保证 02 文件格式一致）
        subprocess.run([sys.executable, str(HERE.parent / "flowcheck" / "flowcheck.py"),
                        "init", str(root), "--name", "演示"],
                       capture_output=True, text=True, encoding="utf-8")
        write_spec(root)
        write_bad_blueprints(root)

        r = run("run", str(root))
        check("有问题 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        ticket_path = root / "返工单.json"
        check("生成返工单.json", ticket_path.is_file())
        payload = json.loads(ticket_path.read_text(encoding="utf-8"))
        codes = {t["code"] for t in payload["tickets"] if t["level"] == "error"}
        check("抓到照搬", "verbatim_copy" in codes, str(codes))
        check("抓到缺承诺", "missing_promise" in codes, str(codes))
        check("每条 error 都带 fix",
              all(t["fix"] for t in payload["tickets"] if t["level"] == "error"),
              str(payload["tickets"][:2]))
        check("生成了人读的返工单.md", (root / "返工单.md").is_file())

        r = run("run", str(root))
        check("一个字没改再跑 → exit 3（打转）", r.returncode == 3, r.stdout)
        check("明确写出打转", "打转" in r.stdout, r.stdout)
        r = run("status", str(root))
        check("status 提示打转", "打转" in r.stdout, r.stdout)

        write_good_blueprints(root)
        r = run("run", str(root))
        check("改好 → exit 0", r.returncode == 0, r.stdout + r.stderr)
        r = run("accept", str(root), "--note", "演示全绿")
        check("签收成功", r.returncode == 0, r.stdout)
        log = json.loads((root / "rework-log.json").read_text(encoding="utf-8"))
        check("日志记了 3 轮", len(log["rounds"]) == 3, str(len(log["rounds"])))
        check("末轮 error 为 0", log["rounds"][-1]["errors"] == 0, str(log["rounds"][-1]))

        # 回归：故意改坏（上屏塞两段原文）
        (root / "05-内容蓝图.json").write_text(json.dumps({"slides": [
            {"no": "01", "title": "从严治党", "bullets": [SOURCE, SOURCE[:80]], "notes": "x"},
        ]}, ensure_ascii=False), encoding="utf-8")
        r = run("run", str(root))
        payload = json.loads((root / "返工单.json").read_text(encoding="utf-8"))
        check("改坏后 exit 2", r.returncode == 2, r.stdout)
        check("标记回归", payload.get("regressed") is True, str(payload.get("regressed")))

        r = run("accept", str(root))
        check("有 error 时不许签收", r.returncode == 2, r.stdout)

    print()
    print("=" * 70)
    print("4. 边界")
    print("=" * 70)
    r = run("run", str(Path(tempfile.gettempdir()) / "绝不存在的项目目录"))
    check("目录不存在 → 非 0", r.returncode != 0)
    r = run("status", str(Path(tempfile.gettempdir()) / "绝不存在的项目目录2"))
    check("没跑过的项目 status 给引导", "还没有跑过" in r.stdout or r.returncode != 0, r.stdout)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
