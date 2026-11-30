#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""规范关（specgate）—— 让"定性那半"变成可核对的事实。

背景（2026-11-30）：
  这个项目的判据一直是"阈值来自标杆实测"，于是只有**能变成数字**的部分被接进了管线
  （留白、字号、页型比例…）。而那些只能定性的部分 —— 类型方法论、看过的示范图、
  "这一页为什么用这个版" —— 没有任何接口，只能寄望于 agent 自觉。
  结果：一本 25 页宣讲稿，全篇没有一处"读过类型文件"的证据，却照样全绿交付。

本门禁不判审美，只核对**三件事有没有留下可验证的事实**：
  1) 类型落档：类型必须在 type_profiles.json 里，且被真正读过 —— 引用要能对回原文行号；
  2) 看过示范：看过哪张总览图、借了它哪一点，写清楚；
  3) 每页有决定：这一页的锚点是什么、为什么用这个版式、什么被舍到口头去了。

  第三条是关键：**"没有声明"正是塞稿子的直接原因**。
  一页若答不出"它承载什么关系"，它就只是个容器；容器页占比过高 = 给模板换字。

用法：
  python specgate.py template <项目>      建 11-规范引用.json / 12-页锚点.json 空模板
  python specgate.py check <项目>         检查（默认；提示不拦）
  python specgate.py check <项目> --strict 提示也拦

退出码（同全项目约定）：
  0 = 通过 / 2 = 不通过 / 3 = 未评估（老工程，没有这两件产物之一都没有 → 不红不绿）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROFILES = HERE / "type_profiles.json"
PKG_ROOT = HERE / "skill-package"
TYPE_PKG = PKG_ROOT / "PPT技能包-带模板"

SPEC_FILE = "11-规范引用.json"
PAGES_FILE = "12-页锚点.json"

MIN_CITATIONS = 3
MIN_SAMPLES = 1
MIN_REASON_LEN = 8
MIN_BORROW_LEN = 6


# ---------------------------------------------------------------- 工具
def norm(s: str) -> str:
    """归一化：去空白、去 markdown 装饰符，用于"这条引用是否真的在那行"。"""
    s = str(s or "")
    for ch in ("`", "*", "_", "|", ">", "#"):
        s = s.replace(ch, "")
    return re.sub(r"\s+", "", s)


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise SystemExit(f"✗ 找不到 {path}")
    except json.JSONDecodeError as exc:
        raise SystemExit(f"✗ {path.name} 不是合法 JSON：{exc}")


def load_profiles() -> dict:
    if not PROFILES.is_file():
        raise SystemExit(f"✗ 缺类型档案：{PROFILES}")
    return load_json(PROFILES)


def resolve_type(profiles: dict, raw: str) -> tuple[str, dict] | tuple[None, None]:
    """把 deck_type 解析成档案键。先精确，再别名。"""
    raw = str(raw or "").strip()
    if not raw:
        return None, None
    types = profiles.get("types", {})
    if raw in types:
        return raw, types[raw]
    for key, prof in types.items():
        for alias in prof.get("aliases", []) or []:
            if alias and alias in raw:
                return key, prof
    return None, None


def find_type_file(rel: str) -> Path | None:
    """引用里的 file 可能是相对 skill-package/、相对类型包目录，或项目内绝对路径。"""
    if not rel:
        return None
    p = Path(rel)
    if p.is_absolute():
        return p if p.is_file() else None
    for base in (TYPE_PKG, PKG_ROOT, HERE):
        cand = base / rel
        if cand.is_file():
            return cand
    return None


# ---------------------------------------------------------------- 检查项
def check_type(spec: dict, profiles: dict) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warns: list[str] = []
    prof: dict = {}
    raw = spec.get("type") or spec.get("deck_type") or ""
    key, prof = resolve_type(profiles, raw)
    if not key:
        known = "、".join(profiles.get("types", {}).keys())
        errors.append(f"类型没落档：「{raw or '空'}」不在类型档案里（可识别：{known}）"
                      f" —— 类型没定，等于判据没定")
        return errors, warns, {}
    warns.append(f"类型：{key}")
    tf = spec.get("type_file")
    if not tf:
        errors.append("没写 type_file：你读的是哪一份类型文件？写清路径")
    elif find_type_file(tf) is None:
        errors.append(f"type_file 找不到：{tf}")
    return errors, warns, prof


