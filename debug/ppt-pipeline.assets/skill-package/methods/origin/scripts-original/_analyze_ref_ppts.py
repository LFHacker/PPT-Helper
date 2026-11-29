# -*- coding: utf-8 -*-
"""
_analyze_ref_ppts.py —— 一次性分析脚本：解析桌面参考 PPT 的视觉风格并导出页面预览

说明：
    仅用于「什么是高级 PPT」的风格调研，非业务逻辑。
    流程：parse_pptx -> extract_visual_dna 提取量化风格指标；
          export_pages_to_png 导出每页 PNG 供视觉比对。
    可被安全删除，不影响项目任何模块。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.parser.parser import parse_pptx  # noqa: E402
from src.parser.visual_dna import extract_visual_dna  # noqa: E402
from src.skill_generator.pptx_render import export_pages_to_png  # noqa: E402

# 桌面参考 PPT 目录与输出目录
SRC_DIR = Path(r"（桌面）\ppt")
OUT_PREVIEW = ROOT / "_ref_preview"
REPORT = ROOT / "_ref_style_report.txt"


def _fmt_grad(grad: dict) -> str:
    """格式化渐变样式：色标序列 + 角度 + 复用次数。"""
    colors = "->".join(grad.get("colors", []))
    return f"[{colors}] {grad.get('angle')}deg x{grad.get('count')}"


def main() -> None:
    """主流程：逐个解析 + 导出预览，汇总报告。"""
    lines: list = []
    files = sorted(SRC_DIR.glob("*.pptx"))
    # 1. 解析视觉 DNA
    for f in files:
        lines.append(f"==== {f.name} ====")
        try:
            bp = parse_pptx(str(f))
            dna = extract_visual_dna(bp)
            lines.append(f"  页数: {dna.slide_count}")
            lines.append(f"  主色板: {[c['color'] for c in dna.dominant_colors]}")
            lines.append(f"  渐变: {[_fmt_grad(g) for g in dna.gradients]}")
            lines.append(f"  阴影占比: {dna.shadow_ratio:.2f} (例: {dna.shadow_examples[:3]})")
            lines.append(f"  字体: {dna.fonts}")
            lines.append(f"  字号梯度: {dna.font_size_scale}")
            lines.append(f"  加粗占比: {dna.bold_ratio:.2f}")
            lines.append(f"  平均文字/页: {dna.avg_chars_per_slide:.0f}, 单页最多: {dna.max_chars_per_slide}")
            lines.append(f"  平均元素/页: {dna.avg_elements_per_slide:.1f}")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"  解析失败: {exc}")
        lines.append("")
    # 2. 导出逐页 PNG 预览
    for f in files:
        out = OUT_PREVIEW / f.stem
        try:
            pages = export_pages_to_png(str(f), str(out))
            lines.append(f"[PNG] {f.name}: {len(pages)} 张 -> {out}")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"[PNG] {f.name} 导出失败: {exc}")

    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
