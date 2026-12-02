#!/usr/bin/env python3
"""score —— 美学评判器（标杆吻合度）：把"好不好看"折成可复算、可解释的分数。

⚠️ 这个数字的含义是**"离标杆多远"，不是绝对美学分**：
    100 = 与标杆（B，22 页）各项指标完全吻合；越低 = 偏离越多。
标杆自己恒为 100——所以出现"我们的稿子 > 标杆"时，一定是判据错了（第一版就犯过：
v3 得 97.6 高过标杆 92.2，说明当时用的是"宽区间"而不是"相对距离"，已废弃）。

**为什么先做分数、不先训模型**
现在只有 5 本稿（1 标杆 + 4 普通）。用这点数据训练只会把 5 本的特征固化成"审美"。
所以先做可复算评分 + 标注管道（`labels.jsonl`），等攒够 100~200 本带人工标注的稿子再训。

**8 个维度**（每维 0~1，按偏离标杆的比例扣分）：
    版式   形状/页 与 页间骨架差异度
    字号   字号级数、相邻级差、正文最小字号
    色彩   留白/彩色/强彩/饱和度/色相一致度（需渲染图）
    装饰   每页装饰件数
    图片   满版图占比
    设计   设计检查（DC-01~04）的 error/提示
    逻辑   逻辑门禁（在 rework 里跑）——此处保守计
    去AI味 清单命中数

**硬性封顶**：正文 <14pt → ≤60；零装饰 → ≤80；设计检查 ≥4 error → ≤70。

用法：
    python score.py rate <deck.pptx> [--renders <dir>] [--pattern "page_*.png"] [--threshold 85] [--save]
    python score.py rubric
"""

from __future__ import annotations

import argparse
import importlib.util
import math
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE_DIRS = {
    "ai_smell": HERE.parent / "aismell",
    "designcheck": HERE.parent / "designcheck",
}

# 标杆实测（B，22 页）
BENCH = {
    "shapes_per_slide": 12.0,
    "skeleton_jaccard": 0.158,
    "font_levels": 4.0,
    "font_gap_median": 1.12,
    "min_body_px": 14,
    "decor_median": 2.0,
    "full_bleed_ratio": 0.23,
    "blank_pct": 54.6,
    "color_pct": 27.2,
    "strong_pct": 20.1,
    "sat_median": 62.0,
    "hue_consistency": 95.0,
}

# 每个指标的容差（相对值）：偏离超过它的 2 倍就是 0 分
TOL = {
    "shapes_per_slide": 0.30,
    "font_levels": 0.40,
    "font_gap_median": 0.30,
    "decor_median": 1.00,
    "full_bleed_ratio": 0.45,
    "blank_pct": 0.25,
    "color_pct": 0.30,
    "strong_pct": 0.35,
    "sat_median": 0.25,
    "hue_consistency": 0.08,
}

WEIGHTS = {
    "layout": 0.18, "typography": 0.16, "color": 0.14, "ornament": 0.10,
    "imagery": 0.10, "design": 0.12, "logic": 0.08, "smell": 0.12,
}

import os
LABELS = Path(os.environ.get("DSH_AESTHETIC_LABELS", str(HERE / "labels.jsonl")))
BENCH_DECK = HERE.parent.parent / "new" / "inputs" / "B-朋友做的-价值判断和价值选择.pptx"
BENCH_RAW_CACHE = HERE / "bench_raw.json"


def _load(folder: Path, name: str):
    """开发期在兄弟目录，安装后在同一 assets 目录——两处都要找。"""
    for path in (folder / f"{name}.py", HERE / f"{name}.py"):
        if path.is_file():
            break
    else:
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def closeness(value: float, target: float, tol: float) -> float:
    """双向吻合：偏离 target 超过 tol 开始扣，偏离 2×tol 得 0。"""
    if target == 0:
        return 1.0 if abs(value) < 0.01 else 0.0
    rel = abs(value - target) / target
    if rel <= tol:
        return 1.0
    return max(0.0, 1.0 - (rel - tol) / tol)