def check_citations(spec: dict) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warns: list[str] = []
    cites = spec.get("citations") or []
    if not isinstance(cites, list) or len(cites) < MIN_CITATIONS:
        errors.append(f"引用只有 {len(cites) if isinstance(cites, list) else 0} 条，至少要 {MIN_CITATIONS} 条"
                      f" —— 「已读 N 行」必须能被逐条对回原文，否则就是没读")
        return errors, warns

    ok = 0
    for i, c in enumerate(cites, 1):
        cid = c.get("id") or f"C{i}"
        rel = c.get("file") or spec.get("type_file") or ""
        path = find_type_file(rel)
        if path is None:
            errors.append(f"{cid} 引用指向的文件不存在：{rel or '（空）'}")
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            errors.append(f"{cid} 读不了 {path.name}：{exc}")
            continue
        try:
            lineno = int(c.get("line") or 0)
        except (TypeError, ValueError):
            lineno = 0
        if not (1 <= lineno <= len(lines)):
            errors.append(f"{cid} 行号越界：{path.name} 只有 {len(lines)} 行，你写的是 {lineno}")
            continue
        quote = norm(c.get("quote") or "")
        if len(quote) < 6:
            errors.append(f"{cid} 引用原文太短（{len(quote)} 字）：至少 6 字，否则无法对账")
            continue
        if quote not in norm(lines[lineno - 1]):
            errors.append(f"{cid} 引用对不上：{path.name} 第 {lineno} 行里找不到「{c.get('quote')}」"
                          f" —— 行号或原文必有一个是编的")
            continue
        ok += 1
        if not str(c.get("used_for") or "").strip():
            warns.append(f"{cid} 没写 used_for：这条引用用在哪一页/哪条决定上？")

    if ok and not spec.get("read_lines"):
        warns.append("没写 read_lines：你声称读了多少行？（示例：\"已读 1323 行\" 要能被核）")
    return errors, warns


def check_samples(spec: dict) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warns: list[str] = []
    samples = spec.get("samples") or []
    if not isinstance(samples, list) or not samples:
        errors.append(f"没写 samples：至少看 {MIN_SAMPLES} 张同类总览图，并写下「借它哪一点」"
                      f" —— 没有标杆，就没有'好'的定义")
        return errors, warns
    for i, s in enumerate(samples, 1):
        rel = s.get("overview") or s.get("file") or ""
        if find_type_file(rel) is None:
            errors.append(f"示范图 S{i} 不存在：{rel or '（空）'}")
        borrow = str(s.get("borrow") or "").strip()
        if len(borrow) < MIN_BORROW_LEN:
            errors.append(f"示范图 S{i} 没写借什么（{len(borrow)} 字，至少 {MIN_BORROW_LEN} 字）"
                          f" —— 看了图却说不出借了什么，等于没看")
    return errors, warns


