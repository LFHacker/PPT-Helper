#!/usr/bin/env python3
"""judge —— 视觉模型评审器（判定权在"看图"，不在算分）。

**为什么换掉算分**
特征分到 95+ 就饱和：v3 与标杆在形状数/留白/饱和度/字号阶梯上已经贴死，算分说"一样好"，
但人一眼看出一股 AI 味。**那股味道在构图、呼吸、质感里，只能用眼睛判断。**

所以分工改成：
    代码  = 把页面拼成可看的图、发评审请求、收结构化结果、汇总打回（机械活）
    视觉模型 = 看图、打分、指出"哪一页哪个位置不对"（判断活）

评审维度（每页 1~5 分，必须给证据；低于 3 分必须说出"改哪里"）：
    1 视觉主角   这页有没有一个抓住眼睛的东西
    2 层级       标题/论点/解释是否一眼分主次（不看字号看重量）
    3 呼吸与对齐 元素是否对齐、留白是否成块
    4 克制       颜色/装饰/线条是否服务内容，有没有"为了好看而加"
    5 信息价值   删掉任一图形会不会缺一块信息

用法：
    python judge.py sheet <renders目录> -o sheet.png [--cols 4] [--pattern "*.png"]
    python judge.py prompt -o judge_prompt.md [--pages 16]
    python judge.py record --deck <name> --page 03 --scores 4,3,4,2,4 --issues "…" [-o labels]
    python judge.py report --labels labels/vision.jsonl [--deck <name>]
"""

from __future__ import annotations

import argparse

# Windows 系统目录一律走环境变量（不写死盘符；2026-11-29 换机修复）
def _sys_dir(name: str, env: str = "WINDIR") -> Path:
    """Windows 系统目录：一律从环境变量取，拿不到才用 %SystemDrive% 拼。"""
    root = os.environ.get(env) or os.environ.get("SystemRoot")
    if not root:
        root = str(os.environ.get("SystemDrive", "C:")) + "\\Windows"
    return Path(root) / name
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABELS = HERE / "vision_labels.jsonl"

DIMS = ["视觉主角", "层级", "呼吸与对齐", "克制", "信息价值"]
DIM_KEYS = ["lead", "hierarchy", "breathing", "restraint", "value"]


class JudgeError(RuntimeError):
    """可预期失败"""


