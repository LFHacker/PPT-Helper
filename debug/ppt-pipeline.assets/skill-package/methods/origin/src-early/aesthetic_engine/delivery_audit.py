"""已交付 PPT 的视觉验收：渲染、硬性门禁与可返工的审阅报告。"""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from ..skill_generator.design_principles import (
    MAX_CHARS_PER_PARAGRAPH, MAX_COLORS, MAX_FONT_LEVELS, MAX_LINES_PER_PAGE,
)
from ..skill_generator.pptx_render import export_pages_to_png
from ..vision_critic.client import VisionClient
from ..vision_critic.config import is_configured, load_config


# 这不是“审美分数”。它们只拦截已经有客观证据的交付级失败。
MIN_NORMAL_CONTRAST = 3.0
MIN_LARGE_CONTRAST = 2.5
SPARSE_FOREGROUND_RATIO = 0.13
GRID_COLUMNS = 12
GRID_ROWS = 7


def _content_rules_md() -> List[str]:
    """
    返回「内容优先」组织规则的 Markdown 条目（交付报告与返工提示词共用）。

    说明：
        规则数值取自 `skill_generator.design_principles`（唯一数据源），
        与生成的 SKILL.md、`validate.py` 完全同源——避免门禁用一套阈值、
        Skill 里写另一套，造成"自检通过但门禁不过"的互相打架。

    返回值：
        List[str]: Markdown 列表项行。
    """
    return [
        f"- 一页只说一件事：单页正文不超过 {MAX_LINES_PER_PAGE} 行，"
        "多余内容拆到下一页；",
        f"- 字少图多：单段不超过 {MAX_CHARS_PER_PARAGRAPH} 字，"
        "结论放最显眼处、数据在旁做支撑；",
        f"- 层级克制：字号层级不超过 {MAX_FONT_LEVELS} 级、"
        f"配色不超过 {MAX_COLORS} 种（主色 + 辅助色 + 强调色）；",
        "- 配图宁缺勿滥：不为了有图而放图，没有合适的图就留白；",
    ]


@dataclass(frozen=True)
class Finding:
    """一项有明确页面证据的视觉验收发现。"""

    code: str
    severity: str
    slide: int
    message: str
    action: str


def _rgb(value: Any) -> Optional[Tuple[int, int, int]]:
    """把 python-pptx 的 RGBColor 或整数序列安全转换为 RGB 三元组。"""
    if value is None:
        return None
    try:
        text = str(value)
        if len(text) == 6 and all(ch in "0123456789ABCDEFabcdef" for ch in text):
            return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except Exception:
        return None
    return None


def _relative_box(shape: Any, slide_w: float, slide_h: float) -> Tuple[float, float, float, float]:
    return (
        float(shape.left) / slide_w,
        float(shape.top) / slide_h,
        float(shape.width) / slide_w,
        float(shape.height) / slide_h,
    )


def _is_background_shape(shape: Any, slide_w: float, slide_h: float) -> bool:
    """忽略几乎铺满整页的背景，防止它掩盖空画布问题。"""
    x, y, w, h = _relative_box(shape, slide_w, slide_h)
    return x <= 0.03 and y <= 0.03 and w >= 0.94 and h >= 0.94


def _text_colors(shape: Any) -> Iterable[Tuple[Tuple[int, int, int], float, str]]:
    """从一个文字形状中取显式颜色；主题色/自动色不猜测，交给视觉模型。"""
    if not getattr(shape, "has_text_frame", False):
        return []
    found: List[Tuple[Tuple[int, int, int], float, str]] = []
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            color = _rgb(run.font.color.rgb)
            if color is not None:
                found.append((color, float(run.font.size.pt) if run.font.size else 18.0, run.text))
    return found


def _contrast_ratio(foreground: Tuple[int, int, int], background: Tuple[int, int, int]) -> float:
    def luminance(channel: int) -> float:
        s = channel / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    a = 0.2126 * luminance(foreground[0]) + 0.7152 * luminance(foreground[1]) + 0.0722 * luminance(foreground[2])
    b = 0.2126 * luminance(background[0]) + 0.7152 * luminance(background[1]) + 0.0722 * luminance(background[2])
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _sample_background(image: Image.Image, box: Tuple[float, float, float, float]) -> Tuple[int, int, int]:
    """从文本框外围采样背景色，避免把字形本身算进背景。"""
    w, h = image.size
    x, y, bw, bh = box
    left = max(0, min(w - 1, int(x * w)))
    top = max(0, min(h - 1, int(y * h)))
    right = max(left + 1, min(w, int((x + bw) * w)))
    bottom = max(top + 1, min(h, int((y + bh) * h)))
    inset_x = max(2, int((right - left) * 0.08))
    inset_y = max(2, int((bottom - top) * 0.12))
    points = [
        (left + inset_x, top + inset_y),
        (right - 1 - inset_x, top + inset_y),
        (left + inset_x, bottom - 1 - inset_y),
        (right - 1 - inset_x, bottom - 1 - inset_y),
    ]
    pixels = [image.getpixel((max(0, min(w - 1, px)), max(0, min(h - 1, py)))) for px, py in points]
    return tuple(int(median([pixel[i] for pixel in pixels])) for i in range(3))  # type: ignore[return-value]


