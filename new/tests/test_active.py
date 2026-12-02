#!/usr/bin/env python3
"""active 自检：拟合方向 / 选样逻辑 / 评估 / 盲选页。

要守住三件事：
  · 拟合出来的权重方向要对（"设计 error 多"必须是负权重）
  · 主动学习挑的是**最不确定**的配对，且不会一次性全问同一本
  · 标签不够时明确拒绝，不许给出假结论

用法：python new/tests/test_active.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
AES = HERE.parent / "aesthetic"
TOOL = AES / "active.py"
REPO = HERE.parent.parent
FEATURES = REPO / "dataset" / "features.jsonl"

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


def load():
    spec = importlib.util.spec_from_file_location("active", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["active"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def main() -> int:
    m = load()

    print("=" * 70)
    print("1. 拟合方向（构造可分数据）")
    print("=" * 70)
    rows = [
        {"name": "good", "shapes_per_slide": 12, "skeleton_jaccard": 0.15, "font_levels": 4,
         "font_gap_median": 1.2, "min_body_px": 18, "decor_median": 2, "full_bleed_ratio": 0.23,
         "blank_pct": 54, "hue_consistency": 96, "design_errors": 0, "rule_score": 100, "tier": 5},
        {"name": "bad", "shapes_per_slide": 20, "skeleton_jaccard": 0.45, "font_levels": 2,
         "font_gap_median": 3.3, "min_body_px": 12, "decor_median": 0, "full_bleed_ratio": 0.6,
         "blank_pct": 30, "hue_consistency": 40, "design_errors": 6, "rule_score": 55, "tier": 2},
    ]
    medians = m.medians_of(rows)
    scale = m.scale_of(rows, medians)
    pairs = [{"better_features": rows[0], "worse_features": rows[1]}]
    weights = m.fit_bt(pairs, medians, scale, l2=0.0, steps=1500)
    idx = {name: i for i, name in enumerate(m.FEATURES)}
    check("design_errors 权重为负（越多越差）", weights[idx["design_errors"]] < 0,
          f"{weights[idx['design_errors']]:+.3f}")
    check("skeleton_jaccard 权重为负（越像越差）", weights[idx["skeleton_jaccard"]] < 0,
          f"{weights[idx['skeleton_jaccard']]:+.3f}")
    check("hue_consistency 权重为正（越一致越好）", weights[idx["hue_consistency"]] > 0,
          f"{weights[idx['hue_consistency']]:+.3f}")
    p = m.predict(weights, rows[0], rows[1], medians, scale)
    check("好稿胜率 > 0.5", p > 0.5, f"{p:.3f}")

    print()
    print("=" * 70)
    print("2. 选样：挑最不确定、且有多样性约束")
    print("=" * 70)
    if FEATURES.is_file():
        feats = m.load_features(FEATURES)
        med = m.medians_of(feats)
        sc = m.scale_of(feats, med)
        picked = m.build_candidate_pairs(feats, med, sc, None, 5)
        check("挑出 5 对", len(picked) == 5, str(len(picked)))
        check("按不确定度降序", all(picked[i]["uncertainty"] >= picked[i + 1]["uncertainty"]
                                   for i in range(len(picked) - 1)),
              str([round(p["uncertainty"], 2) for p in picked]))
        counts: dict[str, int] = {}
        for item in picked:
            for side in ("a", "b"):
                counts[item[side]] = counts.get(item[side], 0) + 1
        check("同一本最多出现 2 次（多样性）", max(counts.values()) <= 2, str(counts))
        check("第一对是规则分接近的", "规则分差" in picked[0]["why"], picked[0]["why"])
    else:
        check("特征文件存在（缺失则跳过）", True, "本机无 dataset/features.jsonl")

    print()
    print("=" * 70)
    print("3. 拟合 / 评估 / 拒绝假结论")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        feats_path = root / "f.jsonl"
        if FEATURES.is_file():
            feats_path.write_text(FEATURES.read_text(encoding="utf-8"), encoding="utf-8")
            pairs_path = root / "pairs.jsonl"
            labels = []
            for line in (REPO / "dataset" / "pairs.jsonl").read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                item = json.loads(line)
                labels.append({"better_features": item["better_features"],
                               "worse_features": item["worse_features"]})
            pairs_path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in labels),
                                  encoding="utf-8")
            r = run("fit", "--features", str(feats_path), "--labels", str(pairs_path),
                    "-o", str(root / "model.json"))
            check("fit 成功并写模型", r.returncode == 0 and (root / "model.json").is_file(),
                  r.stdout + r.stderr)
            r = run("eval", "--features", str(feats_path), "--labels", str(pairs_path))
            check("eval 打印规则基线与留一法", "规则分基线" in r.stdout and "留一法" in r.stdout,
                  r.stdout)
            r = run("simulate", "--features", str(feats_path))
            check("simulate 能跑", r.returncode == 0 and "权重" not in r.stderr, r.stdout[:200])
            r = run("select", "--features", str(feats_path), "--k", "3",
                    "-o", str(root / "q.json"))
            check("select 写队列", r.returncode == 0 and (root / "q.json").is_file())
            r = run("ask", "--queue", str(root / "q.json"), "-o", str(root / "blind.html"))
            check("ask 生成盲选页", r.returncode == 0 and (root / "blind.html").is_file())

        too_few = root / "few.jsonl"
        too_few.write_text(json.dumps({"better_features": {}, "worse_features": {}}), encoding="utf-8")
        r = run("fit", "--features", str(feats_path), "--labels", str(too_few))
        check("标签不足 → 拒绝（exit 2）", r.returncode == 2, r.stdout)
        r = run("fit", "--features", str(root / "不存在.jsonl"))
        check("特征文件不存在 → exit 2", r.returncode == 2)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