def check_pages(pages_doc: dict, spec_type: str, prof: dict,
                strict: bool) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warns: list[str] = []
    pages = pages_doc.get("pages") or []
    if not isinstance(pages, list) or not pages:
        errors.append(f"{PAGES_FILE} 里没有 pages —— 每页一个决定都没留，等于照稿子填框")
        return errors, warns

    deck_type = pages_doc.get("deck_type") or ""
    if deck_type and spec_type and norm(deck_type) != norm(spec_type):
        errors.append(f"两处类型不一致：{SPEC_FILE} 写「{spec_type}」，"
                      f"{PAGES_FILE} 写「{deck_type}」")

    allow = set(prof.get("anchor_whitelist") or [])
    # structure 是"容器"的合法出口（目录/章节/清单），任何类型都允许；
    # 白名单管的是"内容锚点"能不能用，不该把容器出口一并封死。
    if allow:
        allow.add("structure")
    seen = []
    containers = []
    for i, p in enumerate(pages, 1):
        num = p.get("page")
        if not isinstance(num, int) or num <= 0:
            errors.append(f"第 {i} 条锚点没有合法 page 号")
            continue
        if num in seen:
            errors.append(f"第 {num} 页在 {PAGES_FILE} 里出现了两次")
            continue
        seen.append(num)

        at = str(p.get("anchor_type") or "").strip()
        label = f"[第{num}页]"
        if not at:
            errors.append(f"{label} 没写 anchor_type：这一页要让人看见什么？"
                          f"（{ '/'.join(sorted(allow)) }）")
            continue
        if allow and at not in allow:
            errors.append(f"{label} anchor_type=「{at}」不在本类型白名单内"
                          f"（{'/'.join(sorted(allow))}）")
            continue
        if at != "structure":
            if not str(p.get("anchor") or "").strip():
                errors.append(f"{label} anchor_type={at} 但没写 anchor 内容")
            elif p.get("content_bound") is not True and at in ("number", "quote", "keyword"):
                errors.append(f"{label} 声明了 {at}，却没标 content_bound=true："
                              f"这一页的版式到底服务了什么关系？")

        reason = str(p.get("layout_reason") or "").strip()
        if len(reason) < MIN_REASON_LEN:
            errors.append(f"{label} layout_reason 太短（{len(reason)} 字，至少 {MIN_REASON_LEN}）"
                          f"：为什么用这个版式，一句话说清")

        is_container = at == "structure" or p.get("content_bound") is False
        if is_container:
            containers.append(num)

    # 页码连续性（只提示：允许合并/拆页导致的临时空洞）
    if seen:
        want = list(range(1, max(seen) + 1))
        missing = [n for n in want if n not in seen]
        if missing:
            warns.append(f"锚点缺页：{'、'.join(map(str, missing[:8]))}"
                         f"{' 等' if len(missing) > 8 else ''}（共 {len(missing)} 页没声明）")

    # 容器页占比 —— 换字测试的量化版
    cap = prof.get("container_max")
    if cap is not None and seen:
        ratio = len(containers) / len(seen)
        msg = (f"容器页 {len(containers)}/{len(seen)} = {ratio*100:.0f}%"
               f"（本类型上限 {cap*100:.0f}%，{prof.get('container_max_src','')}）")
        if ratio > cap:
            tail = (f"：{'、'.join(map(str, containers[:10]))}"
                    f"{' 等' if len(containers) > 10 else ''} —— 这些页换掉文字后版式依然成立，"
                    f"说明它们只是容器，没在承载内容关系")
            if strict:
                errors.append(msg + tail)
            else:
                warns.append("提示·" + msg + tail + "（先作提示；--strict 时拦）")
        else:
            warns.append(msg)
    return errors, warns


def check_chars(pages_doc: dict, prof: dict) -> list[str]:
    """字数：有实测区间才判；只有标杆中位数时**只对照不判**。"""
    warns: list[str] = []
    pages = pages_doc.get("pages") or []
    declared = [(p.get("page"), p.get("onscreen_chars")) for p in pages
                if isinstance(p.get("onscreen_chars"), int)]
    if not declared:
        return warns

    band = prof.get("chars_per_page")
    if isinstance(band, (list, tuple)) and len(band) == 2:
        lo, hi = band
        over = [(n, c) for n, c in declared if c > hi]
        under = [(n, c) for n, c in declared if c < lo]
        if over:
            warns.append(f"{len(over)} 页超过本类型字数上限 {hi}："
                         f"{'、'.join(f'第{n}页{c}字' for n, c in over[:6])}")
        if under:
            warns.append(f"{len(under)} 页低于本类型字数下限 {lo}："
                         f"{'、'.join(f'第{n}页{c}字' for n, c in under[:6])}")
    elif prof.get("benchmark_chars_median"):
        med = prof["benchmark_chars_median"]
        vals = [c for _, c in declared]
        avg = sum(vals) / len(vals)
        warns.append(f"字数对照（不判）：本单均值 {avg:.0f} 字/页，"
                     f"标杆中位 {med} 字/页（{prof.get('benchmark_src','')}）")
    else:
        warns.append("字数：本类型**无标杆实测**，不判 —— 别拿别的类型的口径套它")
    return warns