def at_least(value: float, target: float, tol: float) -> float:
    """单向（越高越好）：低于 target 开始扣。"""
    if value >= target:
        return 1.0
    return max(0.0, 1.0 - (target - value) / (target * tol))


def raw_weighted(structure, dims) -> float:
    return sum(dims[k]["score"] * WEIGHTS[k] for k in WEIGHTS)


def bench_raw() -> float | None:
    """标杆的原始加权（缓存），用于把分数归一成"标杆 = 100"。

    ⚠ 缓存优先：安装到别的机器时原标杆稿不在，归一化必须只依赖 bench_raw.json。
    """
    if BENCH_RAW_CACHE.is_file():
        try:
            return float(json.loads(BENCH_RAW_CACHE.read_text(encoding="utf-8"))["raw"])
        except Exception:  # noqa: BLE001
            pass
    if not BENCH_DECK.is_file():
        return None
    return None


def load_exemption(deck: Path) -> dict:
    """项目级豁免：只允许"该维度对本体裁不适用"，必须写理由，并进报告。"""
    for folder in (deck.parent, deck.parent.parent):
        path = folder / "score_exempt.json"
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                return {}
    return {}


def rate(deck: Path, renders: Path | None, pattern: str = "*.png") -> dict:
    ai_smell = _load(GATE_DIRS["ai_smell"], "ai_smell")
    designcheck = _load(GATE_DIRS["designcheck"], "designcheck")
    if ai_smell is None or designcheck is None:
        raise SystemExit("✗ 找不到 ai_smell / designcheck（需与本工具同仓）")

    structure = ai_smell.analyze(deck)
    design = designcheck.scan(deck)
    findings = designcheck.check(deck, designcheck.load_params())
    pages = design["pages"]

    decor_median = sorted(p["decor"] for p in pages)[len(pages) // 2] if pages else 0
    full_bleed = sum(1 for p in pages if p["image_ratio"] >= 0.8) / max(len(pages), 1)
    levels = [len(p["sizes"]) for p in pages]
    font_levels = sorted(levels)[len(levels) // 2] if levels else 0
    min_body = min((min(p["sizes"]) for p in pages if p["sizes"]), default=99)
    gaps = sorted(a / b for page in pages for a, b in zip(page["sizes"], page["sizes"][1:]) if b)
    gap_median = gaps[len(gaps) // 2] if gaps else 0

    dims: dict[str, dict] = {}

    layout_score = (closeness(structure.shapes_per_slide, BENCH["shapes_per_slide"], TOL["shapes_per_slide"]) * 0.55
                    + closeness(structure.skeleton_jaccard, BENCH["skeleton_jaccard"], 0.9) * 0.45)
    dims["layout"] = {"score": round(layout_score, 3),
                      "basis": f"形状/页 {structure.shapes_per_slide}（标杆 {BENCH['shapes_per_slide']}）、"
                               f"骨架 {structure.skeleton_jaccard}（标杆 {BENCH['skeleton_jaccard']}）"}

    typo = (closeness(font_levels, BENCH["font_levels"], TOL["font_levels"]) * 0.35
            + closeness(gap_median, BENCH["font_gap_median"], TOL["font_gap_median"]) * 0.35
            + at_least(min_body, BENCH["min_body_px"], 0.15) * 0.30)
    dims["typography"] = {"score": round(typo, 3),
                          "basis": f"{font_levels} 级字号、级差 {gap_median:.2f}×（标杆 1.12×）、最小 {min_body}pt"}

    if renders and renders.is_dir() and any(renders.glob(pattern)):
        pix, _ = ai_smell.analyze_pixels(renders, pattern)
        color = (closeness(pix["blank_pct"], BENCH["blank_pct"], TOL["blank_pct"]) * 0.25
                 + closeness(pix["color_pct"], BENCH["color_pct"], TOL["color_pct"]) * 0.20
                 + closeness(pix["strong_pct"], BENCH["strong_pct"], TOL["strong_pct"]) * 0.20
                 + closeness(pix["sat_median"], BENCH["sat_median"], TOL["sat_median"]) * 0.20
                 + at_least(pix["consistency"], 88, TOL["hue_consistency"]) * 0.15)
        dims["color"] = {"score": round(color, 3),
                         "basis": f"留白 {pix['blank_pct']}／彩色 {pix['color_pct']}／强彩 {pix['strong_pct']}／"
                                  f"饱和 {pix['sat_median']}／一致度 {pix['consistency']}"}
        dims["color"]["pixels"] = pix
    else:
        dims["color"] = {"score": 0.6, "basis": "无渲染图，色彩按中性 0.6（传 --renders 可测真值）"}

    dims["ornament"] = {"score": round(closeness(decor_median, BENCH["decor_median"], TOL["decor_median"]), 3),
                        "basis": f"装饰件中位 {decor_median}（标杆 {BENCH['decor_median']}）"}
    dims["imagery"] = {"score": round(closeness(full_bleed, BENCH["full_bleed_ratio"], TOL["full_bleed_ratio"]), 3),
                       "basis": f"满版图 {full_bleed:.0%}（标杆 {BENCH['full_bleed_ratio']:.0%}）"}

    errors = sum(1 for f in findings if f["level"] == "error")
    warns = sum(1 for f in findings if f["level"] == "warn")
    dims["design"] = {"score": round(max(0.0, 1 - errors * 0.22 - warns * 0.04), 3),
                      "basis": f"设计检查 error {errors} / 提示 {warns}"}
    dims["logic"] = {"score": 0.8, "basis": "逻辑门禁在 rework 里跑；此处保守 0.8"}
    dims["smell"] = {"score": round(max(0.0, 1 - len(structure.hits) * 0.15), 3),
                     "basis": f"去 AI 味命中 {len(structure.hits)} 条"
                              + (f"：{'、'.join(sorted(structure.hits)[:4])}" if structure.hits else "")}

    exempt = load_exemption(deck)
    exempt_dims = set(exempt.get("dims") or [])
    for key in exempt_dims:
        if key in dims:
            dims[key]["exempt"] = True
            dims[key]["basis"] += f"（已豁免：{exempt.get('reason', '')}）"
    active = [k for k in WEIGHTS if k not in exempt_dims]
    total_weight = sum(WEIGHTS[k] for k in active) or 1.0
    weighted = sum(dims[k]["score"] * WEIGHTS[k] for k in active) / total_weight
    ref = bench_raw()
    # 归一口径：标杆自身 = 100；这样"我们 > 标杆"不会出现（除非真比标杆还像标杆）
    total = round(min(100.0, weighted / ref * 100), 1) if ref else round(weighted * 100, 1)
    saturated = total >= 95.0

    caps: list[str] = []
    if min_body < BENCH["min_body_px"]:
        total = min(total, 60.0)
        caps.append(f"正文 {min_body}pt < {BENCH['min_body_px']}pt → 封顶 60")
    if decor_median < 1:
        total = min(total, 80.0)
        caps.append("全篇零装饰 → 封顶 80")
    if errors >= 4:
        total = min(total, 70.0)
        caps.append(f"设计检查 {errors} 个 error → 封顶 70")

    worst = sorted(((k, dims[k]) for k in WEIGHTS), key=lambda kv: kv[1]["score"])[:3]
    return {
        "deck": str(deck),
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "scale": "标杆吻合度（标杆 = 100；衡量统计特征吻合，不衡量执行质感）",
        "saturated": saturated,
        "needs_human_review": saturated,
        "score": total,
        "dims": {k: {"score": v["score"], "basis": v["basis"]} for k, v in dims.items()},
        "caps": caps,
        "exempt": {"dims": sorted(exempt_dims), "reason": exempt.get("reason", "")},
        "top_issues": [{"dim": k, "score": v["score"], "basis": v["basis"]} for k, v in worst],
        "features": {
            "shapes_per_slide": structure.shapes_per_slide,
            "skeleton_jaccard": structure.skeleton_jaccard,
            "font_levels": font_levels,
            "font_gap_median": round(gap_median, 2),
            "min_body_px": min_body,
            "decor_median": decor_median,
            "full_bleed_ratio": round(full_bleed, 3),
            "blank_pct": dims["color"].get("pixels", {}).get("blank_pct"),
            "hue_consistency": dims["color"].get("pixels", {}).get("consistency"),
            "smell_hits": sorted(structure.hits),
            "design_errors": errors,
        },
    }


def model_score(features: dict, model: dict) -> tuple[float | None, list[str]]:
    """用主动学习拟合出的权重算"对标杆的胜率 ×100"。

    与规则分的区别：规则分是"各项是否落在标杆区间"，模型分是"综合起来比标杆好的概率"。
    两者都只衡量统计特征；执行质感仍要靠 rubric。
    """
    import numpy as np

    keys = model.get("features") or []
    medians = model.get("medians") or {}
    scale = model.get("scale") or []
    bench = model.get("bench_strength")
    missing = [k for k in keys if features.get(k) is None]
    if not keys or not medians or not scale or bench is None:
        return None, missing
    f = np.array([float(features.get(k) if features.get(k) is not None else medians[k]) for k in keys])
    m = np.array([float(medians[k]) for k in keys])
    s = np.where(np.array(scale) == 0, 1.0, np.array(scale))
    strength = float(((f - m) / s) @ np.array(model["weights"]))
    return round(100.0 * float(sigmoid(strength - bench)), 1), missing


def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


def cmd_rate(args: argparse.Namespace) -> int:
    deck = Path(args.deck)
    if not deck.is_file():
        print(f"✗ 找不到文件：{deck}", file=sys.stderr)
        return 2
    result = rate(deck, Path(args.renders) if args.renders else None, args.pattern)
    model_result = None
    if args.model:
        model = json.loads(Path(args.model).read_text(encoding="utf-8"))
        value, missing = model_score(result["features"], model)
        if missing:
            print(f"  ⚠ 以下特征缺失，已用训练池中位数填充：{', '.join(missing)}"
                  f"（传 --renders 可测真值；填充会让模型分不可比）", file=sys.stderr)
        if value is None:
            print("  · 模型文件里缺少 medians/scale/bench_strength，退回规则分", file=sys.stderr)
        else:
            model_result = value
            print(f"模型分（对标杆胜率）：{value} / 100　（规则分 {result['score']}）")
            result["model_score"] = value
    print("=" * 74)
    print(f"{deck.name}　标杆吻合度 {result['score']} / 100")
    print("=" * 74)
    for key, item in result["dims"].items():
        bar = "█" * int(item["score"] * 20)
        print(f"  {key:<10}{item['score']:>5.2f}  {bar:<20} {item['basis']}")
    if result["caps"]:
        print("\n  硬性封顶：")
        for cap in result["caps"]:
            print(f"    ⚠ {cap}")
    print("\n  最弱三项：")
    for item in result["top_issues"]:
        print(f"    · {item['dim']}（{item['score']:.2f}）：{item['basis']}")
    verdict = ("可交付" if result["score"] >= args.threshold
               else ("需要修" if result["score"] >= args.threshold - 15 else "打回重做"))
    print(f"\n  结论：{result['score']} → {verdict}（阈值 {args.threshold}）")
    if result.get("saturated"):
        print("  ⚠ 分数已达饱和区（≥95）：规则只能证明\"结构像标杆\"，"
              "\n     \"执行质感\"必须再过人工/VLM 评审（score.py rubric），否则会高估。")

    if args.save:
        LABELS.parent.mkdir(parents=True, exist_ok=True)
        with LABELS.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(result, ensure_ascii=False) + "\n")
        print(f"  已追加到 {LABELS}")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["score"] >= args.threshold else 2


def cmd_label(args: argparse.Namespace) -> int:
    """记录人工 / VLM 的逐页评审结果（训练集的标签来源）。

    规则分（rate）与人工分（label）写在同一行，形成 (特征 → 规则分 → 人工分) 三元组，
    这就是以后训练"美学评判器"的样本：当规则分高、人工分低时，正是模型要学的那部分。
    """
    deck = Path(args.deck)
    scores = [int(x) for x in args.scores.split(",") if x.strip()]
    if len(scores) != 5:
        print("✗ 需要 5 个分数（对应 rubric 的 5 个问题），例如 --scores 4,3,4,2,5", file=sys.stderr)
        return 2
    if any(s < 1 or s > 5 for s in scores):
        print("✗ 分数范围 1~5", file=sys.stderr)
        return 2
    result = rate(deck, Path(args.renders) if args.renders else None, args.pattern)
    result["human"] = {
        "visual_lead": scores[0],
        "hierarchy": scores[1],
        "alignment": scores[2],
        "restraint": scores[3],
        "completeness": scores[4],
        "mean": round(sum(scores) / 5, 1),
        "verdict": args.verdict,
        "notes": args.notes,
    }
    LABELS.parent.mkdir(parents=True, exist_ok=True)
    with LABELS.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(result, ensure_ascii=False) + "\n")
    print(f"✓ 已记录：规则分 {result['score']}，人工均分 {result['human']['mean']}（{args.verdict}）")
    if result["score"] >= 95 and (sum(scores) / 5) <= 3:
        print("  ⚠ 规则分高、人工分低：这条样本正是训练集里最值钱的——说明规则缺判据，"
              "\n    请把具体哪里难看写进 --notes，将来用它做特征/规则迭代的依据。")
    print(f"  共 {sum(1 for _ in LABELS.open(encoding='utf-8'))} 条样本")
    return 0


def cmd_rubric(args: argparse.Namespace) -> int:
    print("""美学评审表（人工 / VLM 用，逐页 1~5 分）

每页问 5 个问题，任一题 ≤2 分标"需重做"：
  1. 视觉主角：有没有一个明确主视觉（图/大字形/色块承托）？
  2. 层级：标题/论点/解释能否一眼分清主次（不看字号看重量）？
  3. 对齐与呼吸：元素边界对齐吗？留白成块还是散落？
  4. 克制：颜色/装饰/线条是否服务内容？有没有"为了好看而加"？
  5. 信息完整：删掉任一图形，逻辑会不会缺一块？

与规则分（本工具）的关系：
  · 规则分 = 标杆吻合度，决定能不能交付，硬性封顶不可申诉；
  · 人工/VLM 低分项写进返工单，但不覆盖规则分；
  · 两者冲突（规则分高、人说难看）→ 以人为准，并把这条差异记进 labels.jsonl，
    说明规则还缺判据——这正是以后训练模型的输入。

标注格式（labels.jsonl 一行一条）：
  {"deck": "...", "score": 82.5, "dims": {...}, "features": {...},
   "human": {"1": 4, "2": 3, "3": 4, "4": 2, "5": 5, "verdict": "需修"},
   "notes": "第 9 页太空"}
""")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="美学评判：标杆吻合度 + 标注管道")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("rate", help="给一份 pptx 打分")
    p.add_argument("deck")
    p.add_argument("--renders")
    p.add_argument("--pattern", default="*.png")
    p.add_argument("--threshold", type=float, default=85.0)
    p.add_argument("--save", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--model", help="active.py fit 产出的 model.json（用学到的权重打分）")
    p.set_defaults(func=cmd_rate)

    p = sub.add_parser("label", help="记录人工/VLM 的 5 项评分（训练集标签）")
    p.add_argument("deck")
    p.add_argument("--scores", required=True, help="5 个 1~5 分，逗号分隔：主角,层级,对齐,克制,完整")
    p.add_argument("--verdict", default="需修")
    p.add_argument("--notes", default="")
    p.add_argument("--renders")
    p.add_argument("--pattern", default="*.png")
    p.set_defaults(func=cmd_label)

    p = sub.add_parser("rubric", help="打印人工/VLM 评审表")
    p.set_defaults(func=cmd_rubric)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