def cmd_sheet(args: argparse.Namespace) -> int:
    """把每页缩略图拼成一张带页码的图，供视觉模型一次看完。"""
    from PIL import Image, ImageDraw, ImageFont

    folder = Path(args.dir)
    if not folder.is_dir():
        raise JudgeError(f"目录不存在：{folder}")
    files = sorted(p for p in folder.glob(args.pattern) if p.is_file())
    if not files:
        raise JudgeError(f"没找到匹配 {args.pattern} 的图片")
    cols = max(1, min(args.cols, len(files)))
    rows = (len(files) + cols - 1) // cols
    thumb_w = args.width // cols
    thumb_h = int(thumb_w * 9 / 16)
    pad = 8
    label_h = 26
    sheet = Image.new("RGB", (cols * thumb_w + (cols + 1) * pad,
                              rows * (thumb_h + label_h) + (rows + 1) * pad), "white")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(str(_sys_dir("Fonts") / "msyh.ttc"), 20)
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default()

    for idx, file in enumerate(files):
        row, col = divmod(idx, cols)
        x = pad + col * (thumb_w + pad)
        y = pad + row * (thumb_h + label_h + pad)
        with Image.open(file) as img:
            img = img.convert("RGB")
            img.thumbnail((thumb_w, thumb_h))
            sheet.paste(img, (x + (thumb_w - img.width) // 2, y + label_h))
        draw.rectangle([x, y, x + thumb_w, y + thumb_h + label_h], outline=(210, 210, 210))
        draw.text((x + 6, y + 3), f"P{idx + 1:02d}  {file.name}", fill=(60, 60, 60), font=font)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print(f"已生成联系表：{out}（{len(files)} 页，{cols} 列）")
    print("下一步：让视觉模型 read_image 这张图，按 judge.py prompt 的 5 个维度逐页打分")
    return 0


def cmd_prompt(args: argparse.Namespace) -> int:
    text = f"""# 视觉评审任务（{args.pages} 页）

你会看到一张联系表，每格是一页 PPT，左上角标了 `P01`、`P02`…

## 你要做的
逐页给出 5 个维度各 1~5 分，并且**必须给证据**。没有证据的分数不算数。

| 维度 | 5 分 | 3 分 | 1 分 |
| --- | --- | --- | --- |
| **视觉主角** | 一眼知道该看哪，主角明确 | 有主角但被平均 | 全是文字，眼球无处停 |
| **层级** | 标题/论点/解释三级分明 | 两级，混 | 一块字，分不清 |
| **呼吸与对齐** | 留白成块、边界对齐 | 边上还有点乱 | 塞满、元素各走各的 |
| **克制** | 颜色装饰都服务内容 | 有一两处多余 | 到处装饰，抢内容 |
| **信息价值** | 删任一图就缺信息 | 一半有信息 | 纯装饰，删了不损失 |

## 输出格式（严格 JSON，每页一条）
```json
{{"pages": [
  {{"page": "P01", "scores": {{"lead": 4, "hierarchy": 4, "breathing": 3, "restraint": 4, "value": 3}},
    "evidence": "封面：满版陶艺实拍做主角，书法标题压在左下暗区；但标题与副标题距离过近，层级略糊",
    "issues": ["标题与副标题间距过小", "页脚小字压在图上可读性弱"]}}
]}}
```

## 硬规则
- **不许说"整体不错""略显凌乱"这种没有坐标的话**：每句都要能指到"第几页、哪个位置"。
- 分数 ≤3 时，`issues` 至少一条，且必须写清改什么（加/删/移/放大）。
- 不要参考文件名、不要猜内容对错，**只看版面本身**。
"""
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"已写评审提示词：{out}")
    return 0


def deck_fingerprint(deck_arg: str) -> tuple[str, int]:
    """返回 (sha256, 页数)。deck 不存在就当空指纹（gate 会因此判"没看"）。"""
    path = Path(deck_arg)
    if not path.is_file():
        return "", 0
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    try:
        from pptx import Presentation  # noqa: PLC0415

        pages = len(Presentation(str(path)).slides)
    except Exception:  # noqa: BLE001 - 非 pptx 或依赖缺失
        pages = 0
    return sha, pages


def cmd_record(args: argparse.Namespace) -> int:
    scores = [int(x) for x in args.scores.split(",") if x.strip()]
    if len(scores) != 5 or any(s < 1 or s > 5 for s in scores):
        raise JudgeError("--scores 需要 5 个 1~5 的整数，例如 4,3,4,2,4")
    sha, pages = deck_fingerprint(args.deck)
    if not sha:
        print(f"  ⚠ 找不到 {args.deck}：这条记录没有绑定指纹，gate 时会被判「不是这一版」", file=sys.stderr)
    entry = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "deck": args.deck,
        "deck_sha256": sha,
        "deck_pages": pages,
        "page": args.page,
        "scores": dict(zip(DIM_KEYS, scores)),
        "mean": round(sum(scores) / 5, 2),
        "evidence": args.evidence,
        "issues": [x.strip() for x in args.issues.split("|") if x.strip()] if args.issues else [],
        "reviewer": args.reviewer,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    total = sum(1 for _ in out.open(encoding="utf-8"))
    flag = "✗ 需重做" if entry["mean"] < 3 else ("△ 需修" if entry["mean"] < 4 else "✓ 可交付")
    print(f"已记录 {args.deck} {args.page}：均分 {entry['mean']} {flag}")
    if entry["mean"] < 3 and not entry["issues"]:
        print("  ⚠ 低于 3 分却没写 issues —— 这种记录没法用来返工，也没法训模型")
    print(f"  标签库 {out} 共 {total} 条")
    return 0


def cmd_gate(args: argparse.Namespace) -> int:
    """视觉门禁：没评审 / 评审不是这一版 = exit 3（不算通过）；均分低或有页 <3 = exit 2。

    **记录必须绑定成稿指纹**（2026-11-25 补）。起因：一次交付里 `vision_labels.jsonl`
    是脚本写死的 21 页分数、时间戳比成稿还早 3 分钟，却当作"已过视觉评审"交出去，
    而那本稿子的照片叠成一团、压住标题、出血到画布外。记录与成稿不是同一版，
    分数再高也没有意义 —— 所以现在按 sha256 认版：指纹不符/缺指纹 → exit 3。
    """
    path = Path(args.labels)
    if not path.is_file():
        print("✗ 还没有视觉评审记录：先跑 sheet + 让视觉模型看图 + record", file=sys.stderr)
        return 3
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    target = Path(args.deck).name
    rows = [r for r in rows if Path(r["deck"]).name == target]
    if not rows:
        print(f"✗ {target} 没有视觉评审记录（其它稿的记录不算）", file=sys.stderr)
        return 3

    sha, pages = deck_fingerprint(args.deck)
    if not sha:
        print(f"✗ 找不到成稿 {args.deck}，无法核对视觉记录是哪一版", file=sys.stderr)
        return 3
    unbound = [r for r in rows if not str(r.get("deck_sha256") or "").strip()]
    stale = [r for r in rows if r.get("deck_sha256") and r["deck_sha256"] != sha]
    if unbound or stale:
        print("✗ 视觉记录不是针对这一版成稿（不算通过）：", file=sys.stderr)
        if unbound:
            print(f"  · {len(unbound)} 条记录没有 deck_sha256 指纹（多半是手写/旧版）", file=sys.stderr)
        if stale:
            print(f"  · {len(stale)} 条记录的指纹与当前成稿不符（成稿改过了）", file=sys.stderr)
        print("  → 重新看图并用 `judge.py record` 逐页记录（它会自动写入当前成稿的指纹）",
              file=sys.stderr)
        return 3
    pages_seen = {str(r.get("page")).lstrip("Pp").zfill(2) for r in rows}
    if pages and len(pages_seen) < pages:
        print(f"✗ 只评了 {len(pages_seen)}/{pages} 页：没评完不算通过", file=sys.stderr)
        return 3

    mean = round(sum(r["mean"] for r in rows) / len(rows), 2)
    lows = [r for r in rows if r["mean"] < 3]
    if mean < args.threshold or lows:
        print(f"视觉评审未通过：均分 {mean} < {args.threshold}" if mean < args.threshold
              else f"视觉评审未通过：有 {len(lows)} 页低于 3 分", file=sys.stderr)
        # 格式对齐返工单解析：  · 提示 [第03页] VISION：…
        for row in sorted(rows, key=lambda r: r["mean"])[:6]:
            page_no = str(row["page"]).lstrip("Pp").zfill(2)
            issues = "；".join(row["issues"][:2]) or "无 issues（无法返工）"
            print(f"  · 提示 [第{page_no}页] VISION：均分 {row['mean']}，{issues}", file=sys.stderr)
        return 2
    print(f"视觉评审通过：{len(rows)} 页（指纹 {sha[:12]}），均分 {mean}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    path = Path(args.labels)
    if not path.is_file():
        raise JudgeError(f"没有评审记录：{path}")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if args.deck:
        rows = [r for r in rows if r["deck"] == args.deck]
    if not rows:
        raise JudgeError("没有匹配的记录")
    by_deck: dict[str, list[dict]] = {}
    for row in rows:
        by_deck.setdefault(row["deck"], []).append(row)

    print(f"共 {len(rows)} 页评审，{len(by_deck)} 本稿\n")
    for deck, items in by_deck.items():
        means = [i["mean"] for i in items]
        deck_mean = round(sum(means) / len(means), 2)
        worst = sorted(items, key=lambda i: i["mean"])[:3]
        verdict = "可交付" if deck_mean >= 4 else ("需修" if deck_mean >= 3 else "打回重做")
        print(f"{Path(deck).name}　{len(items)} 页　均分 {deck_mean} → {verdict}")
        for item in worst:
            issues = "；".join(item["issues"][:2]) or "（无 issues，无法返工）"
            print(f"   最弱 {item['page']}（{item['mean']}）：{issues}")
        print()
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="视觉模型评审：拼图、给提示词、记结果、汇总")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sheet", help="拼联系表")
    p.add_argument("dir")
    p.add_argument("-o", "--out", default="sheet.png")
    p.add_argument("--cols", type=int, default=4)
    p.add_argument("--width", type=int, default=1600)
    p.add_argument("--pattern", default="*.png")
    p.set_defaults(func=cmd_sheet)

    p = sub.add_parser("prompt", help="写评审提示词")
    p.add_argument("-o", "--out", default="judge_prompt.md")
    p.add_argument("--pages", type=int, default=16)
    p.set_defaults(func=cmd_prompt)

    p = sub.add_parser("record", help="记录一页的评审结果")
    p.add_argument("--deck", required=True)
    p.add_argument("--page", required=True)
    p.add_argument("--scores", required=True, help="5 个 1~5：主角,层级,呼吸,克制,价值")
    p.add_argument("--evidence", default="")
    p.add_argument("--issues", default="", help="多条用 | 分隔")
    p.add_argument("--reviewer", default="vision-model")
    p.add_argument("-o", "--out", default=str(LABELS))
    p.set_defaults(func=cmd_record)

    p = sub.add_parser("gate", help="视觉门禁（没评审=exit 3，不过=exit 2）")
    p.add_argument("--deck", required=True)
    p.add_argument("--labels", default=str(LABELS))
    p.add_argument("--threshold", type=float, default=4.0)
    p.set_defaults(func=cmd_gate)

    p = sub.add_parser("report", help="汇总评审结果")
    p.add_argument("--labels", default=str(LABELS))
    p.add_argument("--deck")
    p.set_defaults(func=cmd_report)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except JudgeError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