def _average_hash(blob: bytes) -> Optional[str]:
    """计算图片的轻量感知哈希，用来找出重复或几乎重复的配图。"""
    try:
        with Image.open(__import__("io").BytesIO(blob)) as image:
            gray = image.convert("L").resize((16, 16), Image.Resampling.LANCZOS)
            pixels = list(gray.getdata())
    except Exception:
        return None
    threshold = sum(pixels) / len(pixels)
    return "".join("1" if pixel >= threshold else "0" for pixel in pixels)


def _hash_similarity(left: str, right: str) -> float:
    return 1.0 - sum(a != b for a, b in zip(left, right)) / max(len(left), 1)


def _foreground_ratio(slide: Any, slide_w: float, slide_h: float) -> float:
    """估算有意义对象的网格覆盖，背景色块不计作“内容”。"""
    grid = [[False for _ in range(GRID_COLUMNS)] for _ in range(GRID_ROWS)]
    for shape in slide.shapes:
        if _is_background_shape(shape, slide_w, slide_h):
            continue
        kind = int(shape.shape_type)
        if kind not in (int(MSO_SHAPE_TYPE.PICTURE), int(MSO_SHAPE_TYPE.TEXT_BOX), int(MSO_SHAPE_TYPE.AUTO_SHAPE)):
            continue
        x, y, w, h = _relative_box(shape, slide_w, slide_h)
        # 大的无文字色块通常只是分区或背景，不让它掩盖内容不足。
        if kind == int(MSO_SHAPE_TYPE.AUTO_SHAPE) and not getattr(shape, "has_text_frame", False) and w * h > 0.16:
            continue
        c0 = max(0, min(GRID_COLUMNS - 1, int(x * GRID_COLUMNS)))
        c1 = max(c0, min(GRID_COLUMNS - 1, math.ceil((x + w) * GRID_COLUMNS) - 1))
        r0 = max(0, min(GRID_ROWS - 1, int(y * GRID_ROWS)))
        r1 = max(r0, min(GRID_ROWS - 1, math.ceil((y + h) * GRID_ROWS) - 1))
        for row in range(r0, r1 + 1):
            for col in range(c0, c1 + 1):
                grid[row][col] = True
    return sum(sum(row) for row in grid) / (GRID_COLUMNS * GRID_ROWS)


def _collect_slide_findings(slide: Any, slide_number: int, image: Image.Image,
                            slide_w: float, slide_h: float) -> List[Finding]:
    findings: List[Finding] = []
    seen_text: set[Tuple[Tuple[int, int, int], Tuple[float, float, float, float]]] = set()
    for shape in slide.shapes:
        if not getattr(shape, "has_text_frame", False):
            continue
        box = _relative_box(shape, slide_w, slide_h)
        background = _sample_background(image, box)
        for color, size, text in _text_colors(shape):
            key = (color, box)
            if key in seen_text:
                continue
            seen_text.add(key)
            ratio = _contrast_ratio(color, background)
            threshold = MIN_LARGE_CONTRAST if size >= 28 else MIN_NORMAL_CONTRAST
            if ratio < threshold:
                findings.append(Finding(
                    code="LOW_TEXT_CONTRAST",
                    severity="high",
                    slide=slide_number,
                    message=f"文字“{text[:22]}”与其渲染背景对比度约 {ratio:.1f}:1，低于 {threshold:.1f}:1，缩略图中不可读。",
                    action="先改文字颜色或承载它的背景；不要以降低不透明度、加细线或加阴影代替对比度。",
                ))
                break
    density = _foreground_ratio(slide, slide_w, slide_h)
    if density < SPARSE_FOREGROUND_RATIO:
        findings.append(Finding(
            code="UNCOMPOSED_EMPTY_SPACE",
            severity="high" if density < 0.08 else "medium",
            slide=slide_number,
            message=f"前景对象网格覆盖仅约 {density:.0%}；这页没有足够的主构图支撑留白。",
            action="不要简单放大文字。补一个与论证相连的主视觉、证据组或关系结构，并重新安排视觉重心。",
        ))
    return findings


