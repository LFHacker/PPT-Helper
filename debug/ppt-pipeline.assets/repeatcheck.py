#!/usr/bin/env python3
"""repeatcheck —— 查"图形/版式复用率过高"（AI 最爱干的事）。

诊断口径：把每页的**几何指纹**（元素类型 + 归一化位置/尺寸，0.05 网格）算出来，
Jaccard ≥0.85 视为"同构"；再看最大的同构簇占了多少内容页。

为什么不用"元素数相同"判断：
    同一个模板换字后元素数完全一样，但指纹也几乎一样——两者要一起看。
    反过来，两个真正不同的版式元素数偶然相同，指纹会差很多。

判据（标定自标杆 B / v3 / work7 班会稿）：
    RC-01 error：最大同构簇 ≥3 页，且占内容页 ≥35%（一页版反复用）
    RC-02 error：全篇最大同构簇 ≥ 页数一半（整本复制粘贴）
    RC-03 提示：同一张图出现在 >3 页
    RC-04 提示：内容页里"元素数完全相同"的 ≥4 页（疑似同模板换字）

用法：
    python repeatcheck.py check <deck.pptx>
    python repeatcheck.py stats <deck.pptx>     # 打印每页指纹与簇
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import sys
from collections import Counter
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

HERE = Path(__file__).resolve().parent

# 标定值（见 tests/test_repeatcheck.py）
CLUSTER_MIN = 3          # 多大的簇才算"复用"
CONTENT_SHARE = 0.35     # 占内容页比例上限
HALF_PAGES = 0.5         # 整本复制的比例
IMAGE_REUSE = 3          # 同一张图最多出现在几页
SAME_SIZE_COUNT = 4      # 元素数完全相同的内容页上限
SIM_THRESHOLD = 0.85     # 指纹相似度门槛（Jaccard）


class RepeatError(RuntimeError):
    """可预期失败"""


def fill_type(shape) -> str:
    try:
        return str(shape.fill.type).split(".")[-1].upper() if shape.fill.type is not None else "NONE"
    except Exception:  # noqa: BLE001
        return "NONE"


def kind_of(shape) -> str:
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE or fill_type(shape) == "PICTURE":
        return "pic"
    if shape.shape_type == MSO_SHAPE_TYPE.TABLE:
        return "tbl"
    if shape.has_text_frame and shape.text_frame.text.strip():
        return "txt"
    if shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE:
        return "shp"
    return "oth"


def _roles(deck: Path, count: int) -> list[str]:
    """借 layoutkit 判页型（判断失败就按位置兜底）。"""
    path = HERE.parent / "layoutkit" / "layoutkit.py"
    if path.is_file():
        try:
            spec = importlib.util.spec_from_file_location("layoutkit", path)
            module = importlib.util.module_from_spec(spec)
            sys.modules["layoutkit"] = module
            spec.loader.exec_module(module)  # type: ignore[union-attr]
            roles = [r["role"] for r in module.extract(deck)["recipes"]]
            if len(roles) == count:
                return roles
        except Exception:  # noqa: BLE001
            pass
    return ["cover" if i == 0 else ("ending" if i == count - 1 else "content") for i in range(count)]


def scan(deck: Path) -> list[dict]:
    prs = Presentation(str(deck))
    W, H = prs.slide_width, prs.slide_height
    roles = _roles(deck, len(prs.slides))
    pages = []
    for idx, slide in enumerate(prs.slides):
        grid = 0.05
        items = set()
        texts = 0
        pics = []
        for shape in slide.shapes:
            area = ((shape.width or 0) * (shape.height or 0)) / (W * H)
            if area < 0.015:
                continue
            x = round((shape.left or 0) / W / grid) * grid
            y = round((shape.top or 0) / H / grid) * grid
            w = round((shape.width or 0) / W / grid) * grid
            h = round((shape.height or 0) / H / grid) * grid
            items.add((kind_of(shape), round(x, 2), round(y, 2), round(w, 2), round(h, 2)))
            if shape.has_text_frame:
                texts += len(shape.text_frame.text.strip())
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    pics.append(hashlib.md5(shape.image.blob).hexdigest())
                except Exception:  # noqa: BLE001
                    pass
        pages.append({"page": idx + 1, "role": roles[idx], "fingerprint": items,
                      "elements": len(items), "chars": texts, "images": pics})
    return pages


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def clusters(pages: list[dict], threshold: float = SIM_THRESHOLD) -> list[list[int]]:
    """贪心聚类：与簇内任一页相似度 ≥ 阈值就并入。"""
    groups: list[list[int]] = []
    for i, page in enumerate(pages):
        placed = False
        for group in groups:
            if any(jaccard(page["fingerprint"], pages[j]["fingerprint"]) >= threshold for j in group):
                group.append(i)
                placed = True
                break
        if not placed:
            groups.append([i])
    return sorted(groups, key=len, reverse=True)


def check(deck: Path) -> list[dict]:
    pages = scan(deck)
    if not pages:
        raise RepeatError("PPTX 里没有页面")
    groups = clusters(pages)
    contents = [p for p in pages if p["role"] == "content"]
    findings: list[dict] = []

    biggest = groups[0] if groups else []
    if len(biggest) >= CLUSTER_MIN:
        pages_in = [pages[i]["page"] for i in biggest]
        content_share = len([i for i in biggest if pages[i]["role"] == "content"]) / max(1, len(contents))
        if content_share >= CONTENT_SHARE:
            findings.append({
                "code": "RC-01", "level": "error", "page": pages_in[0],
                "message": f"同构页 {len(biggest)} 页（第 {'、'.join(map(str, pages_in))} 页），"
                           f"占内容页 {content_share:.0%}——同一套版在反复用",
                "fix": "换版式：这几页至少改一半的构图（分区、主视觉位置、元素组合），不是只换文字"})
        if len(biggest) / len(pages) >= HALF_PAGES:
            findings.append({
                "code": "RC-02", "level": "error", "page": pages_in[0],
                "message": f"整本 {len(biggest)}/{len(pages)} 页是同一版（{len(biggest) / len(pages):.0%}）",
                "fix": "每 3~4 页至少换一种结构，别拿一个模板铺满全场"})

    image_pages: dict[str, list[int]] = {}
    for page in pages:
        for digest in page["images"]:
            image_pages.setdefault(digest, []).append(page["page"])
    for digest, used in sorted(image_pages.items(), key=lambda kv: -len(kv[1])):
        unique = sorted(set(used))
        if len(unique) > IMAGE_REUSE:
            findings.append({
                "code": "RC-03", "level": "warn", "page": unique[0],
                "message": f"同一张图用在 {len(unique)} 页（第 {'、'.join(map(str, unique))} 页）",
                "fix": "换图或换裁切；同一张图最多用 2 页"})

    size_counter = Counter(p["elements"] for p in contents if p["elements"] > 0)
    for size, count in size_counter.most_common(1):
        if count >= SAME_SIZE_COUNT and count / max(1, len(contents)) >= 0.5:
            findings.append({
                "code": "RC-04", "level": "warn", "page": 0,
                "message": f"内容页里有 {count} 页元素数完全相同（都是 {size} 个）——疑似同模板换字",
                "fix": "让页型跟着内容关系走（对比/流程/时间轴/表格），不要所有页都同一套"})
    return findings


def cmd_check(args: argparse.Namespace) -> int:
    deck = Path(args.deck)
    if not deck.is_file():
        raise RepeatError(f"找不到文件：{deck}")
    pages = scan(deck)
    groups = clusters(pages)
    findings = check(deck)
    biggest = groups[0] if groups else []
    print(f"{deck.name}　{len(pages)} 页　最大同构簇 {len(biggest)} 页"
          f"（第 {'、'.join(str(pages[i]['page']) for i in biggest)} 页）"
          f"　同构门槛 Jaccard≥{SIM_THRESHOLD}")
    for f in sorted(findings, key=lambda x: (x["level"] != "error", x["page"])):
        mark = "✗" if f["level"] == "error" else "·"
        where = f"[第{f['page']:02d}页] " if f["page"] else ""
        print(f"  {mark} {where}{f['code']}：{f['message']}")
        print(f"      → {f['fix']}")
    errors = sum(1 for f in findings if f["level"] == "error")
    print(f"共 {len(findings)} 条（error {errors} / 提示 {len(findings) - errors}）")
    return 2 if errors else 0


def cmd_stats(args: argparse.Namespace) -> int:
    pages = scan(Path(args.deck))
    groups = clusters(pages)
    cluster_of = {}
    for gi, group in enumerate(groups, 1):
        for i in group:
            cluster_of[i] = gi
    for i, page in enumerate(pages):
        print(f"  P{page['page']:02d} {page['role']:<8} 元素{page['elements']:>2} 字{page['chars']:>4} "
              f"图{len(page['images'])} 簇#{cluster_of.get(i, 0)}")
    print(f"共 {len(groups)} 个簇；最大 {len(groups[0]) if groups else 0} 页")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    parser = argparse.ArgumentParser(description="查图形/版式复用率")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check")
    p.add_argument("deck")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("stats")
    p.add_argument("deck")
    p.set_defaults(func=cmd_stats)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except RepeatError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
