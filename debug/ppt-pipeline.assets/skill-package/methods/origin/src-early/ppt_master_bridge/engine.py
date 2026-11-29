"""PPT Master 融合工作区。

本模块不尝试替代 Agent 的视觉创作，也不把参考页坐标写进新稿。它负责把
``logic_grammar`` 的语义蓝图、``reference_atlas`` 的真实案例和一份可执行
设计锁，编译成 PPT Master 的项目目录。这样制作层能逐页预览、质检和导出，
而不是在 PowerPoint 中边想边堆通用形状。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from ..logic_grammar.contract import validate_page_blueprints
from ..reference_atlas import retrieve_reference_pages


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PPT_MASTER_SKILL_DIR = PROJECT_ROOT / "third_party" / "ppt-master" / "skills" / "ppt-master"


def _slug(value: str) -> str:
    """生成可跨 Windows 路径使用的项目目录名。"""
    clean = re.sub(r'[<>:"/\\|?*\s]+', "-", value).strip(".-")
    return clean or "fusion-deck"


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"无法读取 JSON：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 格式错误：{path}：{exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON 顶层必须是对象：{path}")
    return value


def _runtime_paths() -> Dict[str, Path]:
    return {
        "skill": PPT_MASTER_SKILL_DIR,
        "guard": PPT_MASTER_SKILL_DIR / "scripts" / "attribution_guard.py",
        "checker": PPT_MASTER_SKILL_DIR / "scripts" / "svg_quality_checker.py",
        "finalizer": PPT_MASTER_SKILL_DIR / "scripts" / "finalize_svg.py",
        "exporter": PPT_MASTER_SKILL_DIR / "scripts" / "svg_to_pptx.py",
    }


def validate_ppt_master_runtime(run_guard: bool = False) -> Dict[str, Any]:
    """验证官方 PPT Master 供应目录；可选执行其完整性保护脚本。"""
    paths = _runtime_paths()
    missing = [name for name, path in paths.items() if not path.is_file() and name != "skill"]
    if not paths["skill"].is_dir():
        missing.append("skill")
    result: Dict[str, Any] = {
        "ok": not missing,
        "skill_dir": str(paths["skill"]),
        "missing": missing,
        "guard": "not_run",
    }
    if missing or not run_guard:
        return result
    command = [sys.executable, str(paths["guard"])]
    process = subprocess.run(command, cwd=PROJECT_ROOT, capture_output=True, text=True, encoding="utf-8")
    result["guard"] = "passed" if process.returncode == 0 else "failed"
    result["guard_output"] = (process.stdout + process.stderr).strip()[-2000:]
    result["ok"] = process.returncode == 0
    return result


def _selection(atlas: Dict[str, Any], pages: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    result = []
    for page in pages:
        references = retrieve_reference_pages(atlas, page, top_k=5)
        result.append({
            "page_id": page["page_id"],
            "relation": page["relation"],
            "page_goal": page["page_goal"],
            "visual_anchor": page.get("visual_anchor", ""),
            "references": [
                {
                    "id": ref["id"],
                    "image": ref.get("image"),
                    "page_role": ref.get("page_role"),
                    "visual_archetypes": ref.get("visual_archetypes", []),
                    "design_decision_status": ref.get("design_decision_status"),
                }
                for ref in references
            ],
        })
    return result


def _design_spec(name: str, pages: List[Dict[str, Any]], style_brief: str) -> str:
    outline = []
    for page in pages:
        edges = page.get("edges") or []
        relation_note = "；".join(
            f"{edge.get('from', '')}→{edge.get('to', '')}"
            + (f"（{edge['label']}）" if edge.get("label") else "")
            for edge in edges
        ) or "单页只讲一个关系，无跨节点连线"
        outline.extend([
            f"#### Slide {int(page['page_id']):02d} - {page['page_goal']}",
            f"- **Audience move**: {page['core_message']}",
            f"- **Relationships**: {page['relation']}；{relation_note}",
            f"- **Composition**: {page['visual_form']}；{page.get('reading_direction', '按内容决定阅读方向')}",
            f"- **Title**: {page['core_message']}",
            f"- **Content**: {', '.join(str(node.get('label', '')) for node in page['nodes'])}",
            "",
        ])
    return "\n".join([
        "<!-- ppt-master-schema: design-spec/v1 -->",
        f"# {name} - Design Spec",
        "",
        "## I. Project Information",
        "",
        "| Item | Value |",
        "| --- | --- |",
        f"| Project Name | {name} |",
        "| Canvas Format | PPT 16:9 (1280×720) |",
        f"| Page Count | {len(pages)} |",
        "| Target Audience | 由页面蓝图与用户材料确定 |",
        "| Communication Intent | 用主题化画面解释内容关系，而非把原文堆入卡片 |",
        "| Desired Audience Outcome | 读者能先看懂关系与重点，再阅读文字 |",
        "| Core Message / Ask / Action | 见 §IX 的逐页核心信息 |",
        "| Delivery Context | 可编辑教学/汇报 PPTX |",
        "| Artifact Afterlife | 可在 PowerPoint 中继续编辑 |",
        "| Reading Mode | 演讲辅助，单页单一沟通任务 |",
        "| Content Strategy | 关系图、真实证据和主题图像承担主叙事 |",
        f"| Design Style | {style_brief} |",
        "| AI Image Acquisition Path | 先使用可核验的主题证据；缺失时生成原创、非文字型的视觉资产 |",
        "| Generation Mode | continuous |",
        "| Spec Refinement | disabled |",
        "| Speaker Notes | disabled |",
        "| Custom Animations | disabled |",
        "| Narration Audio | disabled |",
        f"| Created Date | {datetime.now().strftime('%Y-%m-%d')} |",
        "",
        "## II. Canvas Specification",
        "",
        "| Property | Value |",
        "| --- | --- |",
        "| Format | PPT 16:9 |",
        "| Dimensions | 1280×720 |",
        "| viewBox | `0 0 1280 720` |",
        "| Margins | 72 px; allow full-bleed imagery when the page job requires it |",
        "| Content Area | determined per page around the visual anchor |",
        "",
        "## III. Visual Theme",
        "",
        "- **Mode**: editorial teaching deck, not a UI dashboard",
        f"- **Visual style**: {style_brief}",
        "- **Theme**: page-specific material and visual evidence must arise from the topic",
        "- **Tone**: confident, restrained, human; no generic AI-tech decoration",
        "",
        "### Color Scheme",
        "",
        "| Role | HEX | Purpose |",
        "| --- | --- | --- |",
        "| Background | theme-led per section | create deliberate light/dark rhythm, never one default canvas |",
        "| Primary | derived from topic evidence | establish visual hierarchy rather than branding filler |",
        "| Accent | limited and meaningful | label a conclusion, a source, or a relation only |",
        "| Body text | contrast-checked | readable supporting information |",
        "",
        "## IV. Typography System",
        "",
        "- **Title stack**: select a Chinese display face appropriate to the subject; titles are visual objects, not default text boxes.",
        "- **Body stack**: a highly legible Chinese sans/serif paired with the title face.",
        "- **Hierarchy**: title ≥ 42 pt, page title ≥ 30 pt, body ≥ 17 pt unless a verified exception is necessary.",
        "",
        "## V. Layout Principles",
        "",
        "- **Deck-wide Direction**: vary cover, chapter, image evidence, relation diagram and conclusion compositions; continuity comes from recurring material and typography, not repeated cards.",
        "- **Page field**: use a principal image, field, contour or relation structure before adding any local container.",
        "- **Anti-pattern**: do not solve a page with navy canvas + colored rounded rectangles + ovals + thin decorative lines. Do not put text inside a large shape unless the shape itself expresses the declared relation.",
        "",
        "## VIII. Image Resource List",
        "",
        "Each page's `visual_anchor` in `references/visual_contract.md` is a required resource or an explicitly designed relation diagram. A decorative icon does not satisfy that requirement.",
        "",
        "## IX. Content Outline",
        "",
        *outline,
        "## X. Speaker Notes Requirements",
        "",
        "- **Generation**: disabled",
    ])


DEFAULT_THEME: Dict[str, Any] = {
    # 说明：ppt-master 的 spec-lock 主题契约要求**可解析的具体值**——
    # colors 行必须是 #RRGGBB，typography 的 *_family 必须是真实字体名、
    # 字号必须是无单位数值 px。此前这里写的是"主题驱动/按需推导"这类描述性文字，
    # 结果导出阶段直接报错拒绝（flat export requires a current-project theme
    # contract in spec_lock.md; missing: colors），整条融合链路根本走不到 PPTX。
    # 默认值取"暖纸底 + 深红主色 + 暖金强调 + 墨色正文"，可用 theme 覆盖。
    "bg": "#FBF7EF",
    "primary": "#7A1F1F",
    "accent": "#C9A227",
    "text": "#241F1C",
    "font_family": "Microsoft YaHei",
    "title_family": "Microsoft YaHei",
    "body_family": "Microsoft YaHei",
    "title_px": 40,
    "body_px": 24,
}


def _merge_theme(theme: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """把调用方给的主题与默认主题合并（缺项回落默认值）。"""
    merged = dict(DEFAULT_THEME)
    for key, value in (theme or {}).items():
        if value not in (None, ""):
            merged[str(key)] = value
    return merged


def _spec_lock(pages: List[Dict[str, Any]], style_brief: str,
               theme: Optional[Dict[str, Any]] = None) -> str:
    theme = _merge_theme(theme)
    rhythm = "\n".join(
        f"- P{int(page['page_id']):02d}: {page['relation']} | {page['visual_form']} | {page['visual_anchor']}"
        for page in pages
    )
    return "\n".join([
        "<!-- ppt-master-schema: spec-lock/v1 -->",
        "# Execution Lock",
        "",
        "## canvas",
        "- viewBox: 0 0 1280 720",
        "- format: PPT 16:9",
        "",
        "## communication",
        "- primary_language: Chinese",
        "- audience: see design_spec.md",
        "- objective: every page explains one declared relationship through a topic-led visual composition",
        "- core_message: see page roster",
        "- consumption_mode: presentation",
        "",
        "## mode",
        "- mode: continuous",
        "",
        "## visual_style",
        f"- visual_style: {style_brief}",
        "",
        "## colors",
        f"- bg: {theme['bg']}",
        f"- primary: {theme['primary']}",
        f"- accent: {theme['accent']}",
        f"- text: {theme['text']}",
        "",
        "## typography",
        # 同前：必须是真实字体名 + 无单位数值字号，描述性文字会被质检器与导出器拒绝。
        f"- font_family: {theme['font_family']}",
        f"- title_family: {theme['title_family']}",
        f"- body_family: {theme['body_family']}",
        f"- body: {theme['body_px']}",
        f"- title: {theme['title_px']}",
        "",
        "## page_rhythm",
        rhythm,
        "",
        "## pptx_structure",
        "- mode: flat",
        "",
        "## forbidden",
        "- navy canvas + colored rounded rectangles + ovals + thin decorative lines as a generic fallback",
        "- repetitive card grids, isolated decorative circles, or text-only pages when a topic visual anchor is required",
        "- `mask`, `<style>`, `class`, external CSS, `<foreignObject>`, `textPath`, `@font-face`, `<animate*>`, `<set>`, `<script>` / event attributes, `<iframe>`",
    ])


def _visual_contract(pages: List[Dict[str, Any]], selections: List[Dict[str, Any]]) -> str:
    refs_by_page = {item["page_id"]: item["references"] for item in selections}
    blocks = ["# 页面制作合同", "", "在 author SVG 前逐页读取。本文件把逻辑蓝图变成可审查的美术任务，不提供坐标。", ""]
    for page in pages:
        page_id = page["page_id"]
        blocks.extend([
            f"## P{int(page_id):02d} — {page['page_goal']}",
            f"- 核心信息：{page['core_message']}",
            f"- 关系：{page['relation']}；视觉形式：{page['visual_form']}；阅读方向：{page.get('reading_direction', '')}",
            f"- 必须出现的视觉锚点：{page.get('visual_anchor', '')}",
            f"- 材料与情绪：{page.get('style_intent', '')}",
            f"- 禁止：{'；'.join(page.get('anti_patterns') or [])}",
            "- 参考案例：",
        ])
        for reference in refs_by_page.get(page_id, []):
            blocks.append(f"  - `{reference['id']}`：{reference.get('image') or '无页面图'}（候选标签，须自行观看页面）")
        if not refs_by_page.get(page_id):
            blocks.append("  - 无严格关系匹配页：从图谱中按页面角色寻找，并记录本页的原创理由。")
        blocks.append("")
    return "\n".join(blocks)


def build_fusion_workspace(project_name: str, blueprints_path: str,
                           atlas_path: str, output_root: Optional[str] = None,
                           style_brief: str = "从朋友作品中提炼的主题化、证据驱动教学设计",
                           theme: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """创建交给 PPT Master 使用的可执行项目工作区。

    只接受已经通过逻辑合同的蓝图。输出中保留参考页的绝对来源路径，方便
    具备读图能力的 Agent 实际查看，而不是让它凭标签臆测设计师意图。

    参数：
        theme (Optional[Dict[str, Any]]): 主题契约覆盖项（bg/primary/accent/text
            为 #RRGGBB，font_family/title_family/body_family 为真实字体名，
            title_px/body_px 为无单位数值）。缺项回落 DEFAULT_THEME ——
            ppt-master 的导出器要求 spec_lock.md 里是**具体值**，写描述性文字会被拒。
    """
    runtime = validate_ppt_master_runtime(run_guard=True)
    if not runtime["ok"]:
        raise RuntimeError(f"PPT Master 运行时不可用：{runtime}")
    blueprints_file = Path(blueprints_path).resolve()
    atlas_file = Path(atlas_path).resolve()
    blueprints = _read_json(blueprints_file)
    validation = validate_page_blueprints(blueprints)
    if not validation["ok"]:
        raise ValueError("页面蓝图未通过：" + " | ".join(validation["errors"]))
    atlas = _read_json(atlas_file)
    pages = list(blueprints["pages"])
    root = Path(output_root).resolve() if output_root else PROJECT_ROOT / "fusion_projects"
    workspace = root / _slug(project_name)
    if workspace.exists():
        raise FileExistsError(f"融合项目已存在，拒绝覆盖：{workspace}")
    for name in ("sources", "images", "svg_output", "validation", "references"):
        (workspace / name).mkdir(parents=True, exist_ok=True)
    selections = _selection(atlas, pages)
    (workspace / "references" / "page_blueprints.json").write_text(
        json.dumps(blueprints, ensure_ascii=False, indent=2), encoding="utf-8")
    (workspace / "references" / "reference_selection.json").write_text(
        json.dumps(selections, ensure_ascii=False, indent=2), encoding="utf-8")
    (workspace / "references" / "visual_contract.md").write_text(
        _visual_contract(pages, selections), encoding="utf-8")
    (workspace / "design_spec.md").write_text(_design_spec(project_name, pages, style_brief), encoding="utf-8")
    (workspace / "spec_lock.md").write_text(
        _spec_lock(pages, style_brief, theme), encoding="utf-8")
    manifest = {
        "kind": "ppt-helper-ppt-master-fusion",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "project_name": project_name,
        "ppt_master_skill_dir": runtime["skill_dir"],
        "ppt_master_guard": runtime["guard"],
        "atlas": str(atlas_file),
        "blueprints": str(blueprints_file),
        "page_count": len(pages),
        "selected_reference_count": sum(len(item["references"]) for item in selections),
        "next_step": "Author one complete SVG per page in svg_output/, then run export_fusion_workspace.",
    }
    (workspace / "fusion_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"workspace": str(workspace), **manifest, "warnings": validation["warnings"]}


def export_fusion_workspace(workspace_path: str, no_notes: bool = True) -> Dict[str, Any]:
    """按 PPT Master 的固定质检、预览、导出顺序处理已经完成 SVG 的工作区。"""
    runtime = validate_ppt_master_runtime(run_guard=True)
    if not runtime["ok"]:
        raise RuntimeError(f"PPT Master 运行时不可用：{runtime}")
    workspace = Path(workspace_path).resolve()
    if not (workspace / "design_spec.md").is_file() or not (workspace / "spec_lock.md").is_file():
        raise ValueError("不是融合工作区：缺少 design_spec.md 或 spec_lock.md")
    svg_dir = workspace / "svg_output"
    if not any(svg_dir.glob("*.svg")):
        raise ValueError("尚未创作 SVG 页面，拒绝导出空项目。")
    steps = [
        ("quality", [sys.executable, str(_runtime_paths()["checker"]), str(workspace), "--canonical-authoring", "--stage", "final", "--json"]),
        ("finalize", [sys.executable, str(_runtime_paths()["finalizer"]), str(workspace)]),
        ("export", [sys.executable, str(_runtime_paths()["exporter"]), str(workspace)] + (["--no-notes"] if no_notes else [])),
    ]
    receipts = []
    for name, command in steps:
        process = subprocess.run(command, cwd=PROJECT_ROOT, capture_output=True, text=True, encoding="utf-8")
        receipt = {"step": name, "returncode": process.returncode, "output": (process.stdout + process.stderr).strip()[-4000:]}
        receipts.append(receipt)
        if process.returncode != 0:
            raise RuntimeError(f"PPT Master {name} 失败：{receipt['output']}")
    exports = sorted((workspace / "exports").glob("*.pptx"), key=lambda item: item.stat().st_mtime)
    if not exports:
        raise RuntimeError("PPT Master 导出命令成功，但未找到 PPTX。")
    return {"workspace": str(workspace), "pptx": str(exports[-1]), "receipts": receipts}