def _duplicate_image_findings(slides: Sequence[Any]) -> List[Finding]:
    images: List[Tuple[int, str]] = []
    for page_no, slide in enumerate(slides, start=1):
        for shape in slide.shapes:
            if int(shape.shape_type) != int(MSO_SHAPE_TYPE.PICTURE):
                continue
            digest = _average_hash(shape.image.blob)
            if digest:
                images.append((page_no, digest))
    findings: List[Finding] = []
    for i, (page_no, digest) in enumerate(images):
        for other_no, other_digest in images[i + 1:]:
            if page_no == other_no or _hash_similarity(digest, other_digest) < 0.98:
                continue
            findings.append(Finding(
                code="REPEATED_VISUAL_EVIDENCE",
                severity="medium",
                slide=other_no,
                message=f"与第 {page_no} 页使用了相同或几乎相同的图片，却未能从文件结构判断其是否承担新的讲解任务。",
                action="换成新的视觉证据；若必须复用，改为局部放大并增加明确的标注、引用或对照关系。",
            ))
    return findings


def _write_markdown(path: Path, deck: Path, findings: Sequence[Finding], rendered: Sequence[str], vision_state: str) -> None:
    high = [item for item in findings if item.severity == "high"]
    medium = [item for item in findings if item.severity == "medium"]
    verdict = "REJECT" if high else ("NEEDS_REWORK" if medium else "PASS")
    lines = [
        "# PPT 交付视觉门禁",
        "",
        f"- 文件：`{deck}`",
        f"- 已渲染页面：{len(rendered)}",
        f"- 视觉模型：{vision_state}",
        f"- 结论：**{verdict}**",
        "",
        "## 判定规则",
        "",
        "出现任何高严重度问题即拒绝交付；中严重度问题要求返工后再审。此报告不以机械美学分数代替设计判断。",
        "",
        "## 内容优先自检（组织规则，返工时一并核对）",
        "",
        "视觉合格不等于可以交付：先内容、后美化。返工与再审时同时核对下列规则"
        "（数值与 SKILL.md、`validate.py` 同源）：",
        "",
        *_content_rules_md(),
        "",
        "## 问题清单",
        "",
    ]
    if not findings:
        lines.append("未发现本地门禁能够确认的失败项；仍建议在缩略图视图人工审阅作者感与叙事节奏。")
    else:
        for item in findings:
            lines.extend([
                f"### 第 {item.slide} 页 · {item.code} · {item.severity}",
                "",
                item.message,
                "",
                f"返工：{item.action}",
                "",
            ])
    path.write_text("\n".join(lines), encoding="utf-8")


def _write_rework_prompt(path: Path, findings: Sequence[Finding]) -> None:
    if not findings:
        body = "本次未发现可确认的硬性失败项。请仍按参考作品做缩略图审阅，确认不是模板化页面。"
    else:
        grouped: Dict[int, List[Finding]] = defaultdict(list)
        for item in findings:
            grouped[item.slide].append(item)
        pages = []
        for slide, items in sorted(grouped.items()):
            actions = "；".join(item.action for item in items)
            pages.append(f"- 第 {slide} 页：{actions}")
        body = "\n".join([
            "请只重做下列页面，不要通过统一加阴影、统一换颜色或增加无意义图标来掩盖问题。",
            "每页重做后先渲染缩略图：标题必须可读；图片必须参与论证；留白必须围绕明确主构图。",
            *pages,
            "完成后把新的 PPTX 交回审阅器；在报告为 PASS 前，不要命名为“最终版”或“交付版”。",
        ])
    # 返工不只修视觉：同时按"内容优先"原则重排页面组织（数值与 SKILL.md 同源）
    body = "\n".join([
        body,
        "",
        "## 返工时一并核对的内容组织规则（先内容，后美化）",
        "",
        *_content_rules_md(),
        "",
        "顺序提示：先把内容框架与每页的**一个**核心观点定清楚，再调整视觉；"
        "不要用样式手段掩盖内容过载。",
    ])
    path.write_text(body + "\n", encoding="utf-8")


