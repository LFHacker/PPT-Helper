#!/usr/bin/env python3
"""contentgate —— 内容密度与"照搬"门禁。

要解决的真问题：**AI 把材料原文整段搬上屏**。
PPT 只是"关键且概括"的展示工具：材料是全文、口播稿是展开、上屏是概括。

三道判据（都可复算，全部写进 budget.json，不散落在文字里）：
1. **上屏字数区间**：太少会空（本项目实测过"只有上限→漂向近乎全白"），太多就是搬运；
2. **条目与长度**：每页 bullet 条数、单条字数、标题字数；
3. **照搬率**：把上屏文字切成 12 字滑窗，看有多少滑窗能在材料原文里找到——
   真概括的等于 0.1~0.3，整段复制接近 1.0。

用法：
    python contentgate.py init --out 05-内容蓝图.json --pages 27
    python contentgate.py check --blueprint 05-内容蓝图.json --source materials/
    python contentgate.py demo                    # 跑一组对照样本，看判据是否分得开
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BUDGET = {
    "slide_text_chars": {"min": 40, "ideal_min": 60, "ideal_max": 140, "max": 180,
                         "note": "上屏总字数（不含标题/页脚）；<min 太空，>max 是搬运"},
    "title_chars": {"max": 20},
    "bullets_per_slide": {"min": 2, "max": 5, "hard_max": 7},
    "bullet_chars": {"ideal_max": 24, "hard_max": 32},
    "notes_ratio": {"min": 1.5, "note": "口播稿字数应 ≥ 上屏字数 × 该系数（上屏概括、口播展开）"},
    "copy_paste": {"shingle": 12, "warn": 0.45, "error": 0.70, "min_block_chars": 40,
                   "note": "上屏文字的 shingle 在原文里的命中率；高=整段搬运"},
}

SHINGLE_DEFAULT = 12


class GateError(RuntimeError):
    """可预期失败：打印原因并非 0 退出。"""


# ---------------------------------------------------------------- 工具

def load_budget(path: Path | None) -> dict:
    if path and path.is_file():
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        merged = json.loads(json.dumps(DEFAULT_BUDGET))
        for key, value in data.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key].update(value)
            else:
                merged[key] = value
        return merged
    return json.loads(json.dumps(DEFAULT_BUDGET))


def read_source_text(paths: list[Path]) -> tuple[str, list[str]]:
    """把材料目录/文件读成一段原文，用于照搬率比对。

    返回 `(原文, 问题列表)`。**读不出来的文件必须报出来，不许静默跳过**
    （2026-11-29 实测：只装了 pptx/PIL/yaml 的新机读 .docx 时抛 ImportError，
    旧代码 `except: continue` 把它吞掉 → 材料变空 → 照搬率不计算 → 门禁照样 exit 0，
    等于检查白跑。用户的材料恰恰最常是 .docx）。
    """
    chunks: list[str] = []
    problems: list[str] = []
    for path in paths:
        files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        for file in files:
            suffix = file.suffix.lower()
            if suffix not in {".md", ".txt", ".csv", ".json", ".docx", ".pptx"}:
                continue                      # 不认识的扩展名不算问题
            try:
                if suffix in {".md", ".txt", ".csv", ".json"}:
                    chunks.append(file.read_text(encoding="utf-8", errors="ignore"))
                elif suffix == ".docx":
                    from docx import Document  # noqa: PLC0415 - 需要 python-docx

                    doc = Document(str(file))
                    chunks.append("\n".join(p.text for p in doc.paragraphs))
                elif suffix == ".pptx":
                    from pptx import Presentation  # noqa: PLC0415

                    prs = Presentation(str(file))
                    for slide in prs.slides:
                        for shape in slide.shapes:
                            if shape.has_text_frame:
                                chunks.append(shape.text_frame.text)
            except ImportError as exc:
                pkg = {"docx": "python-docx", "pptx": "python-pptx"}.get(
                    (exc.name or "").split(".")[0], exc.name or "?")
                problems.append(f"{file.name}：缺 Python 包 {pkg}"
                                f"（python -m pip install {pkg}）")
            except Exception as exc:  # noqa: BLE001 - 文件坏了要说，不要吞
                problems.append(f"{file.name}：读不了（{type(exc).__name__}: {exc}）")
    return "\n".join(chunks), problems


def normalize(text: str) -> str:
    return re.sub(r"[^\u4e00-\u9fffa-z0-9]+", "", (text or "").lower())


def char_len(text: str) -> int:
    """按"上屏字数"计：去掉空白与纯标点，中文按字、英文按词粗算。"""
    cleaned = re.sub(r"\s+", "", text or "")
    return len(re.sub(r"[，。、；：！？（）【】《》\"'…—\-,.;:!?()\[\]<>]", "", cleaned))


def shingles(text: str, size: int) -> set[str]:
    norm = normalize(text)
    if len(norm) < size:
        return {norm} if norm else set()
    return {norm[i:i + size] for i in range(len(norm) - size + 1)}


def copy_ratio(block: str, source_shingles: set[str], size: int) -> float:
    """块内 shingle 有多少能在原文找到。1.0 = 整段照抄。"""
    if not source_shingles:
        return 0.0
    own = shingles(block, size)
    if not own:
        return 0.0
    hit = sum(1 for s in own if s in source_shingles)
    return round(hit / len(own), 3)


# ---------------------------------------------------------------- 门禁

@dataclass
class Finding:
    level: str      # error / warn
    slide: str
    code: str
    message: str


def check_slide(slide: dict, source_shingles: set[str], budget: dict) -> list[Finding]:
    out: list[Finding] = []
    no = str(slide.get("no") or slide.get("slide") or "?")
    role = str(slide.get("role") or "content").lower()
    # 封面/章节页/致谢页本来就是大字少字，密度下限与讲稿要求对它豁免；上限与照搬仍照查
    sparse_ok = role in {"cover", "section", "ending", "closing"}
    title = slide.get("title") or ""
    bullets = [str(b) for b in (slide.get("bullets") or []) if str(b).strip()]
    body = "\n".join(bullets) or str(slide.get("body") or "")
    notes = str(slide.get("notes") or "")

    # 1) 标题
    if char_len(title) > budget["title_chars"]["max"]:
        out.append(Finding("error", no, "title_too_long",
                           f"标题 {char_len(title)} 字 > {budget['title_chars']['max']}（标题要短到能一眼看完）"))

    # 2) 条目数与单条长度
    b_cfg = budget["bullets_per_slide"]
    if len(bullets) > b_cfg["hard_max"]:
        out.append(Finding("error", no, "too_many_bullets",
                           f"{len(bullets)} 条 > 硬上限 {b_cfg['hard_max']}（拆页或合并）"))
    elif len(bullets) > b_cfg["max"]:
        out.append(Finding("warn", no, "many_bullets",
                           f"{len(bullets)} 条 > 建议 {b_cfg['max']}"))
    if bullets and len(bullets) < b_cfg["min"] and not sparse_ok:
        out.append(Finding("warn", no, "few_bullets",
                           f"只有 {len(bullets)} 条：确认不是漏内容（下限也是规则）"))
    for b in bullets:
        n = char_len(b)
        if n > budget["bullet_chars"]["hard_max"]:
            out.append(Finding("error", no, "bullet_too_long",
                               f"一条 {n} 字 > {budget['bullet_chars']['hard_max']}：「{b[:18]}…」"))
        elif n > budget["bullet_chars"]["ideal_max"]:
            out.append(Finding("warn", no, "bullet_long",
                               f"一条 {n} 字 > 建议 {budget['bullet_chars']['ideal_max']}：「{b[:18]}…」"))

    # 3) 上屏字数区间（两头都是错）
    s_cfg = budget["slide_text_chars"]
    total = char_len(body)
    if total > s_cfg["max"]:
        out.append(Finding("error", no, "slide_too_dense",
                           f"上屏 {total} 字 > 上限 {s_cfg['max']}（这是把材料搬上屏了）"))
    elif total > s_cfg["ideal_max"]:
        out.append(Finding("warn", no, "slide_dense",
                           f"上屏 {total} 字 > 建议 {s_cfg['ideal_max']}"))
    elif total and total < s_cfg["min"] and not sparse_ok:
        out.append(Finding("warn", no, "slide_too_sparse",
                           f"上屏只有 {total} 字 < 下限 {s_cfg['min']}：容易变成「空的漂亮页」"))

    # 4) 照搬率（核心判据）
    cp = budget["copy_paste"]
    if char_len(body) >= cp["min_block_chars"] and source_shingles:
        ratio = copy_ratio(body, source_shingles, cp["shingle"])
        if ratio >= cp["error"]:
            out.append(Finding("error", no, "verbatim_copy",
                               f"照搬率 {ratio:.2f} ≥ {cp['error']}：这段几乎原样来自材料，"
                               f"必须改成关键词/短句（口播内容放 notes）"))
        elif ratio >= cp["warn"]:
            out.append(Finding("warn", no, "high_overlap",
                               f"照搬率 {ratio:.2f} ≥ {cp['warn']}：改写空间还很大"))

    # 5) 口播稿
    if not notes.strip() and not sparse_ok:
        out.append(Finding("warn", no, "missing_notes",
                           "没有口播稿：上屏是概括，展开内容要有地方放（notes）"))
    elif total:
        ratio = char_len(notes) / max(total, 1)
        if ratio < budget["notes_ratio"]["min"]:
            out.append(Finding("warn", no, "notes_thin",
                               f"口播稿只有上屏的 {ratio:.2f} 倍 < {budget['notes_ratio']['min']}："
                               f"说明该展开的没展开，或上屏写了本该口播的话"))
    return out


def run_check(blueprint: dict, source_text: str, budget: dict) -> list[Finding]:
    size = budget["copy_paste"]["shingle"]
    source_shingles = shingles(source_text, size)
    findings: list[Finding] = []
    slides = blueprint.get("slides") or []
    if not slides:
        raise GateError("内容蓝图里没有 slides")
    seen: dict[str, str] = {}
    for slide in slides:
        findings.extend(check_slide(slide, source_shingles, budget))
        for b in slide.get("bullets") or []:
            key = normalize(str(b))
            if len(key) >= 6:
                if key in seen:
                    findings.append(Finding("warn", str(slide.get("no")), "duplicate_bullet",
                                            f"与第 {seen[key]} 页重复：「{str(b)[:16]}…」"))
                else:
                    seen[key] = str(slide.get("no"))
    return findings


# ---------------------------------------------------------------- 命令

def cmd_init(args: argparse.Namespace) -> int:
    slides = [{"no": f"{i:02d}", "title": "", "bullets": [], "notes": "", "role": ""}
              for i in range(1, args.pages + 1)]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "note": "上屏只写关键与概括；展开内容写到 notes。每条 bullet 一句话，别写段落。",
        "slides": slides,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已写 {out}：{args.pages} 页空蓝图（填 title/bullets/notes 后跑 check）")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    blueprint_path = Path(args.blueprint)
    if not blueprint_path.is_file():
        raise GateError(f"找不到内容蓝图：{blueprint_path}")
    blueprint = json.loads(blueprint_path.read_text(encoding="utf-8-sig"))
    budget = load_budget(Path(args.budget) if args.budget else None)

    sources = [Path(s) for s in args.source] if args.source else []
    source_text, problems = read_source_text(sources) if sources else ("", [])
    # 材料读不全 = 照搬率失效 = 这道门禁白跑。必须判失败，不能只打一行提示。
    if problems:
        print("材料读取失败（照搬率无法计算，内容门禁不予通过）：")
        for p in problems:
            print(f"  ✗ {p}")
        print("  → 装齐依赖后重跑：python -m pip install -r assets/requirements.txt")
        return 2
    if not source_text:
        print("  · 提示：没有提供材料原文，照搬率无法计算（其余判据照常）")

    findings = run_check(blueprint, source_text, budget)
    errors = [f for f in findings if f.level == "error"]
    warns = [f for f in findings if f.level == "warn"]
    for f in warns:
        print(f"  · 提示 [第{f.slide}页] {f.code}：{f.message}")
    if errors:
        print("内容门禁未通过：")
        for f in errors:
            print(f"  ✗ [第{f.slide}页] {f.code}：{f.message}")
    total_chars = sum(char_len("\n".join(s.get("bullets") or []) or s.get("body") or "")
                      for s in blueprint.get("slides") or [])
    print(f"共 {len(blueprint.get('slides') or [])} 页，上屏合计 {total_chars} 字，"
          f"error {len(errors)} 项，提示 {len(warns)} 项")
    return 2 if errors else 0


def cmd_demo(args: argparse.Namespace) -> int:
    """一组对照样本：同样的材料，搬运版 vs 概括版，看判据能不能分开。"""
    source = (
        "党的二十大报告指出，全面从严治党永远在路上，党的自我革命永远在路上。"
        "必须持之以恒推进全面从严治党，深入推进新时代党的建设新的伟大工程，"
        "以党的自我革命引领社会革命。我们要落实新时代党的建设总要求，"
        "健全全面从严治党体系，全面推进党的自我净化、自我完善、自我革新、自我提高，"
        "使我们党坚守初心使命，始终成为中国特色社会主义事业的坚强领导核心。"
    )
    budget = load_budget(None)
    source_sh = shingles(source, budget["copy_paste"]["shingle"])
    copied = {"no": "01", "title": "全面从严治党永远在路上",
              "bullets": [source[:120]],
              "notes": "这段是原文，直接念。"}
    summarized = {"no": "02", "title": "两个「永远在路上」",
                  "bullets": ["全面从严治党：永远在路上", "自我革命：永远在路上",
                              "落脚点：以自我革命引领社会革命", "检验标准：人民满意、长期有效"],
                  "notes": "习近平总书记用两个「永远在路上」点明长期性：管党治党没有完成时，"
                           "自我革命也没有完成时。所以它不是一次活动，而是持续状态。"}
    for slide in (copied, summarized):
        findings = check_slide(slide, source_sh, budget)
        errs = [f for f in findings if f.level == "error"]
        ratio = copy_ratio("\n".join(slide["bullets"]), source_sh, budget["copy_paste"]["shingle"])
        print(f"第 {slide['no']} 页：上屏 {char_len(chr(10).join(slide['bullets']))} 字，"
              f"照搬率 {ratio:.2f}，error {len(errs)}")
        for f in findings:
            print(f"   [{f.level}] {f.code}：{f.message}")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="内容密度与照搬门禁")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="生成空内容蓝图")
    p.add_argument("--pages", type=int, required=True)
    p.add_argument("--out", default="05-内容蓝图.json")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("check", help="跑内容门禁")
    p.add_argument("--blueprint", required=True)
    p.add_argument("--source", nargs="*", help="材料原文（文件或目录），用于算照搬率")
    p.add_argument("--budget", help="自定义 budget.json")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("demo", help="搬运版 vs 概括版对照")
    p.set_defaults(func=cmd_demo)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except GateError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
