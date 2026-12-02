"""美学语料库构建器：PPT 集合 -> 页面图、设计证据与 Agent Skill。"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..parser.parser import parse_pptx
from ..parser.visual_dna import extract_visual_dna
from ..skill_generator.pptx_render import export_pages_to_png
from ..vision_critic.client import VisionClient
from ..vision_critic.config import is_configured, load_config
from ..logic_grammar import write_visual_grammar_references
from ..reference_atlas import build_reference_atlas
from .profile import (build_aesthetic_skill_md, build_cover_critique_protocol_md,
                      build_authorship_audit_guide_md, build_designer_profile, build_iteration_feedback_protocol_md,
                      build_skill_entry_md, build_visual_composition_guide_md)


def get_default_aesthetic_output_dir() -> Path:
    """返回项目或打包程序旁的美学 Skill 输出目录。"""
    base = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent.parent.parent)
    return base / "skills"


def _safe_name(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', "_", name).strip(" .") or "designer"


def _ppt_files(source_dir: Path) -> List[Path]:
    return sorted(path for path in source_dir.rglob("*")
                  if path.is_file() and path.suffix.lower() in {".pptx"})


def _deck_record(path: Path) -> tuple[Dict[str, Any], Any]:
    blueprint = parse_pptx(str(path))
    dna = extract_visual_dna(blueprint).to_dict()
    return {
        "name": path.stem,
        "source_path": str(path.resolve()),
        "slide_count": len(blueprint.slides),
        "element_count": sum(len(slide.elements) for slide in blueprint.slides),
        "text_chars": sum(len(element.default_text or "")
                          for slide in blueprint.slides for element in slide.elements),
        "layout_types": [slide.layout_type for slide in blueprint.slides],
        "element_types": [element.type for slide in blueprint.slides
                          for element in slide.elements],
        "visual_dna": dna,
    }, blueprint


def _sample_pages(paths: List[Path], limit: int = 4) -> List[Path]:
    if len(paths) <= limit:
        return paths
    positions = sorted({0, len(paths) // 3, (len(paths) * 2) // 3, len(paths) - 1})
    return [paths[index] for index in positions][:limit]


def _analyze_with_vision(page_paths: Dict[str, List[Path]], config: Dict[str, str]) -> Dict[str, Any]:
    """可选的代表页多模态评论。调用失败记录在结果中，不中断语料库构建。"""
    client = VisionClient(config["base_url"], config.get("api_key", ""), config["model"])
    system = (
        "你是一位资深演示设计总监。分析图片的美术设计，而非复述文字内容。"
        "只返回 JSON：mood、color_logic、typography、composition、image_direction、"
        "ornamentation、information_rhythm、avoid（均为简短中文字符串或字符串数组）。"
    )
    result: Dict[str, Any] = {"model": config["model"], "decks": {}, "errors": []}
    for deck, pages in page_paths.items():
        observations = []
        for page in _sample_pages(pages):
            try:
                observation = client.chat_vision_json(
                    system, "请提炼这页的可迁移美学规律。", str(page))
                observations.append({"page": page.name, "observation": observation})
            except Exception as exc:
                result["errors"].append(f"{deck}/{page.name}: {exc}")
        result["decks"][deck] = observations
    return result


def build_aesthetic_skill(source_dir: str, out_root: Optional[str] = None,
                          render_pages: bool = True,
                          use_vision: bool = True) -> Dict[str, Any]:
    """把一个设计师 PPT 文件夹转换为可分发的美学 Skill。

    该函数不会改动源 PPT。它只在输出目录创建 Skill、页面 PNG 与分析 JSON；
    没有视觉模型配置时，仍生成完整语料库，并明确标记“未做模型看图”。
    """
    source = Path(source_dir).resolve()
    if not source.is_dir():
        raise ValueError(f"美学语料库目录不存在：{source}")
    files = _ppt_files(source)
    if not files:
        raise ValueError(f"目录中未找到 .pptx：{source}")

    root = Path(out_root) if out_root else get_default_aesthetic_output_dir()
    skill_dir = root / f"{_safe_name(source.name)}.aesthetic.skill"
    refs_dir = skill_dir / "references"
    pages_root = refs_dir / "pages"
    refs_dir.mkdir(parents=True, exist_ok=True)

    deck_rows: List[Dict[str, Any]] = []
    page_paths: Dict[str, List[Path]] = {}
    ingest_errors: List[str] = []
    render_errors: List[str] = []
    for path in files:
        try:
            row, _blueprint = _deck_record(path)
        except Exception as exc:
            # 一份损坏或伪装成 .pptx 的文件不能阻断整位设计师的语料库构建。
            ingest_errors.append(f"{path.name}: 无法由 python-pptx 解析（{exc}）")
            continue
        deck_rows.append(row)
        if render_pages:
            deck_dir = pages_root / _safe_name(path.stem)
            try:
                page_paths[path.stem] = [Path(item) for item in export_pages_to_png(
                    str(path), str(deck_dir))]
            except Exception as exc:
                render_errors.append(f"{path.name}: {exc}")
                page_paths[path.stem] = []

    if not deck_rows:
        raise RuntimeError("没有可解析的 PPTX，无法建立美学语料库。")
    profile = build_designer_profile(deck_rows)
    profile["source_dir"] = str(source)
    profile["ingest_errors"] = ingest_errors
    profile["render_errors"] = render_errors
    vision_result: Optional[Dict[str, Any]] = None
    config = load_config()
    if use_vision and page_paths and is_configured(config):
        vision_result = _analyze_with_vision(page_paths, config)

    (refs_dir / "designer_profile.json").write_text(
        json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    (refs_dir / "corpus_catalog.json").write_text(
        json.dumps({"source_dir": str(source), "decks": deck_rows,
                    "skipped_files": ingest_errors},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    if vision_result is not None:
        (refs_dir / "vision_observations.json").write_text(
            json.dumps(vision_result, ensure_ascii=False, indent=2), encoding="utf-8")
    (skill_dir / "AESTHETIC_SKILL.md").write_text(
        build_aesthetic_skill_md(source.name, profile, vision_result is not None),
        encoding="utf-8")
    (skill_dir / "SKILL.md").write_text(build_skill_entry_md(), encoding="utf-8")
    (refs_dir / "cover_critique_protocol.md").write_text(
        build_cover_critique_protocol_md(), encoding="utf-8")
    (refs_dir / "iteration_feedback_protocol.md").write_text(
        build_iteration_feedback_protocol_md(), encoding="utf-8")
    (refs_dir / "visual_composition_guide.md").write_text(
        build_visual_composition_guide_md(), encoding="utf-8")
    # 视觉语法不是美术提示词：它把“文字关系 -> 图形表达”的前置合同
    # 随每份美学 Skill 一并发布，且携带不依赖本项目的校验脚本。
    write_visual_grammar_references(refs_dir, skill_dir / "scripts")
    # 案例图谱保留“哪张参考页为何可借鉴”的页面级证据，不能再只依靠
    # 跨作品的平均色值/字体统计。默认不批量调用视觉模型，避免构建 Skill 时
    # 出现隐性成本；需要深度标注时由 run_reference_atlas.py 显式开启 --vision。
    atlas_result = build_reference_atlas(
        str(source), str(refs_dir / "reference_atlas"), str(pages_root), use_vision=False)
    (refs_dir / "authorship_audit_guide.md").write_text(
        build_authorship_audit_guide_md(), encoding="utf-8")
    (refs_dir / "delivery_gate.md").write_text(
        "# 交付视觉门禁\n\n完成 PPTX 后，将文件交回本项目运行：\n\n"
        "```powershell\n.\\.venv\\Scripts\\python.exe audit_pptx.py <你的PPTX路径>\n```\n\n"
        "配置 `config/vision_config.json` 后，门禁会额外使用独立视觉模型审阅构图与作者感。\n\n"
        "只有报告结论为 `PASS` 才能称为最终版或交付版。`REJECT` 与 `NEEDS_REWORK` "
        "必须按生成的 `rework_prompt.md` 逐页返工后重新提交。\n",
        encoding="utf-8")

    rendered_pages = sum(len(paths) for paths in page_paths.values())
    return {
        "skill_dir": str(skill_dir),
        "deck_count": len(deck_rows),
        "slide_count": profile["slide_count"],
        "rendered_pages": rendered_pages,
        "ingest_errors": ingest_errors,
        "render_errors": render_errors,
        "vision_used": vision_result is not None,
        "vision_configured": is_configured(config),
        "reference_atlas": atlas_result,
    }