def _vision_findings(rendered: Sequence[str]) -> Tuple[List[Finding], str]:
    """由独立视觉模型审核缩略图；未配置时明确降级而非伪造结论。"""
    config = load_config()
    if not is_configured(config):
        return [], "not_configured"
    client = VisionClient(config["base_url"], config.get("api_key", ""), config["model"])
    system = (
        "你是独立的演示设计总监，负责决定成品能否交付。只报告截图中真实可见的问题，"
        "不复述文字，也不因页面简洁而自动扣分。重点检查：标题/正文可读性、无意义空白、"
        "通用模板布局、图片是否只是附件、构图重心、材料一致性与明显重复。"
        "只返回 JSON：{\"findings\":[{\"severity\":\"high|medium|low\",\"message\":\"...\",\"action\":\"...\"}]}。"
        "high 表示该页不可交付；若没有真实问题就返回空数组。"
    )
    findings: List[Finding] = []
    failures: List[int] = []
    for page_no, page in enumerate(rendered, start=1):
        try:
            data = client.chat_vision_json(system, f"这是第 {page_no} 页。请做独立视觉验收。", page)
        except Exception:
            failures.append(page_no)
            continue
        raw = data.get("findings", []) if isinstance(data, dict) else []
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict) or not str(item.get("message", "")).strip():
                continue
            severity = str(item.get("severity", "medium")).lower()
            if severity not in {"high", "medium", "low"}:
                severity = "medium"
            findings.append(Finding(
                code="VISION_ART_DIRECTION",
                severity=severity,
                slide=page_no,
                message=str(item["message"]).strip(),
                action=str(item.get("action", "重做本页主构图后重新渲染审阅。")).strip(),
            ))
    state = "used" if not failures else f"partial_failure:{','.join(map(str, failures))}"
    return findings, state


def audit_delivery_pptx(pptx_path: str, output_dir: Optional[str] = None,
                        use_vision: bool = True) -> Dict[str, Any]:
    """渲染一份外部交回的 PPT，并输出可执行的交付门禁报告。

    该函数只写入审阅产物，不改动用户交回的 PPTX。视觉模型未配置时，仍会
    执行文字对比度、前景覆盖与重复图片检查；不会伪造“AI 已看图”的结论。
    """
    deck = Path(pptx_path).expanduser().resolve()
    if not deck.is_file():
        raise FileNotFoundError(f"PPTX 不存在：{deck}")
    root = Path(output_dir).resolve() if output_dir else Path.cwd() / "aesthetic_audits" / deck.stem
    pages_dir = root / "pages"
    root.mkdir(parents=True, exist_ok=True)
    rendered = export_pages_to_png(str(deck), str(pages_dir))
    presentation = Presentation(str(deck))
    if len(rendered) != len(presentation.slides):
        raise RuntimeError(f"渲染页数 {len(rendered)} 与 PPT 页数 {len(presentation.slides)} 不一致")
    findings: List[Finding] = []
    images = [Image.open(page).convert("RGB") for page in rendered]
    try:
        for index, slide in enumerate(presentation.slides):
            findings.extend(_collect_slide_findings(
                slide, index + 1, images[index], float(presentation.slide_width), float(presentation.slide_height)))
    finally:
        for image in images:
            image.close()
    findings.extend(_duplicate_image_findings(presentation.slides))
    vision_findings, vision_state = _vision_findings(rendered) if use_vision else ([], "disabled")
    findings.extend(vision_findings)
    findings.sort(key=lambda item: (item.slide, {"high": 0, "medium": 1, "low": 2}[item.severity], item.code))
    high_count = sum(item.severity == "high" for item in findings)
    medium_count = sum(item.severity == "medium" for item in findings)
    verdict = "REJECT" if high_count else ("NEEDS_REWORK" if medium_count else "PASS")
    report_json = root / "report.json"
    report_md = root / "delivery_gate.md"
    rework_prompt = root / "rework_prompt.md"
    report_json.write_text(json.dumps({
        "deck": str(deck), "slide_count": len(presentation.slides), "rendered_pages": rendered,
        "verdict": verdict, "high_count": high_count, "medium_count": medium_count,
        "findings": [asdict(item) for item in findings], "vision_model": vision_state,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    vision_label = {"used": "已启用独立视觉模型"}.get(vision_state, "未配置；本报告只使用本地可验证门禁")
    if vision_state.startswith("partial_failure"):
        vision_label = f"部分视觉模型页面失败（{vision_state}）；其余使用本地可验证门禁"
    if vision_state == "disabled":
        vision_label = "用户关闭视觉模型；本报告只使用本地可验证门禁"
    _write_markdown(report_md, deck, findings, rendered, vision_label)
    _write_rework_prompt(rework_prompt, findings)
    return {
        "deck": str(deck), "output_dir": str(root), "pages": rendered, "slide_count": len(presentation.slides),
        "verdict": verdict, "high_count": high_count, "medium_count": medium_count,
        "findings": [asdict(item) for item in findings], "vision_model": vision_state, "report_json": str(report_json),
        "report_md": str(report_md), "rework_prompt": str(rework_prompt),
    }


__all__ = ["audit_delivery_pptx", "Finding"]
