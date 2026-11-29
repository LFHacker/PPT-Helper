#!/usr/bin/env python3
"""logicgate —— 逻辑层门禁：全篇主张链 + 每页关系必须由图形承载。

要解决的真问题：AI 会做"一堆卡片"，但整本没有推进，页内也没有逻辑关系。
所以这里把两件事变成可机检：

**全篇（主张链）**
- `promise`（开场承诺）与 `payoff`（结尾回应）必须有，且要能对上；
- 每页一句 POV（≤40 字），内容页必须有 `relation`（关系，不是标题）；
- 需要锚点的关系（证据/递进/因果/对比/转折/举例）必须 `ref` 到**更早的某一页**；
- `conclude` 只能出现在最后 3 页；连续 `parallel` >3 次视为没有推进；
- 关系种类 <3 种 → 全篇其实只有一种句式。

**页内（关系→图形）**
- 每页声明 `structure`（这页要表达什么关系）与 `visual`（用什么图形表达），
  映射表在 logic_rules.json：因果→箭头链/流程，对比→双栏/表格，时间→时间轴…
  **声明的结构与所用图形不匹配 = error**（例如"因果"却用并排卡片）；
- 每个图形/图片元素要写 `expresses`（它表达哪种结构，取值同 structures）。写 `none` 的是装饰，
  每页装饰有上限；声明了"因果"却没有任何元素表达因果 → 提示"这页只是排版"。

用法：
    python logicgate.py init --pages 27 --out 06-逻辑蓝图.json
    python logicgate.py check --blueprint 06-逻辑蓝图.json
    python logicgate.py map                       # 打印关系→图形映射表
    python logicgate.py demo                      # 堆卡片版 vs 有主张链版
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RULES_PATH = ROOT / "logic_rules.json"

RELATION_ORDER = ["open", "evidence", "deepen", "cause", "contrast", "turn",
                  "parallel", "example", "conclude"]


class LogicError(RuntimeError):
    """可预期失败：打印原因并非 0 退出。"""


def load_rules(path: Path | None = None) -> dict:
    file = Path(path) if path else RULES_PATH
    if not file.is_file():
        raise LogicError(f"找不到逻辑规则：{file}")
    rules = json.loads(file.read_text(encoding="utf-8-sig"))
    rules.setdefault("limits", {})
    return rules


@dataclass
class Finding:
    level: str      # error / warn
    slide: str
    code: str
    message: str


def char_len(text: str) -> int:
    return len(re.sub(r"\s+", "", text or ""))


def bigrams(text: str) -> set[str]:
    norm = re.sub(r"[^\u4e00-\u9fffa-z0-9]+", "", (text or "").lower())
    return {norm[i:i + 2] for i in range(len(norm) - 1)} if len(norm) > 1 else ({norm} if norm else set())


def slide_ref(value) -> str:
    return str(value or "").strip()


def check_deck(blueprint: dict, rules: dict) -> list[Finding]:
    out: list[Finding] = []
    limits = rules.get("limits", {})
    relations = rules.get("relations", {})
    structures = rules.get("structures", {})
    anchors = set(rules.get("anchor_relations", []))
    slides = blueprint.get("slides") or []
    if not slides:
        raise LogicError("逻辑蓝图里没有 slides")

    # ---- 全篇：承诺与回应
    promise = str(blueprint.get("promise") or "").strip()
    payoff = str(blueprint.get("payoff") or "").strip()
    if not promise:
        out.append(Finding("error", "全篇", "missing_promise",
                           "没有 write 出全篇承诺（开场要证明的那一句话）：没有它，后面所有页都没有靶子"))
    if not payoff:
        out.append(Finding("error", "全篇", "missing_payoff",
                           "没有结尾回应：讲了 20 页，最后要收回开场那句承诺"))
    if promise and payoff and not (bigrams(promise) & bigrams(payoff)):
        out.append(Finding("warn", "全篇", "payoff_offsync",
                           "结尾与开场的用词几乎没有交集：确认它真的回应了同一个承诺"))

    total = len(slides)
    cap = int(limits.get("conclude_last_pages", 3))
    index_of = {slide_ref(s.get("no")): i for i, s in enumerate(slides)}
    relation_kinds: set[str] = set()
    consecutive_parallel = 0
    list_pages = 0

    for i, slide in enumerate(slides):
        no = slide_ref(slide.get("no")) or f"{i + 1:02d}"
        role = str(slide.get("role") or "content").lower()
        is_edge = role in {"cover", "section", "ending", "closing"}
        pov = str(slide.get("pov") or "").strip()
        relation = str(slide.get("relation") or "").strip().lower()
        structure = str(slide.get("structure") or "").strip().lower()
        visual = str(slide.get("visual") or "").strip().lower()
        ref = slide_ref(slide.get("ref"))

        # ---- POV
        if not pov:
            out.append(Finding("error", no, "missing_pov",
                               "这一页没有一句话主张（POV）：先想清楚『这页要让听众记住什么』"))
        elif char_len(pov) > int(limits.get("pov_chars", 40)):
            out.append(Finding("warn", no, "pov_too_long",
                               f"主张 {char_len(pov)} 字 > {limits.get('pov_chars', 40)}：主张要能一句话说完"))

        # ---- 关系
        if role == "cover":
            if relation and relation not in {"open", "parallel"}:
                out.append(Finding("warn", no, "cover_relation",
                                   f"封面用 {relation} 不合适（封面是 open 或展示主题）"))
        elif role == "section":
            if relation not in {"", "open"}:
                out.append(Finding("warn", no, "section_relation",
                                   "章节页应该是 open（开启一段），不是承接上一页"))
        else:
            if not relation:
                out.append(Finding("error", no, "missing_relation",
                                   "内容页必须声明与上一页的关系（证据/递进/因果/对比/转折/并列/举例/收束）"))
            elif relation not in relations:
                out.append(Finding("error", no, "unknown_relation",
                                   f"未知关系「{relation}」，可用：{', '.join(rel for rel in relations if rel)}"))
            else:
                relation_kinds.add(relation)

            # 锚点：需要指向更早的某一页
            if relation in anchors:
                if not ref:
                    out.append(Finding("error", no, "missing_ref",
                                       f"{relation} 必须 ref 到它支撑的那一页，否则听众不知道在回应什么"))
                elif ref not in index_of:
                    out.append(Finding("error", no, "bad_ref", f"ref 指向不存在的第 {ref} 页"))
                elif index_of[ref] >= i:
                    out.append(Finding("error", no, "ref_not_earlier",
                                       f"ref 指向第 {ref} 页，但它在当前页之后：关系必须指向更早的主张"))

            # conclude 只能收尾
            if relation == "conclude" and i < total - cap:
                out.append(Finding("error", no, "early_conclude",
                                   f"第 {i + 1}/{total} 页就收束了；{relation} 只能出现在最后 {cap} 页"))

            # 连续并列 = 没有推进
            consecutive_parallel = consecutive_parallel + 1 if relation == "parallel" else 0
            if consecutive_parallel > int(limits.get("consecutive_parallel", 3)):
                out.append(Finding("warn", no, "parallel_plateau",
                                   f"连续 {consecutive_parallel} 页都是并列：全篇在平铺，没有推进或转折"))

        # ---- 结构 → 图形（页内逻辑）
        if structure:
            if structure not in structures:
                out.append(Finding("error", no, "unknown_structure",
                                   f"未知结构「{structure}」，可用：{', '.join(structures)}"))
            else:
                allowed = structures[structure]["visuals"]
                if visual and visual not in allowed:
                    out.append(Finding("error", no, "visual_mismatch",
                                       f"要用「{structures[structure]['desc']}」表达，却选了 {visual}；"
                                       f"允许：{', '.join(allowed)}。用错图形 = 没表达逻辑"))
                if structure == "list":
                    list_pages += 1

        # ---- 元素：图形必须在表达关系
        elements = slide.get("elements") or []
        decorations = 0
        expresses_set: set[str] = set()
        for element in elements:
            if not isinstance(element, dict):
                continue
            kind = str(element.get("kind") or "").strip()
            expresses = str(element.get("expresses") or "none").strip().lower()
            if not kind:
                out.append(Finding("warn", no, "element_no_kind", "有个图形元素没写 kind"))
                continue
            if expresses == "none":
                decorations += 1
            elif expresses not in structures:
                out.append(Finding("warn", no, "element_bad_expresses",
                                   f"{kind} 的 expresses={expresses} 不是已知结构"
                                   f"（可用：{', '.join(structures)} 或 none）"))
            else:
                expresses_set.add(expresses)
                if structure in structures and expresses != structure:
                    out.append(Finding("warn", no, "element_structure_mismatch",
                                       f"这页声明是「{structures[structure]['desc']}」，"
                                       f"但 {kind} 在表达「{structures[expresses]['desc']}」"))
        if decorations > int(limits.get("decoration_per_page", 2)):
            out.append(Finding("warn", no, "too_many_decorations",
                               f"{decorations} 个纯装饰 > {limits.get('decoration_per_page', 2)}："
                               f"装饰不表达关系，多了就是 AI 味的来源"))
        if structure in structures and structure != "list" and structure not in expresses_set:
            out.append(Finding("warn", no, "structure_unexpressed",
                               f"这页声明是「{structures[structure]['desc']}」，但没有任何图形元素在表达它"))

    # ---- 全篇统计
    kinds = len(relation_kinds - {"open", "conclude"})
    if kinds < int(limits.get("min_relation_kinds", 3)):
        out.append(Finding("warn", "全篇", "few_relation_kinds",
                           f"只用到了 {kinds} 种关系（<{limits.get('min_relation_kinds', 3)}）："
                           f"全篇句式单一，说服力弱"))
    if total and list_pages / total > float(limits.get("list_ratio_warn", 0.5)):
        out.append(Finding("warn", "全篇", "list_heavy",
                           f"{list_pages}/{total} 页用列表结构：超过一半的页面没有关系，只是在罗列"))
    return out


# ---------------------------------------------------------------- 命令

def cmd_check(args: argparse.Namespace) -> int:
    path = Path(args.blueprint)
    if not path.is_file():
        raise LogicError(f"找不到逻辑蓝图：{path}")
    blueprint = json.loads(path.read_text(encoding="utf-8-sig"))
    rules = load_rules(Path(args.rules) if args.rules else None)
    findings = check_deck(blueprint, rules)
    errors = [f for f in findings if f.level == "error"]
    warns = [f for f in findings if f.level == "warn"]
    for f in warns:
        print(f"  · 提示 [第{f.slide}] {f.code}：{f.message}")
    if errors:
        print("逻辑门禁未通过：")
        for f in errors:
            print(f"  ✗ [第{f.slide}] {f.code}：{f.message}")
    print(f"共 {len(blueprint.get('slides') or [])} 页；error {len(errors)} 项，提示 {len(warns)} 项")
    return 2 if errors else 0


def cmd_init(args: argparse.Namespace) -> int:
    slides = []
    for i in range(1, args.pages + 1):
        slides.append({
            "no": f"{i:02d}",
            "role": "cover" if i == 1 else ("ending" if i == args.pages else "content"),
            "pov": "",
            "relation": "open" if i == 1 else "",
            "ref": "",
            "structure": "",
            "visual": "",
            "evidence": [],
            "elements": [],
        })
    payload = {
        "_note": "每页一句 pov；内容页写 relation 与（需要时）ref；structure/visual 表达关系；"
                 "elements 里每个图形/图片写 expresses，纯装饰写 none。",
        "promise": "",
        "payoff": "",
        "slides": slides,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已写 {out}：{args.pages} 页（封面 + {max(args.pages - 1, 0)} 页 + 结尾）")
    return 0


def cmd_map(args: argparse.Namespace) -> int:
    rules = load_rules(Path(args.rules) if args.rules else None)
    print("关系 → 图形（用错图形等于没表达逻辑）\n")
    print(f"{'结构':<12}{'意思':<10}允许的图形")
    print("-" * 78)
    for key, item in rules["structures"].items():
        print(f"{key:<12}{item['desc']:<10}{', '.join(item['visuals'])}")
    print("\n关系词表：")
    for key in RELATION_ORDER:
        if key in rules["relations"]:
            print(f"  {key:<10}{rules['relations'][key]}")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    rules = load_rules()
    pile = {
        "promise": "",
        "payoff": "",
        "slides": [
            {"no": "01", "role": "cover", "pov": "全面从严治党", "relation": "open",
             "structure": "list", "visual": "cards", "elements": [{"kind": "装饰圆", "expresses": "none"}]},
            {"no": "02", "role": "content", "pov": "五个方面", "relation": "parallel",
             "structure": "list", "visual": "cards", "elements": [{"kind": "卡片堆", "expresses": "none"}]},
            {"no": "03", "role": "content", "pov": "四个维度", "relation": "parallel",
             "structure": "list", "visual": "cards", "elements": [{"kind": "卡片堆", "expresses": "none"}]},
            {"no": "04", "role": "content", "pov": "三点体会", "relation": "parallel",
             "structure": "list", "visual": "cards", "elements": [{"kind": "卡片堆", "expresses": "none"}]},
            {"no": "05", "role": "content", "pov": "总结", "relation": "parallel",
             "structure": "list", "visual": "cards", "elements": []},
        ],
    }
    chain = {
        "promise": "全面从严治党不是一次活动，而是长期自我革命",
        "payoff": "所以落到我们身上，是每年可检验的改进，而非一次集中学习",
        "slides": [
            {"no": "01", "role": "cover", "pov": "管党治党没有完成时",
             "relation": "open", "structure": "evidence", "visual": "quote",
             "elements": [{"kind": "引文块", "expresses": "evidence"}]},
            {"no": "02", "role": "content", "pov": "两个「永远在路上」说明它是长期状态",
             "relation": "evidence", "ref": "01", "structure": "cause", "visual": "arrow-chain",
             "elements": [{"kind": "因果箭头链", "expresses": "cause"}]},
            {"no": "03", "role": "content", "pov": "历史证明：每逢关口都靠自我革命过关",
             "relation": "deepen", "ref": "02", "structure": "time", "visual": "timeline",
             "elements": [{"kind": "时间轴", "expresses": "time"}]},
            {"no": "04", "role": "content", "pov": "新形势下的风险是具体的，不是抽象的",
             "relation": "contrast", "ref": "03", "structure": "compare", "visual": "two-column",
             "elements": [{"kind": "双栏对照", "expresses": "compare"}]},
            {"no": "05", "role": "content", "pov": "所以我们要的是可检验的年度改进",
             "relation": "conclude", "ref": "01", "structure": "progression", "visual": "stair",
             "elements": [{"kind": "阶梯图", "expresses": "progression"}]},
        ],
    }
    for name, deck in (("堆卡片版", pile), ("有主张链版", chain)):
        findings = check_deck(deck, rules)
        errs = [f for f in findings if f.level == "error"]
        warns = [f for f in findings if f.level == "warn"]
        print(f"=== {name}：error {len(errs)}，提示 {len(warns)}")
        for f in errs[:6]:
            print(f"   ✗ [第{f.slide}] {f.code}：{f.message}")
        for f in warns[:6]:
            print(f"   · [第{f.slide}] {f.code}：{f.message}")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="逻辑层门禁：主张链 + 页内关系→图形")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check", help="跑逻辑门禁")
    p.add_argument("--blueprint", required=True)
    p.add_argument("--rules", help="自定义 logic_rules.json")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("init", help="生成空逻辑蓝图")
    p.add_argument("--pages", type=int, required=True)
    p.add_argument("--out", default="06-逻辑蓝图.json")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("map", help="打印关系→图形映射表")
    p.add_argument("--rules")
    p.set_defaults(func=cmd_map)

    p = sub.add_parser("demo", help="堆卡片版 vs 有主张链版")
    p.set_defaults(func=cmd_demo)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except LogicError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