# ---------------------------------------------------------------- 命令
def cmd_check(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    if not project.is_dir():
        print(f"✗ 项目目录不存在：{project}")
        return 1

    spec_path = project / SPEC_FILE
    pages_path = project / PAGES_FILE
    if not spec_path.is_file() and not pages_path.is_file():
        print(f"未评估：本项目没有 {SPEC_FILE} / {PAGES_FILE}")
        print("  （老工程不拦。新工程请先跑：python specgate.py template <项目>）")
        return 3

    profiles = load_profiles()
    errors: list[str] = []
    warns: list[str] = []

    if not spec_path.is_file():
        errors.append(f"缺 {SPEC_FILE}：类型没落档、引用没留证")
        spec = {}
        prof = {}
        spec_type = ""
    else:
        spec = load_json(spec_path)
        e, w, prof = check_type(spec, profiles)
        errors += e
        warns += w
        spec_type = spec.get("type") or spec.get("deck_type") or ""
        if prof:
            errors += check_citations(spec)[0]
            warns += check_citations(spec)[1]
            errors += check_samples(spec)[0]
            warns += check_samples(spec)[1]

    if not pages_path.is_file():
        errors.append(f"缺 {PAGES_FILE}：每页的锚点与版式理由没有任何声明")
    else:
        pages_doc = load_json(pages_path)
        if prof:
            e2, w2 = check_pages(pages_doc, spec_type, prof, args.strict)
            errors += e2
            warns += w2
            warns += check_chars(pages_doc, prof)

    for w in warns:
        print(f"  · {w}")
    if errors:
        print(f"规范关未通过（{len(errors)} 项）：")
        for e in errors:
            print(f"  ✗ {e}")
        return 2
    print("规范关通过")
    return 0


TEMPLATE_SPEC = {
    "type": "宣讲型",
    "type_file": "通用（未指定类型）/PPT技能包-通用（未指定类型）.md",
    "read_lines": 0,
    "citations": [
        {"id": "C1", "file": "<同上>", "line": 1, "quote": "<把该行原文一字不改抄进来>",
         "used_for": "<这条用在哪一页/哪个决定>"}
    ],
    "samples": [
        {"overview": "<类型包里的 模板/*总览.jpg 相对路径>", "borrow": "<借它哪一点，至少6字>"}
    ],
}

TEMPLATE_PAGES = {
    "deck_type": "宣讲型",
    "pages": [
        {"page": 1, "role": "cover", "anchor_type": "keyword", "anchor": "<一句话/一个词>",
         "content_bound": True, "layout_reason": "<为什么用这个版式，至少8字>",
         "to_oral": ["<哪些内容留给口头>"]},
        {"page": 2, "role": "section", "anchor_type": "structure", "anchor": "第壹章",
         "content_bound": False, "layout_reason": "章节页只负责分隔与换气",
         "to_oral": []},
    ],
}


def cmd_template(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    project.mkdir(parents=True, exist_ok=True)
    made = []
    for name, data in ((SPEC_FILE, TEMPLATE_SPEC), (PAGES_FILE, TEMPLATE_PAGES)):
        path = project / name
        if path.is_file() and not args.force:
            print(f"  跳过（已存在）：{name}")
            continue
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        made.append(name)
    print(f"已建：{'、'.join(made) or '（无变化）'}")
    print("下一步：把 citations 里的 line/quote 换成你**真的读过**的那几行；"
          "pages 按实际页数一页一条。")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="规范关：类型落档 / 引用真实 / 每页有决定")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pc = sub.add_parser("check", help="检查项目")
    pc.add_argument("project")
    pc.add_argument("--strict", action="store_true", help="把提示（容器页超限）升为不通过")
    pc.set_defaults(func=cmd_check)

    pt = sub.add_parser("template", help="建两件产物的空模板")
    pt.add_argument("project")
    pt.add_argument("--force", action="store_true")
    pt.set_defaults(func=cmd_template)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())