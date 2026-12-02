#!/usr/bin/env python3
"""logicgate 自检：主张链 / 关系 / 锚点 / 收束 / 结构→图形 / 装饰上限。

要守住的两条：
  · 全篇必须有承诺与回应，且每页有 POV 与关系（并列也算，但不能一直并列）
  · **声明的结构与所用图形必须匹配**（因果却用卡片堆 = 没表达逻辑）

用法：python new/tests/test_logicgate.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL_DIR = HERE.parent / "logicgate"
TOOL = TOOL_DIR / "logicgate.py"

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
    spec = importlib.util.spec_from_file_location("logicgate", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["logicgate"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def codes(findings) -> set[str]:
    return {f.code for f in findings}


def base_deck(m) -> dict:
    """一份能过门的样板：承诺→证据→递进→对比→收束。"""
    return {
        "promise": "全面从严治党不是一次活动，而是长期自我革命",
        "payoff": "所以落到我们身上，是每年可检验的改进，而非一次集中学习",
        "slides": [
            {"no": "01", "role": "cover", "pov": "管党治党没有完成时", "relation": "open",
             "structure": "evidence", "visual": "quote",
             "elements": [{"kind": "引文块", "expresses": "evidence"}]},
            {"no": "02", "role": "content", "pov": "两个永远在路上说明它是长期状态",
             "relation": "evidence", "ref": "01", "structure": "cause", "visual": "arrow-chain",
             "elements": [{"kind": "因果链", "expresses": "cause"}]},
            {"no": "03", "role": "content", "pov": "历史证明每逢关口都靠自我革命",
             "relation": "deepen", "ref": "02", "structure": "time", "visual": "timeline",
             "elements": [{"kind": "时间轴", "expresses": "time"}]},
            {"no": "04", "role": "content", "pov": "新形势下的风险是具体的",
             "relation": "contrast", "ref": "03", "structure": "compare", "visual": "two-column",
             "elements": [{"kind": "双栏", "expresses": "compare"}]},
            {"no": "05", "role": "content", "pov": "所以要的是可检验的年度改进",
             "relation": "conclude", "ref": "01", "structure": "progression", "visual": "stair",
             "elements": [{"kind": "阶梯", "expresses": "progression"}]},
        ],
    }


def main() -> int:
    m = load_tool()
    rules = m.load_rules()

    print("=" * 70)
    print("1. 样板应零 error 零提示")
    print("=" * 70)
    deck = base_deck(m)
    findings = m.check_deck(deck, rules)
    check("样板 0 error", not [f for f in findings if f.level == "error"],
          str([f.code for f in findings if f.level == "error"]))
    check("样板 0 提示", not [f for f in findings if f.level == "warn"],
          str([f.code for f in findings if f.level == "warn"]))

    print()
    print("=" * 70)
    print("2. 全篇：承诺 / 回应 / 收束位置")
    print("=" * 70)
    d = base_deck(m)
    d["promise"] = ""
    d["payoff"] = ""
    f = m.check_deck(d, rules)
    check("没有承诺 → missing_promise", "missing_promise" in codes(f), str(codes(f)))
    check("没有回应 → missing_payoff", "missing_payoff" in codes(f), str(codes(f)))

    d = base_deck(m)
    d["payoff"] = "谢谢大家"
    f = m.check_deck(d, rules)
    check("回应与承诺无关 → payoff_offsync", "payoff_offsync" in codes(f), str(codes(f)))

    d = base_deck(m)
    d["slides"][1]["relation"] = "conclude"   # 第 2 页就收束（5 页里只允许最后 3 页收束）
    f = m.check_deck(d, rules)
    check("提前收束 → early_conclude", "early_conclude" in codes(f), str(codes(f)))

    print()
    print("=" * 70)
    print("3. 每页：POV 与关系")
    print("=" * 70)
    d = base_deck(m)
    d["slides"][1]["pov"] = ""
    f = m.check_deck(d, rules)
    check("无主张 → missing_pov", "missing_pov" in codes(f), str(codes(f)))

    d = base_deck(m)
    d["slides"][1]["pov"] = "这一段主张写得特别长" * 6
    f = m.check_deck(d, rules)
    check("主张过长 → pov_too_long", "pov_too_long" in codes(f), str(codes(f)))

    d = base_deck(m)
    d["slides"][1]["relation"] = ""
    f = m.check_deck(d, rules)
    check("内容页无关系 → missing_relation", "missing_relation" in codes(f), str(codes(f)))

    d = base_deck(m)
    d["slides"][1]["relation"] = "瞎写的关系"
    f = m.check_deck(d, rules)
    check("未知关系 → unknown_relation", "unknown_relation" in codes(f), str(codes(f)))

    print()
    print("=" * 70)
    print("4. 锚点：证据必须指回它支撑的那一页")
    print("=" * 70)
    d = base_deck(m)
    d["slides"][1]["ref"] = ""
    f = m.check_deck(d, rules)
    check("缺锚点 → missing_ref", "missing_ref" in codes(f), str(codes(f)))

    d = base_deck(m)
    d["slides"][1]["ref"] = "99"
    f = m.check_deck(d, rules)
    check("锚点指向不存在页 → bad_ref", "bad_ref" in codes(f), str(codes(f)))

    d = base_deck(m)
    d["slides"][1]["ref"] = "04"
    f = m.check_deck(d, rules)
    check("锚点指后面 → ref_not_earlier", "ref_not_earlier" in codes(f), str(codes(f)))

    print()
    print("=" * 70)
    print("5. 结构 → 图形（核心判据）")
    print("=" * 70)
    d = base_deck(m)
    d["slides"][1].update({"structure": "cause", "visual": "cards"})
    f = m.check_deck(d, rules)
    check("因果却用卡片 → visual_mismatch", "visual_mismatch" in codes(f), str(codes(f)))
    msg = [x.message for x in f if x.code == "visual_mismatch"]
    check("说明里给出允许的图形", msg and "arrow-chain" in msg[0], str(msg))

    d = base_deck(m)
    d["slides"][1]["structure"] = "瞎写结构"
    f = m.check_deck(d, rules)
    check("未知结构 → unknown_structure", "unknown_structure" in codes(f), str(codes(f)))

    d = base_deck(m)
    d["slides"][1]["elements"] = [{"kind": "卡片堆", "expresses": "none"}]
    f = m.check_deck(d, rules)
    check("声明因果却没有图形表达它 → structure_unexpressed",
          "structure_unexpressed" in codes(f), str(codes(f)))

    d = base_deck(m)
    d["slides"][1]["elements"] = [{"kind": "时间轴", "expresses": "time"}]
    f = m.check_deck(d, rules)
    check("图形表达的结构与声明不一致 → element_structure_mismatch",
          "element_structure_mismatch" in codes(f), str(codes(f)))

    d = base_deck(m)
    d["slides"][1]["elements"] = [{"kind": "卡片", "expresses": "none"} for _ in range(4)]
    f = m.check_deck(d, rules)
    check("纯装饰超限 → too_many_decorations", "too_many_decorations" in codes(f), str(codes(f)))

    print()
    print("=" * 70)
    print("6. 全篇节奏：连续并列 / 关系单一 / 列表过多")
    print("=" * 70)
    pile = {"promise": "甲", "payoff": "甲", "slides": []}
    for i in range(1, 7):
        pile["slides"].append({"no": f"{i:02d}", "role": "cover" if i == 1 else "content",
                               "pov": f"第{i}页要点", "relation": "open" if i == 1 else "parallel",
                               "structure": "list", "visual": "cards",
                               "elements": [{"kind": "卡片", "expresses": "list"}]})
    f = m.check_deck(pile, rules)
    check("连续并列 → parallel_plateau", "parallel_plateau" in codes(f), str(codes(f)))
    check("关系单一 → few_relation_kinds", "few_relation_kinds" in codes(f), str(codes(f)))
    check("列表过多 → list_heavy", "list_heavy" in codes(f), str(codes(f)))

    print()
    print("=" * 70)
    print("7. CLI")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        good = root / "06-逻辑蓝图.json"
        good.write_text(json.dumps(base_deck(m), ensure_ascii=False), encoding="utf-8")
        r = run("check", "--blueprint", str(good))
        check("样板 → exit 0", r.returncode == 0, r.stdout + r.stderr)

        bad = json.loads(json.dumps(base_deck(m)))
        bad["promise"] = ""
        bad_path = root / "bad.json"
        bad_path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        r = run("check", "--blueprint", str(bad_path))
        check("缺承诺 → exit 2", r.returncode == 2, r.stdout)
        check("打印统计行", "共 5 页" in r.stdout, r.stdout)

        r = run("init", "--pages", "4", "--out", str(root / "new.json"))
        check("init 生成蓝图", r.returncode == 0 and (root / "new.json").is_file(), r.stdout)

        r = run("map")
        check("map 打印映射表", r.returncode == 0 and "因果链" in r.stdout, r.stdout[:200])

        r = run("check", "--blueprint", str(root / "不存在.json"))
        check("蓝图不存在 → exit 2", r.returncode == 2)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
