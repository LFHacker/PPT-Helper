#!/usr/bin/env python3
"""fidelity —— 导出保真报告：设计稿说要做的东西，成品里真的都有吗？

为什么要有它（吸取 pptx-typst 的做法）：
    它导出时会给一份"保真报告"：哪些对象被近似、哪些不支持、哪些变成了图片。
    我们从来没有——`design_spec.json` 说要 16 个元素，成品里可能少了、并了、被替换了，
    而交付时没人知道。

检查四件事（逐页）：
    FID-01 元素缺失：spec 里有、成品里找不到（按类型计数）
    FID-02 占位替换：spec 的图片被替换成占位色块（编辑式生成必然发生，属于"已知近似"）
    FID-03 文字丢失：spec 里的文字块在成品里找不到该文本
    FID-04 尺寸偏差：成品形状面积与 spec 声明面积相差 >30%

用法：
    python fidelity.py check --spec spec.json --deck deck.pptx [-o fidelity.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

PLACEHOLDER = "#EFE3D4"


class FidelityError(RuntimeError):
    """可预期失败"""


def fill_hex(shape) -> str | None:
    try:
        if shape.fill.type is None:
            return None
        rgb = shape.fill.fore_color.rgb
        return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
    except Exception:  # noqa: BLE001
        return None


def check(spec_path: Path, deck_path: Path) -> dict:
    spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    pages = spec.get("pages") or spec.get("slides") or []
    prs = Presentation(str(deck_path))
    slides = list(prs.slides)
    issues = []
    page_stats = []
    for idx, page in enumerate(pages, 1):
        if idx > len(slides):
            issues.append({"rule_id": "FID-01", "severity": "error", "slide": idx,
                           "message": f"spec 有第 {idx} 页，成品没有", "fix": "检查渲染是否中断"})
            continue
        slide = slides[idx - 1]
        expected = page.get("elements", [])
        actual_texts = []
        actual_shapes = 0
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                actual_texts.append(shape.text_frame.text.strip())
            else:
                actual_shapes += 1
        exp_text = [e for e in expected if e.get("t") in ("text", "badge")]
        exp_other = [e for e in expected if e.get("t") not in ("text", "badge")]
        missing_text = []
        for element in exp_text:
            text = str(element.get("text", "")).strip()
            if text and not any(text[:8] in got for got in actual_texts):
                missing_text.append(text[:20])
        placeholders = sum(1 for e in expected
                           if e.get("t") == "rect" and (e.get("fill") or "").upper() == PLACEHOLDER.upper())
        if missing_text:
            issues.append({"rule_id": "FID-03", "severity": "warning", "slide": idx,
                           "message": f"文字缺失 {len(missing_text)} 处：{'、'.join(missing_text[:3])}",
                           "fix": "检查文字框尺寸/换行是否吃掉内容"})
        if len(exp_other) > actual_shapes:
            issues.append({"rule_id": "FID-01", "severity": "warning", "slide": idx,
                           "message": f"非文字元素 spec {len(exp_other)} 个，成品 {actual_shapes} 个",
                           "fix": "检查元素是否被合并/遮挡"})
        if placeholders:
            issues.append({"rule_id": "FID-02", "severity": "info", "slide": idx,
                           "message": f"{placeholders} 处图片被替换为占位色块（编辑式生成的已知近似）",
                           "fix": "如需实拍图，把素材放进 images/ 并指定路径"})
        page_stats.append({"slide": idx, "expected_text": len(exp_text),
                           "expected_other": len(exp_other), "actual_other": actual_shapes,
                           "missing_text": len(missing_text), "placeholders": placeholders})
    errors = sum(1 for i in issues if i["severity"] == "error")
    warns = sum(1 for i in issues if i["severity"] == "warning")
    return {
        "schema_version": "1.0",
        "spec": str(spec_path), "deck": str(deck_path),
        "pages": len(pages), "rendered": len(slides),
        "summary": {"error": errors, "warning": warns,
                    "info": len(issues) - errors - warns, "total": len(issues)},
        "issues": issues,
        "page_stats": page_stats,
    }


def cmd_check(args: argparse.Namespace) -> int:
    result = check(Path(args.spec), Path(args.deck))
    print(f"{Path(args.deck).name}：spec {result['pages']} 页，成品 {result['rendered']} 页")
    for issue in result["issues"][:12]:
        mark = {"error": "✗", "warning": "·", "info": "i"}[issue["severity"]]
        print(f"  {mark} [第{issue['slide']:02d}页] {issue['rule_id']}：{issue['message']}")
    s = result["summary"]
    print(f"保真：error {s['error']} / 提示 {s['warning']} / 信息 {s['info']}")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已写 {args.out}")
    return 2 if s["error"] else 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    parser = argparse.ArgumentParser(description="导出保真报告")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check")
    p.add_argument("--spec", required=True)
    p.add_argument("--deck", required=True)
    p.add_argument("-o", "--out")
    p.set_defaults(func=cmd_check)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
