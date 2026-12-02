#!/usr/bin/env python3
"""dataset —— 美学评判器的训练数据管道（特征 + 标签 + 配对 + 合成负样本）。

**为什么需要它**：现在没有数据可训。而"等数据"不会自己发生——必须先把**采集入口**做出来，
每交付一本就自动落一行特征；同时用**合成负样本**在没有人工标注的情况下先造出可用的配对。

四类数据来源（本工具覆盖 ①③④）：

    ① 历史稿（已有）：标杆 B / 普通 C1~C5 / 被否 A / 我们自己的 v1.v2.v3 …
       → `build` 批量提特征，按项目历史给"档位"（5 标杆 / 4 可交付 / 3 普通 / 2 被打回）
    ② 真实反馈（最贵）：用户每次说"好/不好、哪里难看" → `label`（在 score.py 里）落进 labels.jsonl
    ③ 合成负样本（可无限造）：把好稿按已知 AI 味规则降级 → `degrade`，标签天然已知
    ④ 公开语料：模板站/作品集只有正样本（能训"像不像好的"），负样本还得靠 ③

**标签用配对（pairwise）而不是绝对分**
人工给"这本几分"很不稳定（同一个人隔天能差 2 分）；但"A 和 B 哪本更好看"很稳。
配对样本训排序模型（Bradley-Terry / pairwise logistic），200~500 对就能出可用的权重。

用法：
    python dataset.py build  --spec dataset_spec.json -o dataset/features.jsonl
    python dataset.py pairs  --features dataset/features.jsonl -o dataset/pairs.jsonl
    python dataset.py degrade <deck.pptx> -o out/bad_*.pptx --profile shrink-font,empty-boxes,cards
    python dataset.py stats  --features dataset/features.jsonl
    python dataset.py init-spec -o dataset_spec.json        # 生成一份可编辑的清单模板
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE_DIRS = {"score": HERE, "designcheck": HERE.parent / "designcheck", "ai_smell": HERE.parent / "aismell"}

TIER_NAMES = {5: "标杆", 4: "可交付", 3: "普通", 2: "被打回", 1: "废稿"}


def _load(folder: Path, name: str):
    for path in (folder / f"{name}.py", HERE / f"{name}.py"):
        if path.is_file():
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)  # type: ignore[union-attr]
            return module
    return None


def extract_features(deck: Path, renders: Path | None, pattern: str) -> dict | None:
    score = _load(GATE_DIRS["score"], "score")
    if score is None:
        raise SystemExit("✗ 找不到 score.py（需要与本工具同目录或兄弟目录）")
    try:
        result = score.rate(deck, renders, pattern)
    except Exception as exc:  # noqa: BLE001 - 单本失败不影响整批
        print(f"  ! 跳过 {deck.name}：{exc}")
        return None
    return {"deck": str(deck), "name": deck.name, **result["features"], "rule_score": result["score"]}


def cmd_init_spec(args: argparse.Namespace) -> int:
    spec = {
        "_note": "每行一本稿：path=pptx 路径，tier=档位（5 标杆/4 可交付/3 普通/2 被打回/1 废稿），"
                 "renders=每页 PNG 目录（可空，空了色彩维度按中性计）。",
        "decks": [
            {"path": "new/inputs/B-朋友做的-价值判断和价值选择.pptx",
             "tier": 5, "renders": "new/out/渲染/B", "pattern": "*.PNG", "note": "标杆（她的稿）"},
            {"path": "new/inputs/C1-张超-工匠精神.pptx", "tier": 3, "renders": "", "note": "普通学生作业"},
            {"path": "work5/out/工匠精神说课_16页_v3.pptx", "tier": 4,
             "renders": "work5/renders", "pattern": "page_*.png", "note": "配方库重建版"},
            {"path": "work4/out/工匠精神说课_16页.pptx", "tier": 2,
             "renders": "work4/renders", "pattern": "page-*.png", "note": "被打回：12pt 正文"},
        ],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已写 {out}：把你有 judgment 的稿子按档位填进去（tier 越高越好）")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec)
    if not spec_path.is_file():
        raise SystemExit(f"✗ 清单不存在：{spec_path}（先跑 init-spec）")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows, skipped = [], 0
    for item in spec.get("decks", []):
        deck = Path(item["path"])
        if not deck.is_file():
            print(f"  ! 跳过（不存在）：{deck}")
            skipped += 1
            continue
        renders = Path(item["renders"]) if item.get("renders") else None
        features = extract_features(deck, renders, item.get("pattern", "*.png"))
        if features is None:
            skipped += 1
            continue
        features.update({"tier": int(item.get("tier", 3)), "note": item.get("note", "")})
        rows.append(features)
        print(f"  ✓ tier={features['tier']}({TIER_NAMES.get(features['tier'], '?')}) "
              f"规则分 {features['rule_score']:>5}  {deck.name}")
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"\n写出 {len(rows)} 本特征 -> {out}（跳过 {skipped}）")
    print("下一步：python dataset.py pairs --features " + str(out))
    return 0


def cmd_pairs(args: argparse.Namespace) -> int:
    path = Path(args.features)
    if not path.is_file():
        raise SystemExit(f"✗ 找不到 {path}")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    pairs = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            if a["tier"] == b["tier"]:
                continue
            win, lose = (a, b) if a["tier"] > b["tier"] else (b, a)
            pairs.append({
                "better": win["name"], "worse": lose["name"],
                "better_tier": win["tier"], "worse_tier": lose["tier"],
                "margin": win["tier"] - lose["tier"],
                "better_rule": win.get("rule_score"), "worse_rule": lose.get("rule_score"),
                "better_features": {k: v for k, v in win.items()
                                    if k not in {"name", "deck", "note", "tier", "rule_score"}},
                "worse_features": {k: v for k, v in lose.items()
                                   if k not in {"name", "deck", "note", "tier", "rule_score"}},
            })
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(json.dumps(p, ensure_ascii=False) for p in pairs) + "\n", encoding="utf-8")
    print(f"生成 {len(pairs)} 个配对（同档位的不产生配对）-> {out}")
    if len(pairs) < 50:
        print(f"⚠ 只有 {len(pairs)} 对：排序模型通常要 200~500 对。"
              f"\n  两条路补齐：①同一个 tier 里再细分（把'可交付'拆成 4.5/4.0）②用 degrade 合成负样本")
    return 0


def cmd_degrade(args: argparse.Namespace) -> int:
    """把一份好稿按已知 AI 味规则降级，产出配对的负样本（标签天然已知）。"""
    from pptx import Presentation
    from pptx.util import Pt, Emu
    from pptx.enum.shapes import MSO_SHAPE

    src = Path(args.deck)
    if not src.is_file():
        raise SystemExit(f"✗ 找不到 {src}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    profiles = [p.strip() for p in args.profile.split(",") if p.strip()]

    prs = Presentation(str(src))
    changed = {"shrink-font": 0, "empty-boxes": 0, "cards": 0}
    for slide in prs.slides:
        if "shrink-font" in profiles:
            for shape in slide.shapes:
                if not shape.has_text_frame:
                    continue
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if run.font.size:
                            run.font.size = Pt(max(8, round(run.font.size.pt * 0.6)))
                            changed["shrink-font"] += 1
        if "empty-boxes" in profiles:
            # 加两个虚线空框（AI 最爱用来"等图"）
            for k in range(2):
                box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                            Emu(int(prs.slide_width * 0.55)),
                                            Emu(int(prs.slide_height * (0.2 + k * 0.3))),
                                            Emu(int(prs.slide_width * 0.35)),
                                            Emu(int(prs.slide_height * 0.25)))
                box.fill.background()
                box.line.width = Pt(1)
                from pptx.enum.dml import MSO_LINE_DASH_STYLE
                box.line.dash_style = MSO_LINE_DASH_STYLE.DASH
                changed["empty-boxes"] += 1
        if "cards" in profiles:
            # 底部并排三卡（等距三卡）
            from pptx.util import Inches
            for k in range(3):
                box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                             Inches(0.8 + k * 3.9), Inches(5.4),
                                             Inches(3.5), Inches(1.4))
                box.fill.solid()
                box.fill.fore_color.rgb = __import__("pptx").dml.color.RGBColor(0xF2, 0xE9, 0xE2)
                box.line.fill.background()
                changed["cards"] += 1
    prs.save(str(out))
    print(f"已生成降级稿：{out}")
    for key, value in changed.items():
        if key in profiles:
            print(f"  {key}: 改动 {value} 处")
    print("  → 这份稿的标签天然已知（比原稿差），可直接作为配对里的 'worse'")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    path = Path(args.features)
    if not path.is_file():
        raise SystemExit(f"✗ 找不到 {path}")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(f"{len(rows)} 本稿")
    by_tier: dict[int, list[dict]] = {}
    for row in rows:
        by_tier.setdefault(row["tier"], []).append(row)
    for tier in sorted(by_tier, reverse=True):
        items = by_tier[tier]
        scores = [i["rule_score"] for i in items]
        print(f"  tier {tier}（{TIER_NAMES.get(tier, '?')}）：{len(items)} 本，"
              f"规则分 {min(scores)}~{max(scores)}")
    # 简单的一致性检查：规则分与 tier 是否同向
    ordered = sorted(rows, key=lambda r: r["tier"])
    inversions = sum(1 for a, b in zip(ordered, ordered[1:]) if b["rule_score"] < a["rule_score"])
    print(f"\n规则分与档位的一致性：{len(ordered) - 1 - inversions}/{len(ordered) - 1} 相邻对同向")
    if inversions:
        print(f"  有 {inversions} 处逆序 → 说明规则分还没抓住那部分差异（这正是要训模型的地方）")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="美学数据管道：特征 / 配对 / 合成负样本")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init-spec", help="生成数据清单模板")
    p.add_argument("-o", "--out", default="dataset_spec.json")
    p.set_defaults(func=cmd_init_spec)

    p = sub.add_parser("build", help="批量提特征")
    p.add_argument("--spec", required=True)
    p.add_argument("-o", "--out", default="dataset/features.jsonl")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("pairs", help="按档位生成配对样本")
    p.add_argument("--features", required=True)
    p.add_argument("-o", "--out", default="dataset/pairs.jsonl")
    p.set_defaults(func=cmd_pairs)

    p = sub.add_parser("degrade", help="合成降级负样本")
    p.add_argument("deck")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--profile", default="shrink-font,empty-boxes,cards")
    p.set_defaults(func=cmd_degrade)

    p = sub.add_parser("stats", help="看数据分布与规则分一致性")
    p.add_argument("--features", required=True)
    p.set_defaults(func=cmd_stats)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
