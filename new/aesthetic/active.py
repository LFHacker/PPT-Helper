#!/usr/bin/env python3
"""active —— 主动学习循环：挑最该标注的样本 → 拿标签 → 拟合权重 → 再挑。

**为什么用主动学习而不是"标一堆再训"**
标注是人的时间，最贵的资源。随机挑 100 对，可能 80 对是"一眼就知道谁好"的废话；
而"规则分几乎一样、feature 又互相矛盾"的那几对，才是能改变模型判断的样本。
主动学习就是**只问这些**。

**循环四步**
    select : 从候选池里挑 K 个"最不确定"的配对（模型 p≈0.5，或规则分差距小）
    ask    : 生成盲选页（两版并排），用户点一下选哪个更好
    label  : 标签写进 labels.jsonl（配对格式）
    fit    : 用所有标签拟合 Bradley-Terry（逻辑回归）→ model.json 的权重
    然后回到 select，用新权重挑下一批。

**没有模型时也能跑**：先用"规则分差距"当不确定度，攒到 ≥10 对再 fit。

用法：
    python active.py select --features dataset/features.jsonl --k 8 [-o label_queue.json]
    python active.py fit    --features dataset/features.jsonl --labels labels/pairs.jsonl -o model.json
    python active.py eval   --features dataset/features.jsonl --labels labels/pairs.jsonl [--model model.json]
    python active.py simulate --features dataset/features.jsonl   # 用档位当弱标签，演示整条链路
    python active.py ask    --queue label_queue.json -o blind.html
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FEATURES = [
    "shapes_per_slide", "skeleton_jaccard", "font_levels", "font_gap_median",
    "min_body_px", "decor_median", "full_bleed_ratio", "blank_pct",
    "hue_consistency", "design_errors",
]
MODEL = HERE / "model.json"


class ActiveError(RuntimeError):
    """可预期失败"""


# ---------------------------------------------------------------- 数据

def load_features(path: Path) -> list[dict]:
    if not path.is_file():
        raise ActiveError(f"找不到特征文件：{path}（先跑 dataset.py build）")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        raise ActiveError("特征文件是空的")
    return rows


def load_pairs(path: Path | None) -> list[dict]:
    if path is None or not Path(path).is_file():
        return []
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def vector(row: dict, medians: dict[str, float]) -> np.ndarray:
    values = []
    for key in FEATURES:
        value = row.get(key)
        values.append(medians[key] if value is None else float(value))
    return np.array(values, dtype=float)


def medians_of(rows: list[dict]) -> dict[str, float]:
    out = {}
    for key in FEATURES:
        vals = [r.get(key) for r in rows if r.get(key) is not None]
        out[key] = float(np.median(vals)) if vals else 0.0
    return out


def pair_vector(better: dict, worse: dict, medians: dict[str, float], scale: np.ndarray) -> np.ndarray:
    diff = vector(better, medians) - vector(worse, medians)
    return diff / np.where(scale == 0, 1.0, scale)


def scale_of(rows: list[dict], medians: dict[str, float]) -> np.ndarray:
    matrix = np.array([vector(r, medians) for r in rows])
    scale = matrix.std(axis=0)
    return np.where(scale == 0, 1.0, scale)


# ---------------------------------------------------------------- 模型

def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def fit_bt(pairs: list[dict], medians: dict[str, float], scale: np.ndarray,
           l2: float = 0.05, lr: float = 0.2, steps: int = 800) -> np.ndarray:
    """Bradley-Terry：P(A 更好) = σ(w·(f_A − f_B))。"""
    X = np.array([pair_vector(p["better_features"], p["worse_features"], medians, scale) for p in pairs])
    y = np.ones(len(X))
    w = np.zeros(len(FEATURES))
    for _ in range(steps):
        grad = X.T @ (sigmoid(X @ w) - y) / len(X) + l2 * w
        w -= lr * grad
    return w


def strength_of(row: dict, medians: dict[str, float], scale: np.ndarray, weights: np.ndarray) -> float:
    """单本稿的 Bradley-Terry 强度：((f - median) / scale) · w。

    ⚠ 必须和 pair_vector 用同一套归一（配对时用差值，差值天然去中心，
      单本必须显式减 median，否则尺度完全不同——真踩过：bench_strength 算成 9.3，
      而实际是 -0.07，导致所有稿对标杆胜率都是 0）。
    """
    f = vector(row, medians)
    m = np.array([medians[k] for k in FEATURES])
    s = np.where(scale == 0, 1.0, scale)
    return float(((f - m) / s) @ weights)


def predict(model: np.ndarray, a: dict, b: dict, medians: dict[str, float], scale: np.ndarray) -> float:
    """返回 P(a 比 b 更好)。"""
    return float(sigmoid(model @ pair_vector(a, b, medians, scale)))


# ---------------------------------------------------------------- select

def build_candidate_pairs(rows: list[dict], medians: dict[str, float], scale: np.ndarray,
                          model: np.ndarray | None, k: int) -> list[dict]:
    """从候选池里挑最不确定的配对。"""
    scored = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            score_gap = abs(a.get("rule_score", 0) - b.get("rule_score", 0))
            if model is not None:
                p = predict(model, a, b, medians, scale)
                uncertainty = 1.0 - abs(2 * p - 1)      # p≈0.5 最不确定
                reason = f"模型 p={p:.2f}（越接近 0.5 越值得问）"
            else:
                # 没有模型：规则分越接近越可能是"规则分不清"的样本
                uncertainty = max(0.0, 1.0 - score_gap / 20.0)
                reason = f"规则分差 {score_gap:.1f}（差距越小越值得问）"
            # 特征距离小的更值钱（模型看到的两个样本几乎一样，但人类可能分得出）
            dist = float(np.linalg.norm(pair_vector(a, b, medians, scale)))
            uncertainty = 0.7 * uncertainty + 0.3 * max(0.0, 1.0 - dist / 4.0)
            scored.append({"a": a["name"], "b": b["name"], "uncertainty": round(uncertainty, 4),
                           "a_score": a.get("rule_score"), "b_score": b.get("rule_score"),
                           "a_tier": a.get("tier"), "b_tier": b.get("tier"), "why": reason})
    scored.sort(key=lambda p: p["uncertainty"], reverse=True)
    # 多样性：同一个 a 最多出现 2 次，避免一次全问同一本
    picked, used = [], {}
    for item in scored:
        if used.get(item["a"], 0) >= 2 or used.get(item["b"], 0) >= 2:
            continue
        picked.append(item)
        used[item["a"]] = used.get(item["a"], 0) + 1
        used[item["b"]] = used.get(item["b"], 0) + 1
        if len(picked) >= k:
            break
    return picked


def _features_by_name(rows: list[dict], name: str) -> dict:
    for row in rows:
        if row["name"] == name or Path(row["name"]).stem == Path(name).stem:
            return row
    raise ActiveError(f"特征池里没有这本：{name}")

def cmd_record(args: argparse.Namespace) -> int:
    """把一次盲选结果写成配对标签（better / worse）。

    这是"主动学习闭环"最后一段：ask 出盲选页 → 人点一下 → record 落标签 → fit。
    """
    rows = load_features(Path(args.features))
    better = _features_by_name(rows, args.better)
    worse = _features_by_name(rows, args.worse)
    entry = {
        "better_features": {k: better.get(k) for k in FEATURES},
        "worse_features": {k: worse.get(k) for k in FEATURES},
        "better": better["name"], "worse": worse["name"],
        "source": "human-blind-pick", "note": args.note,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    total = sum(1 for _ in out.open(encoding="utf-8"))
    print(f"✓ 已记录：{better['name'][:30]} > {worse['name'][:30]}")
    print(f"  标签库 {out} 现有 {total} 对")
    if total < 10:
        print("  （<10 对，先继续攒；够 10 对再 fit）")
    return 0


def cmd_select(args: argparse.Namespace) -> int:
    rows = load_features(Path(args.features))
    medians = medians_of(rows)
    scale = scale_of(rows, medians)
    model = None
    if args.model and Path(args.model).is_file():
        model = np.array(json.loads(Path(args.model).read_text(encoding="utf-8"))["weights"])
    queue = build_candidate_pairs(rows, medians, scale, model, args.k)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"model_used": bool(model is not None), "items": queue},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"挑出 {len(queue)} 对最该标注的样本 -> {out}\n")
    for idx, item in enumerate(queue, 1):
        print(f"{idx:>2}. 不确定度 {item['uncertainty']:.2f}　{item['a'][:26]}  vs  {item['b'][:26]}")
        print(f"    规则分 {item['a_score']} vs {item['b_score']}　{item['why']}")
    print("\n下一步：用 active.py ask 生成盲选页，人工选完写回 labels/pairs.jsonl 再 fit")
    return 0


# ---------------------------------------------------------------- fit / eval

def cmd_fit(args: argparse.Namespace) -> int:
    rows = load_features(Path(args.features))
    pairs = load_pairs(Path(args.labels) if args.labels else None)
    if len(pairs) < 2:
        raise ActiveError(f"只有 {len(pairs)} 对标签，不够拟合（至少 2 对，建议 ≥10）")
    medians = medians_of(rows)
    scale = scale_of(rows, medians)
    weights = fit_bt(pairs, medians, scale, l2=args.l2)
    bench_name = None
    bench_strength = None
    for row in rows:
        if row.get("tier") == 5 or "B-朋友" in row.get("name", ""):
            bench_name = row["name"]
            bench_strength = strength_of(row, medians, scale, weights)
            break
    model = {"features": FEATURES, "weights": weights.round(4).tolist(),
             "medians": {k: round(v, 4) for k, v in medians.items()},
             "scale": [round(float(v), 4) for v in scale],
             "bench_name": bench_name, "bench_strength": None if bench_strength is None else round(bench_strength, 4),
             "n_pairs": len(pairs), "l2": args.l2,
             "note": "Bradley-Terry 权重 + 训练池的 median/scale；score.py --model 用它对标杆算胜率"}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(model, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已拟合 {len(pairs)} 对 -> {out}\n权重（正 = 越大越好，负 = 越大越差）：")
    order = np.argsort(-np.abs(weights))
    for idx in order:
        print(f"  {FEATURES[idx]:<20}{weights[idx]:+.3f}")
    return 0


def pairwise_accuracy(preds: list[float], ys: list[int]) -> float:
    if not preds:
        return 0.0
    return sum(1 for p, y in zip(preds, ys) if (p >= 0.5) == (y == 1)) / len(preds)


def cmd_eval(args: argparse.Namespace) -> int:
    rows = load_features(Path(args.features))
    pairs = load_pairs(Path(args.labels) if args.labels else None)
    if len(pairs) < 4:
        raise ActiveError(f"只有 {len(pairs)} 对标签，样本太少，评估没有意义（建议 ≥20 对）")
    medians = medians_of(rows)
    scale = scale_of(rows, medians)

    # 规则基线：用 pairs 里记录的 better_rule / worse_rule
    rule_pairs = [p for p in pairs if p.get("better_rule") is not None and p.get("worse_rule") is not None]
    ys = [1] * len(pairs)
    if len(rule_pairs) >= 2 and len({(p["better_rule"], p["worse_rule"]) for p in rule_pairs}) > 1:
        rule_preds = [1.0 if p["better_rule"] >= p["worse_rule"] else 0.0 for p in rule_pairs]
        rule_acc = pairwise_accuracy(rule_preds, [1] * len(rule_pairs))
        rule_note = f"（可用 {len(rule_pairs)} 对）"
    else:
        rule_acc = None
        rule_note = "（pairs 里缺 rule_score 或全都相等，无法评估基线——不要显示成 100%）"

    # 留一法交叉验证（n 小的时候比 5 折更稳）
    correct = 0
    for i in range(len(pairs)):
        train = pairs[:i] + pairs[i + 1:]
        weights = fit_bt(train, medians, scale, l2=args.l2, steps=400)
        p = predict(weights, pairs[i]["better_features"], pairs[i]["worse_features"], medians, scale)
        correct += 1 if p >= 0.5 else 0
    loo_acc = correct / len(pairs)

    print(f"标签 {len(pairs)} 对")
    if rule_acc is None:
        print(f"  规则分基线：{rule_note}")
    else:
        print(f"  规则分基线准确率：{rule_acc:.0%} {rule_note}")
    print(f"  学到权重（留一法）：{loo_acc:.0%}")
    if len(pairs) < 50:
        print("  ⚠ 样本 <50 对，这两个数字波动会很大，只能看方向不能当结论")
    if args.model:
        model = np.array(json.loads(Path(args.model).read_text(encoding="utf-8"))["weights"])
        preds = [predict(model, p["better_features"], p["worse_features"], medians, scale) for p in pairs]
        print(f"  指定模型（样本内，会偏高）：{pairwise_accuracy(preds, ys):.0%}")
    return 0


def cmd_simulate(args: argparse.Namespace) -> int:
    """用档位当弱标签跑通整条链路（不是真人工标注，只验证管道）。"""
    rows = load_features(Path(args.features))
    medians = medians_of(rows)
    scale = scale_of(rows, medians)
    pairs = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            if a.get("tier", 0) == b.get("tier", 0):
                continue
            win, lose = (a, b) if a["tier"] > b["tier"] else (b, a)
            pairs.append({"better_features": {k: win.get(k) for k in FEATURES + ["rule_score"]},
                          "worse_features": {k: lose.get(k) for k in FEATURES + ["rule_score"]}})
    if len(pairs) < 4:
        raise ActiveError("档位差异不足以生成配对")
    weights = fit_bt(pairs, medians, scale, l2=args.l2)
    print(f"用 {len(pairs)} 个档位配对（弱标签）拟合：")
    order = np.argsort(-np.abs(weights))
    for idx in order[:8]:
        print(f"  {FEATURES[idx]:<20}{weights[idx]:+.3f}")
    # 检验：学到的权重的分数排序是否还原档位
    scores = {}
    for row in rows:
        scores[row["name"]] = strength_of(row, medians, scale, weights)
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    print("\n学到的权重给各稿排序（tier 应大致从高到低）：")
    tier_of = {r["name"]: r.get("tier") for r in rows}
    for name, score in ranked:
        print(f"  {score:+.2f}　tier={tier_of.get(name)}　{name[:40]}")
    print("\n下一步：把这些当先验，用 active.py select 挑规则分/模型分接近的样本让人工盲选，再 fit")
    return 0


# ---------------------------------------------------------------- ask（盲选页）

def cmd_ask(args: argparse.Namespace) -> int:
    queue_path = Path(args.queue)
    if not queue_path.is_file():
        raise ActiveError(f"找不到队列：{queue_path}（先跑 select）")
    queue = json.loads(queue_path.read_text(encoding="utf-8"))
    items = queue.get("items", [])
    if not items:
        raise ActiveError("队列是空的")
    rows = []
    html = ["<!doctype html><meta charset='utf-8'><title>PPT 盲选</title>",
            "<style>body{font-family:system-ui;max-width:900px;margin:2rem auto;line-height:1.7}"
            "h2{margin-top:2rem;border-bottom:1px solid #ddd;padding-bottom:.3rem}"
            ".pair{display:flex;gap:1rem;margin:.5rem 0}.card{flex:1;border:1px solid #ddd;"
            "padding:.8rem;border-radius:8px}.tag{color:#666;font-size:.9em}"
            "button{padding:.4rem .9rem;margin-right:.4rem;border-radius:6px;border:1px solid #999;"
            "background:#fff;cursor:pointer}</style>"]
    for idx, item in enumerate(items, 1):
        html.append(f"<h2>第 {idx} 对</h2>")
        html.append("<div class='pair'>")
        for side in ("a", "b"):
            name = item[side]
            score = item.get(f"{side}_score")
            tier = item.get(f"{side}_tier")
            html.append(f"<div class='card'><b>{name}</b><br>"
                        f"<span class='tag'>规则分 {score} · 档位 {tier}</span><br>"
                        f"<button>左边更好</button> <button>右边更好</button> <button>都不行</button></div>"
                        if side == "a" else
                        f"<div class='card'><b>{name}</b><br>"
                        f"<span class='tag'>规则分 {score} · 档位 {tier}</span></div>")
        html.append("</div>")
        rows.append({"pair": idx, "a": item["a"], "b": item["b"], "choice": ""})
    html.append("<p style='color:#888;margin-top:2rem'>"
                "选完把结果写成 pairs.jsonl（better_features / worse_features）再跑 active.py fit。"
                "按钮在本机只做标记，不写文件。</p>")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(html), encoding="utf-8")
    print(f"已生成盲选页：{out}（{len(items)} 对）")
    print("提示：页面里按钮只做标记；真正的标签请用 score.py label 或手写 pairs.jsonl")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="主动学习：挑样本 → 标注 → 拟合 → 再挑")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("select", help="挑最不确定的配对")
    p.add_argument("--features", required=True)
    p.add_argument("--k", type=int, default=8)
    p.add_argument("--model")
    p.add_argument("-o", "--out", default="label_queue.json")
    p.set_defaults(func=cmd_select)

    p = sub.add_parser("fit", help="用标签拟合权重")
    p.add_argument("--features", required=True)
    p.add_argument("--labels")
    p.add_argument("--l2", type=float, default=0.05)
    p.add_argument("-o", "--out", default=str(MODEL))
    p.set_defaults(func=cmd_fit)

    p = sub.add_parser("eval", help="规则基线 vs 学到权重")
    p.add_argument("--features", required=True)
    p.add_argument("--labels")
    p.add_argument("--model")
    p.add_argument("--l2", type=float, default=0.05)
    p.set_defaults(func=cmd_eval)

    p = sub.add_parser("simulate", help="用档位当弱标签跑通链路")
    p.add_argument("--features", required=True)
    p.add_argument("--l2", type=float, default=0.05)
    p.set_defaults(func=cmd_simulate)

    p = sub.add_parser("record", help="把一次盲选写成配对标签")
    p.add_argument("--features", required=True)
    p.add_argument("--better", required=True)
    p.add_argument("--worse", required=True)
    p.add_argument("--note", default="")
    p.add_argument("-o", "--out", default="labels/pairs.jsonl")
    p.set_defaults(func=cmd_record)

    p = sub.add_parser("ask", help="生成盲选页")
    p.add_argument("--queue", required=True)
    p.add_argument("-o", "--out", default="blind.html")
    p.set_defaults(func=cmd_ask)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ActiveError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
