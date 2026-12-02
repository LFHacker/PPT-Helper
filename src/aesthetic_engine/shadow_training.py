"""无外部 Agent 的影子训练器：设计配方 -> 测试 PPT -> 门禁 -> 候选 Skill 晋升。"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import time
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

from .delivery_audit import audit_delivery_pptx


WIDE_WIDTH = Inches(13.333333)
WIDE_HEIGHT = Inches(7.5)
PALE = "F5EFE3"
INK = "181313"
WINE = "5A1320"
GOLD = "D5B56E"
NAVY = "17293E"
WHITE = "FFF9EE"

# 训练产物根目录默认名（相对当前工作目录）。
# 唯一数据源：main.py 模式四与 run_continuous_training.py 的 --output 默认值
# 都取这个常量，避免三处各写一遍字符串导致产物散落到不同目录。
DEFAULT_TRAINING_OUTPUT_DIR: str = "shadow_training"


@dataclass(frozen=True)
class TrainingCase:
    """一个固定的内容测试场景，不依赖语言模型写文案。"""

    key: str
    title: str
    subtitle: str
    topic: str
    chapters: Sequence[str]
    prompts: Sequence[str]
    asset_keywords: Sequence[str]


DEFAULT_CASES: Sequence[TrainingCase] = (
    TrainingCase(
        key="philosophy", title="西方哲学史导论", subtitle="走进智慧之门", topic="人物与思想史",
        chapters=("追问的起点", "古希腊的理性", "中世纪的信仰", "近代的主体"),
        prompts=("什么是哲学？", "理性如何论证？", "知识从哪里来？", "如何回到原著？"),
        asset_keywords=("自然学", "斯宾诺莎"),
    ),
    TrainingCase(
        key="justice", title="公正司法", subtitle="在规则与事实之间作出判断", topic="公共法治教育",
        chapters=("问题进入法庭", "证据与程序", "权利与责任", "回到公共生活"),
        prompts=("事实如何确认？", "程序为何重要？", "权利如何保障？", "判断如何成立？"),
        asset_keywords=("公正司法",),
    ),
    TrainingCase(
        key="craft", title="工匠精神与青春成长", subtitle="把理想落在具体行动中", topic="劳动与成长教育",
        chapters=("看见真实工作", "理解专业标准", "形成行动选择", "把价值落地"),
        prompts=("什么值得打磨？", "标准从哪里来？", "如何面对困难？", "今天怎样开始？"),
        asset_keywords=("工匠",),
    ),
)


def _discover_training_cases(groups: Mapping[str, Sequence[Path]]) -> List[TrainingCase]:
    """把语料库自身的作品名变成回归测试集，避免训练器绑定固定学科。"""
    cases: List[TrainingCase] = []
    for index, (name, assets) in enumerate(sorted(groups.items()), start=1):
        if len(assets) < 10:
            continue
        cases.append(TrainingCase(
            key=f"corpus_{index:02d}_{_safe_name(name)[:28]}",
            title=name,
            subtitle="从参考作品中回归美术语言",
            topic="设计师参考作品 · 自动回归测试",
            chapters=("建立视觉主张", "组织证据关系", "调整节奏层次", "回到主题判断"),
            prompts=("主视觉承载了什么？", "证据如何彼此关联？", "节奏怎样形成？", "怎样完成视觉收束？"),
            asset_keywords=(name,),
        ))
    if not cases:
        raise RuntimeError("没有任何单份参考 PPT 含至少 10 张可用图片，无法建立自动回归测试集。")
    return cases


def _hex(value: str) -> RGBColor:
    return RGBColor.from_string(value)


def _set_background(slide: Any, color: str) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = _hex(color)


def _add_text(slide: Any, text: str, x: float, y: float, w: float, h: float,
              size: float, color: str, bold: bool = False,
              font: str = "微软雅黑", align: Any = PP_ALIGN.LEFT) -> Any:
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = text
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = _hex(color)
    return box


def _add_rule(slide: Any, x: float, y: float, w: float, color: str = GOLD,
              h: float = 0.025) -> None:
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = _hex(color)
    shape.line.fill.background()


def _add_image_cover(slide: Any, image_path: Path, x: float, y: float, w: float, h: float) -> None:
    """放置图片并居中裁切，不拉伸参考素材。"""
    picture = slide.shapes.add_picture(str(image_path), Inches(x), Inches(y), Inches(w), Inches(h))
    try:
        with Image.open(image_path) as image:
            ratio = image.width / image.height
        target = w / h
        if ratio > target:
            crop = (1 - target / ratio) / 2
            picture.crop_left = crop
            picture.crop_right = crop
        elif ratio < target:
            crop = (1 - ratio / target) / 2
            picture.crop_top = crop
            picture.crop_bottom = crop
    except Exception:
        pass


def _asset_paths(corpus_dir: Path, output_dir: Path) -> Dict[str, List[Path]]:
    """从用户自己的参考 PPT 中抽取并去重图片，影子 PPT 不访问网络。"""
    output_dir.mkdir(parents=True, exist_ok=True)
    assets: Dict[str, List[Path]] = {}
    seen: set[str] = set()
    for deck in sorted(corpus_dir.glob("*.pptx")):
        deck_assets: List[Path] = []
        try:
            with zipfile.ZipFile(deck) as archive:
                names = [name for name in archive.namelist() if name.startswith("ppt/media/")]
                for name in names:
                    payload = archive.read(name)
                    digest = hashlib.sha256(payload).hexdigest()
                    if digest in seen:
                        continue
                    try:
                        with Image.open(__import__("io").BytesIO(payload)) as image:
                            if image.width < 240 or image.height < 160:
                                continue
                            suffix = ".png" if image.format == "PNG" else ".jpg"
                    except Exception:
                        continue
                    destination = output_dir / f"{digest[:16]}{suffix}"
                    destination.write_bytes(payload)
                    seen.add(digest)
                    deck_assets.append(destination)
        except (OSError, zipfile.BadZipFile):
            continue
        if deck_assets:
            assets[deck.stem] = deck_assets
    if not assets:
        raise RuntimeError("参考 PPT 中没有可用图片，无法构建影子训练样本。")
    return assets


def _visual_hash(blob: bytes) -> Optional[str]:
    """为素材生成轻量感知哈希，识别不同文件中的近似画面。"""
    try:
        with Image.open(io.BytesIO(blob)) as image:
            gray = image.convert("L").resize((16, 16), Image.Resampling.LANCZOS)
            pixels = list(gray.getdata())
    except Exception:
        return None
    threshold = sum(pixels) / len(pixels)
    return "".join("1" if pixel >= threshold else "0" for pixel in pixels)


def _visual_similarity(left: str, right: str) -> float:
    return 1.0 - sum(a != b for a, b in zip(left, right)) / max(len(left), 1)


def _select_case_assets(groups: Mapping[str, Sequence[Path]], case: TrainingCase) -> List[Path]:
    """只从标题匹配的参考作品中取图，禁止把无关语料伪装成主题证据。"""
    candidates: List[Path] = []
    keywords = tuple(keyword.lower() for keyword in case.asset_keywords)
    for name, assets in groups.items():
        if any(keyword in name.lower() for keyword in keywords):
            candidates.extend(assets)
    # 文件哈希不同不等于画面不同：同一照片的裁切版、带边框版也不能占用
    # 多个“视觉证据”名额，否则回归测试会把重复素材误判为设计进步。
    selected: List[Path] = []
    selected_hashes: List[str] = []
    for asset in candidates:
        digest = _visual_hash(asset.read_bytes())
        if digest and any(_visual_similarity(digest, previous) >= 0.98 for previous in selected_hashes):
            continue
        selected.append(asset)
        if digest:
            selected_hashes.append(digest)
    if len(selected) < 10:
        raise RuntimeError(
            f"测试场景 {case.key} 缺少至少 10 张视觉上不同的主题匹配图片；"
            "请补充有明确主题文件名的参考 PPT，而不是拿无关图片填充。")
    return selected[:10]


def _title_chrome(slide: Any, index: int, label: str, title: str, dark: bool = False) -> None:
    primary = WHITE if dark else INK
    secondary = "D44857" if dark else WINE
    _add_text(slide, f"{index:02d}  {label}", 0.72, 0.42, 3.7, 0.25, 10, secondary, bold=True)
    _add_text(slide, title, 0.72, 0.72, 8.8, 0.55, 26, primary, bold=True)
    _add_rule(slide, 0.72, 1.36, 0.9, GOLD if dark else WINE, 0.04)


def _cover(slide: Any, case: TrainingCase, asset: Path) -> None:
    _set_background(slide, INK)
    _add_image_cover(slide, asset, 6.85, 0, 6.48, 7.5)
    shade = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(6.85), 0, Inches(1.2), WIDE_HEIGHT)
    shade.fill.solid()
    shade.fill.fore_color.rgb = _hex(INK)
    shade.fill.transparency = 18
    shade.line.fill.background()
    _add_rule(slide, 0.78, 1.03, 0.04, GOLD, 4.3)
    _add_text(slide, case.title, 1.05, 1.2, 5.25, 0.72, 35, WHITE, bold=True)
    _add_text(slide, case.subtitle, 1.08, 2.04, 4.8, 0.42, 19, GOLD)
    _add_rule(slide, 1.08, 2.73, 2.4, GOLD, 0.025)
    _add_text(slide, case.topic, 1.08, 3.08, 4.2, 0.3, 14, WHITE)
    _add_text(slide, "影子训练样本 · 仅用于自动评估视觉规则", 1.08, 6.48, 4.9, 0.24, 10, GOLD)


def _quote_evidence(slide: Any, case: TrainingCase, asset: Path, strict_contrast: bool = False) -> None:
    _set_background(slide, NAVY)
    _title_chrome(slide, 2, "问题入口", case.prompts[0], dark=True)
    _add_image_cover(slide, asset, 7.15, 1.55, 5.25, 4.95)
    _add_text(slide, "先停在问题面前", 0.95, 2.12, 4.7, 0.55, 26, GOLD, bold=True)
    _add_text(slide, "不是为了快速得到答案，而是让证据、概念和判断彼此发生关系。", 0.95, 3.03, 4.95, 0.78, 19, WHITE)
    _add_rule(slide, 0.95, 4.08, 2.05, GOLD, 0.025)
    _add_text(slide, case.chapters[0], 0.95, 4.42, 2.2, 0.3, 13, GOLD, bold=True)
    if strict_contrast:
        band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(7.15), Inches(5.96), Inches(5.25), Inches(0.54))
        band.fill.solid()
        band.fill.fore_color.rgb = _hex(INK)
        band.fill.transparency = 8
        band.line.fill.background()
        _add_text(slide, "视觉证据", 7.47, 6.08, 2.1, 0.23, 11, WHITE, bold=True)
    else:
        _add_text(slide, "视觉证据", 7.47, 6.08, 2.1, 0.23, 11, GOLD, bold=True)


def _evidence_montage(slide: Any, case: TrainingCase, assets: Sequence[Path]) -> None:
    _set_background(slide, PALE)
    _title_chrome(slide, 3, "证据组", case.chapters[1])
    _add_text(slide, "用不同来源的材料支持一条论证，而非只放一张漂亮配图。", 0.75, 1.58, 7.9, 0.28, 13, WINE)
    coordinates = ((0.82, 2.2, 3.32, 2.45), (4.92, 2.57, 3.02, 2.15), (8.55, 2.1, 3.85, 2.85))
    for (x, y, w, h), asset, caption in zip(coordinates, assets, case.chapters[1:]):
        _add_image_cover(slide, asset, x, y, w, h)
        _add_text(slide, caption, x, y + h + 0.13, w, 0.24, 12, INK, bold=True)
    _add_text(slide, "人物 / 原作 / 场景", 0.82, 5.82, 3.2, 0.23, 11, WINE, bold=True)
    _add_rule(slide, 0.82, 6.16, 5.7, GOLD, 0.025)


def _annotated_path(slide: Any, case: TrainingCase, assets: Sequence[Path]) -> None:
    _set_background(slide, INK)
    _title_chrome(slide, 4, "发展脉络", case.chapters[2], dark=True)
    _add_rule(slide, 1.0, 4.03, 10.95, GOLD, 0.035)
    xs = (1.0, 4.02, 7.1, 10.12)
    for index, (x, chapter, prompt, asset) in enumerate(zip(xs, case.chapters, case.prompts, assets), start=1):
        marker = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(3.79), Inches(0.43), Inches(0.43))
        marker.fill.solid()
        marker.fill.fore_color.rgb = _hex(WINE if index % 2 else GOLD)
        marker.line.fill.background()
        _add_text(slide, f"{index:02d}", x - 0.02, 3.81, 0.47, 0.22, 10, WHITE, bold=True, align=PP_ALIGN.CENTER)
        _add_image_cover(slide, asset, x - 0.04, 1.78 if index % 2 else 4.53, 1.75, 1.18)
        _add_text(slide, chapter, x - 0.02, 3.05 if index % 2 else 6.0, 2.15, 0.25, 12, GOLD, bold=True)
        _add_text(slide, prompt, x - 0.02, 3.3 if index % 2 else 6.25, 2.2, 0.38, 11, WHITE)


def _discussion(slide: Any, case: TrainingCase, asset: Path) -> None:
    _set_background(slide, PALE)
    _title_chrome(slide, 5, "课堂讨论", "把问题带回自己")
    _add_image_cover(slide, asset, 0.74, 1.78, 4.5, 4.55)
    _add_text(slide, case.prompts[3], 5.92, 2.08, 5.25, 0.5, 26, WINE, bold=True)
    _add_rule(slide, 5.92, 2.82, 2.05, GOLD, 0.03)
    _add_text(slide, "先写下一个判断，再找出让它成立的理由和可以反驳它的证据。", 5.92, 3.25, 5.35, 0.7, 18, INK)
    _add_text(slide, "问题 · 证据 · 回应", 5.92, 5.28, 4.5, 0.28, 14, WINE, bold=True)


def _build_shadow_deck(case: TrainingCase, assets: Sequence[Path], destination: Path,
                       policy: Mapping[str, Any]) -> Dict[str, Any]:
    """生成固定五页影子样本，验证配方和门禁，不作为用户最终交付。"""
    presentation = Presentation()
    presentation.slide_width = WIDE_WIDTH
    presentation.slide_height = WIDE_HEIGHT
    blank = presentation.slide_layouts[6]
    asset_iter = iter(assets)
    selected = [next(asset_iter) for _ in range(10)]
    _cover(presentation.slides.add_slide(blank), case, selected[0])
    _quote_evidence(presentation.slides.add_slide(blank), case, selected[1],
                    strict_contrast=float(policy.get("contrast_gate", 3.0)) >= 4.5)
    _evidence_montage(presentation.slides.add_slide(blank), case, selected[2:5])
    _annotated_path(presentation.slides.add_slide(blank), case, selected[5:9])
    _discussion(presentation.slides.add_slide(blank), case, selected[9])
    destination.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(destination)
    return {"path": str(destination), "slides": len(presentation.slides), "assets": [str(item) for item in selected], "policy": dict(policy)}


def _safe_name(value: str) -> str:
    return "".join(char if char.isalnum() or char in "-_" else "_" for char in value)


def _read_policy(state_dir: Path) -> Dict[str, Any]:
    policy_path = state_dir / "production_policy.json"
    if policy_path.exists():
        return json.loads(policy_path.read_text(encoding="utf-8"))
    return {
        "version": 1,
        "name": "bootstrap",
        "required_recipes": ["immersive_cover", "quote_evidence", "evidence_montage", "annotated_path", "discussion"],
        "minimum_distinct_assets": 10,
        "contrast_gate": 3.0,
        "origin": "bootstrap_from_reference_corpus",
    }


def _build_candidate_policy(baseline: Mapping[str, Any], reject_reports: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """从真实被拒成品的错误码生成候选策略；不从影子产物自我臆测规则。"""
    codes = {finding.get("code") for report in reject_reports for finding in report.get("findings", [])}
    changes: List[str] = []
    candidate = dict(baseline)
    candidate["version"] = int(baseline.get("version", 1)) + 1
    candidate["name"] = f"candidate-v{candidate['version']}"
    candidate["origin"] = "evidence_driven_shadow_training"
    if "LOW_TEXT_CONTRAST" in codes:
        candidate["contrast_gate"] = 4.5
        changes.append("在深色或复杂背景上，标题与正文必须先通过 4.5:1 对比度门禁")
    if "REPEATED_VISUAL_EVIDENCE" in codes:
        candidate["minimum_distinct_assets"] = max(10, int(candidate.get("minimum_distinct_assets", 0)))
        changes.append("同一套影子样本中，主视觉资产不得无解释复用")
    if "UNCOMPOSED_EMPTY_SPACE" in codes:
        candidate["requires_visual_anchor"] = True
        changes.append("关键页需有与论证相连的视觉锚点，不能只留大面积空白")
    candidate["evidence_changes"] = changes or ["未收到可验证的拒绝样本；不自动晋升"]
    return candidate


def _score(audits: Sequence[Mapping[str, Any]], policy: Mapping[str, Any]) -> Dict[str, Any]:
    high = sum(int(audit.get("high_count", 0)) for audit in audits)
    medium = sum(int(audit.get("medium_count", 0)) for audit in audits)
    passes = sum(audit.get("verdict") == "PASS" for audit in audits)
    coverage = len(set(policy.get("required_recipes", [])))
    score = 100 + 2 * coverage + 2 * int(policy.get("minimum_distinct_assets", 0)) - 25 * high - 6 * medium
    return {"score": score, "high": high, "medium": medium, "passes": passes, "total": len(audits), "recipe_coverage": coverage}


def _publish_candidate(source_skill: Path, policy: Mapping[str, Any], state_dir: Path) -> Path:
    """发布不可变版本化 Skill；当前生产目录不被本轮训练就地覆盖。"""
    target = state_dir / "published_skills" / f"v{policy['version']}"
    if target.exists():
        raise FileExistsError(f"候选 Skill 版本已存在，拒绝覆盖不可变发布目录：{target}")
    shutil.copytree(source_skill, target)
    policy_doc = target / "references" / "shadow_training_policy.md"
    policy_doc.write_text(
        "# 影子训练晋升策略\n\n"
        "此文件由无外部 Agent 的训练器生成。它来自已拒绝成品的可验证错误，"
        "并已在固定影子测试集上通过门禁。\n\n"
        f"```json\n{json.dumps(dict(policy), ensure_ascii=False, indent=2)}\n```\n",
        encoding="utf-8")
    aesthetic_doc = target / "AESTHETIC_SKILL.md"
    if aesthetic_doc.exists():
        with aesthetic_doc.open("a", encoding="utf-8") as handle:
            handle.write(
                "\n\n## 本版本的影子训练晋升约束\n\n"
                "制作前读取 `references/shadow_training_policy.md`。其中的约束来自已拒绝成品的"
                "可验证错误，并在固定影子测试集上击败前一版本；不得以降低可读性、复用主视觉"
                "或用空白掩盖信息不足的方式规避它们。\n")
    return target


def run_shadow_training(corpus_dir: str, skill_dir: str, output_root: Optional[str] = None,
                        rejected_samples: Optional[Sequence[str]] = None,
                        case_limit: Optional[int] = None) -> Dict[str, Any]:
    """运行一次无人值守训练批次，返回晋升或回滚结果。

    每次调用都是有限批次：不会常驻运行，不会调用第三方 Agent，也不会直接覆写
    当前正式 Skill。它只会在有真实拒绝样本、影子样本全部通过且候选分数严格更好时发布新版本。
    """
    corpus = Path(corpus_dir).expanduser().resolve()
    source_skill = Path(skill_dir).expanduser().resolve()
    if not corpus.is_dir():
        raise NotADirectoryError(f"参考语料目录不存在：{corpus}")
    if not (source_skill / "SKILL.md").is_file():
        raise FileNotFoundError(f"Skill 入口不存在：{source_skill / 'SKILL.md'}")
    root = (Path(output_root).resolve() if output_root
            else Path.cwd() / DEFAULT_TRAINING_OUTPUT_DIR)
    run_id = time.strftime("%Y%m%d-%H%M%S")
    run_dir = root / f"run-{run_id}"
    state_dir = root / "state"
    asset_groups = _asset_paths(corpus, run_dir / "reference_assets")
    baseline = _read_policy(state_dir)
    rejected_reports: List[Dict[str, Any]] = []
    for raw in rejected_samples or []:
        report = audit_delivery_pptx(raw, str(run_dir / "known_rejects" / _safe_name(Path(raw).stem)), use_vision=True)
        rejected_reports.append(report)
    candidate = _build_candidate_policy(baseline, rejected_reports)
    discovered_cases = _discover_training_cases(asset_groups)
    case_assets: Dict[str, List[Path]] = {}
    skipped_cases: List[Dict[str, str]] = []
    for case in discovered_cases:
        try:
            case_assets[case.key] = _select_case_assets(asset_groups, case)
        except RuntimeError as exc:
            skipped_cases.append({"key": case.key, "reason": str(exc)})
    cases = [case for case in discovered_cases if case.key in case_assets]
    if case_limit:
        cases = cases[:case_limit]
    if not cases:
        raise RuntimeError("没有具备 10 张视觉上不同素材的参考作品，无法建立可靠的自动回归测试集。")
    baseline_audits: List[Dict[str, Any]] = []
    candidate_audits: List[Dict[str, Any]] = []
    for index, case in enumerate(cases):
        # 同一套影子 PPT 只使用其主题匹配参考作品中的不同图片。
        chosen = case_assets[case.key]
        baseline_deck = run_dir / "shadows" / "baseline" / f"{case.key}.pptx"
        candidate_deck = run_dir / "shadows" / "candidate" / f"{case.key}.pptx"
        _build_shadow_deck(case, chosen, baseline_deck, baseline)
        _build_shadow_deck(case, chosen, candidate_deck, candidate)
        baseline_audits.append(audit_delivery_pptx(
            str(baseline_deck), str(run_dir / "audits" / "baseline" / case.key), use_vision=True))
        candidate_audits.append(audit_delivery_pptx(
            str(candidate_deck), str(run_dir / "audits" / "candidate" / case.key), use_vision=True))
    benchmark_ok = bool(rejected_reports) and all(report.get("verdict") == "REJECT" for report in rejected_reports)
    candidate_score = _score(candidate_audits, candidate)
    baseline_score = _score(baseline_audits, baseline)
    shadow_ok = all(report.get("verdict") == "PASS" for report in candidate_audits)
    promoted = bool(benchmark_ok and shadow_ok and candidate_score["score"] > baseline_score["score"])
    published_skill = _publish_candidate(source_skill, candidate, state_dir) if promoted else None
    if promoted:
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "production_policy.json").write_text(json.dumps(candidate, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {
        "run_id": run_id, "corpus": str(corpus), "source_skill": str(source_skill),
        "training_cases": [asdict(case) for case in cases],
        "skipped_cases": skipped_cases,
        "baseline_policy": baseline, "candidate_policy": candidate, "rejected_reports": rejected_reports,
        "baseline_shadow_audits": baseline_audits, "candidate_shadow_audits": candidate_audits,
        "benchmark_ok": benchmark_ok, "shadow_ok": shadow_ok,
        "baseline_score": baseline_score, "candidate_score": candidate_score,
        "promoted": promoted, "published_skill": str(published_skill) if published_skill else None,
        "reason": "promoted" if promoted else "not promoted: requires a rejected benchmark, all shadow samples PASS, and a strictly better candidate score",
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "training_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


__all__ = ["DEFAULT_CASES", "DEFAULT_TRAINING_OUTPUT_DIR", "TrainingCase", "run_shadow_training"]
