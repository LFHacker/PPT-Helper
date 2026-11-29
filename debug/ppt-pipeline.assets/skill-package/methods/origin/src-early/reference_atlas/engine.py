"""构建设计师参考案例图谱，并按新页面蓝图检索相似的设计决策。"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from ..parser.parser import parse_pptx
from ..vision_critic.client import VisionClient
from ..vision_critic.config import is_configured, load_config

ATLAS_VERSION = 1
_PPT_SUFFIXES = {".pptx"}

_RELATION_CUES = {
    "causal_chain": ("导致", "原因", "结果", "影响", "因此", "使得", "促进"),
    "process_sequence": ("步骤", "流程", "首先", "其次", "然后", "最后", "实施"),
    "chronological_timeline": ("时期", "年代", "阶段", "历史", "演变", "年", "月"),
    "comparison": ("对比", "区别", "不同", "相同", "一方面", "另一方面", "比较"),
    "hierarchy": ("包括", "分为", "体系", "层级", "属于", "构成"),
    "cycle_feedback": ("循环", "反馈", "迭代", "闭环", "反复"),
    "composition": ("要素", "组成", "系统", "共同", "支撑", "结构"),
    "progression": ("递进", "提升", "发展", "由低到高", "路径", "目标"),
    "claim_evidence": ("表明", "证明", "依据", "案例", "数据", "说明", "启示"),
}
_ROLE_CUES = {
    "cover": ("目录",),
    "discussion": ("思考", "讨论", "问题", "感受", "作业", "练习"),
    "summary": ("小结", "总结", "回顾", "结语", "谢谢"),
    "section": ("第一", "第二", "第三", "一、", "二、", "三、"),
}
_VISION_RELATION_MAP = {
    "因果": "causal_chain", "流程": "process_sequence", "时间": "chronological_timeline",
    "对比": "comparison", "层级": "hierarchy", "循环": "cycle_feedback",
    "构成": "composition", "递进": "progression", "观点证据": "claim_evidence",
    "证据": "claim_evidence", "独立列表": "independent_list", "列表": "independent_list",
}


def _safe_stem(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', "_", name).strip(" .") or "deck"


def _page_text(slide: Any) -> str:
    chunks = []
    for element in slide.elements:
        value = str(getattr(element, "default_text", "") or "").strip()
        if value:
            chunks.append(value)
    return "\n".join(chunks)


def _counts(slide: Any) -> Counter:
    return Counter(str(getattr(element, "type", "unknown") or "unknown") for element in slide.elements)


def _tags_from_text(text: str, counts: Counter, slide_index: int, total: int) -> List[str]:
    tags = [relation for relation, cues in _RELATION_CUES.items() if any(cue in text for cue in cues)]
    if not tags:
        if counts["picture"] + counts["media"] >= 2:
            tags.append("claim_evidence")
        elif counts["freeform"] >= 8:
            tags.append("composition")
        else:
            tags.append("independent_list")
    # 首页是封面语境，不把标题中的“发展”等词误判成正文关系。
    if slide_index == 0 and total > 1:
        return ["cover"]
    return tags[:3]


def _page_role(text: str, counts: Counter, slide_index: int, total: int) -> str:
    if slide_index == 0:
        return "cover"
    if slide_index == total - 1 and any(word in text for word in ("谢谢", "结语", "总结")):
        return "ending"
    for role, cues in _ROLE_CUES.items():
        if any(cue in text for cue in cues):
            return role
    if counts["picture"] + counts["media"] >= 2:
        return "evidence"
    return "explanation"


def _visual_archetypes(counts: Counter, text: str) -> List[str]:
    pictures = counts["picture"] + counts["media"]
    shapes = counts["shape"] + counts["freeform"] + counts["group"]
    result: List[str] = []
    if pictures >= 3:
        result.append("evidence_grid")
    elif pictures:
        result.append("hero_evidence")
    if counts["freeform"] >= 12:
        result.append("illustrated_or_decorative_composition")
    if shapes >= 12 and not pictures:
        result.append("native_diagram_or_typographic_composition")
    if any(word in text for word in ("人物", "精神", "故事", "先生", "女士")):
        result.append("character_or_story_page")
    return result or ["text_led_explanation"]


def _image_path(page_root: Optional[Path], deck_name: str, index: int) -> Optional[str]:
    if page_root is None:
        return None
    candidate = page_root / deck_name / f"page_{index + 1:03d}.png"
    return str(candidate.resolve()) if candidate.is_file() else None


def _record(slide: Any, deck_path: Path, index: int, total: int,
            page_root: Optional[Path]) -> Dict[str, Any]:
    text = _page_text(slide)
    counts = _counts(slide)
    relation_tags = _tags_from_text(text, counts, index, total)
    role = _page_role(text, counts, index, total)
    picture_count = counts["picture"] + counts["media"]
    return {
        "id": f"{_safe_stem(deck_path.stem)}:{index + 1:03d}",
        "source": {"deck": deck_path.name, "slide": index + 1},
        "image": _image_path(page_root, deck_path.stem, index),
        "title_candidate": text.split("\n", 1)[0][:80] if text else "",
        "text_excerpt": text[:500],
        "page_role": role,
        "relation_tags": relation_tags,
        "visual_archetypes": _visual_archetypes(counts, text),
        "visual_evidence": {
            "pictures_or_media": picture_count,
            "native_shapes": counts["shape"] + counts["freeform"],
            "groups": counts["group"],
            "text_blocks": counts["textbox"] + counts["placeholder"],
            "element_count": sum(counts.values()),
        },
        "design_decision_status": "heuristic_candidate",
        "review_required": True,
        "retrieval_terms": sorted(set(relation_tags + [role] + _visual_archetypes(counts, text))),
    }


def _vision_annotation(record: Dict[str, Any], client: VisionClient) -> Dict[str, Any]:
    image = record.get("image")
    if not image:
        return {"status": "skipped", "reason": "页面图片不存在"}
    system = (
        "你是演示设计研究员。只分析这张参考页的设计决策，不复述长文本。"
        "返回 JSON，字段必须为：page_role、relation_tags、visual_archetypes、visual_anchor、"
        "design_decisions、evidence_role、material_and_color、do_not_copy。"
        "relation_tags 只能取因果、流程、时间、对比、层级、循环、构成、递进、观点证据、独立列表。"
        "不确定时明确写不确定，不得把推断当事实。"
    )
    try:
        raw = client.chat_vision_json(system, "分析这张页如何让内容成立。", image)
        return {"status": "ok", "analysis": _normalise_vision_analysis(raw), "raw_analysis": raw}
    except Exception as exc:
        return {"status": "error", "reason": str(exc)}


def _normalise_vision_analysis(raw: Dict[str, Any]) -> Dict[str, Any]:
    """把本地模型的自然语言标签保留并归一化，供后续检索和人工审核使用。"""
    value = raw.get("relation_tags", []) if isinstance(raw, dict) else []
    values = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    canonical = []
    for item in values:
        for phrase in re.split(r"[、,，/；;\s]+", str(item)):
            for cue, relation in _VISION_RELATION_MAP.items():
                if cue in phrase and relation not in canonical:
                    canonical.append(relation)

    def as_list(field: str) -> List[str]:
        candidate = raw.get(field, []) if isinstance(raw, dict) else []
        if isinstance(candidate, str):
            return [candidate]
        return [str(item) for item in candidate] if isinstance(candidate, list) else []

    return {
        "page_role": str(raw.get("page_role") or "未确定"),
        "relation_tags": canonical,
        "visual_archetypes": as_list("visual_archetypes"),
        "visual_anchor": str(raw.get("visual_anchor") or "未确定"),
        "design_decisions": as_list("design_decisions"),
        "evidence_role": str(raw.get("evidence_role") or "未确定"),
        "material_and_color": str(raw.get("material_and_color") or "未确定"),
        "do_not_copy": as_list("do_not_copy"),
    }


def _review_queue(records: Iterable[Dict[str, Any]], limit: int = 24) -> List[Dict[str, Any]]:
    """每种关系和视觉原型优先抽取一张证据丰富的候选页，供人工确认。"""
    seen = set()
    ranked = sorted(records, key=lambda item: (
        item["visual_evidence"]["pictures_or_media"] * 8
        + item["visual_evidence"]["native_shapes"]
        + item["visual_evidence"]["groups"] * 2), reverse=True)
    queue = []
    for item in ranked:
        key = (tuple(item["relation_tags"]), tuple(item["visual_archetypes"]))
        if key in seen:
            continue
        seen.add(key)
        queue.append({
            "page_id": item["id"], "image": item["image"],
            "why_review": "它代表一种候选的信息关系与视觉原型；确认后才能作为金标准。",
            "proposed_tags": item["relation_tags"],
            "proposed_archetypes": item["visual_archetypes"],
        })
        if len(queue) >= limit:
            break
    return queue


def _guide() -> str:
    return """# 参考案例图谱使用说明

本目录不是模板库，也不是把所有参考页混成一个平均色板。每条 `pages` 记录都代表一张真实参考页，记录其候选信息关系、视觉原型、证据密度和可观看的页面图。

## 制作新 PPT 时

1. 先完成新稿的 `page_blueprints.json`，确定本页的 `relation`、`page_goal`、节点和证据。
2. 在 `retrieval_index.json` 中找 `relation`、`page_role` 或 `visual_archetypes` 相近的 3–5 页。
3. 查看这些真实页面图片，归纳它们各自的主视觉、证据作用、文字退让方式、构图节奏和材料感。
4. 原创制作新页面：可以学习决策，不能复制参考页的文字、坐标、图片、色值组合或单页布局。

## 金标准边界

`heuristic_candidate` 是程序根据文本与元素结构得到的候选标签；`vision_candidate` 是本地视觉模型补充过的候选判断。两者都不是设计师意图。只有人工确认或视觉模型分析后再人工确认的页面，才可升级为 `reviewed_reference`。优先处理 `review_queue.json`，每确认一页都补充“为什么这页成立”的设计决策。
"""


def build_reference_atlas(corpus_dir: str, output_dir: str,
                          page_root: Optional[str] = None,
                          use_vision: bool = False,
                          vision_limit: int = 0) -> Dict[str, Any]:
    """以指定语料构建案例图谱；不修改原 PPT。"""
    corpus = Path(corpus_dir).resolve()
    output = Path(output_dir).resolve()
    if not corpus.is_dir():
        raise ValueError(f"训练语料目录不存在：{corpus}")
    output.mkdir(parents=True, exist_ok=True)
    page_dir = Path(page_root).resolve() if page_root else None
    records: List[Dict[str, Any]] = []
    decks: List[Dict[str, Any]] = []
    errors: List[str] = []
    for source in sorted(path for path in corpus.rglob("*") if path.suffix.lower() in _PPT_SUFFIXES):
        try:
            deck = parse_pptx(str(source))
        except Exception as exc:
            errors.append(f"{source.name}: {type(exc).__name__}: {exc}")
            continue
        start = len(records)
        for index, slide in enumerate(deck.slides):
            records.append(_record(slide, source, index, len(deck.slides), page_dir))
        decks.append({"file": source.name, "slide_count": len(deck.slides), "record_start": start, "record_end": len(records)})

    vision_attempted = 0
    vision_succeeded = 0
    config = load_config()
    if use_vision and vision_limit > 0 and is_configured(config):
        client = VisionClient(config["base_url"], config.get("api_key", ""), config["model"])
        records_by_id = {record["id"]: record for record in records}
        candidate_ids = [item["page_id"] for item in _review_queue(records, max(vision_limit, 1))]
        candidates = [records_by_id[item_id] for item_id in candidate_ids if records_by_id[item_id].get("image")]
        for record in candidates[:vision_limit]:
            record["vision_annotation"] = _vision_annotation(record, client)
            vision_attempted += 1
            vision_succeeded += record["vision_annotation"].get("status") == "ok"
            if record["vision_annotation"].get("status") == "ok":
                record["design_decision_status"] = "vision_candidate"

    # 反向索引使 Agent 无需读完整语料即可定位可借鉴案例。
    index: Dict[str, List[str]] = {}
    for record in records:
        for term in record["retrieval_terms"]:
            index.setdefault(term, []).append(record["id"])
    atlas = {
        "version": ATLAS_VERSION,
        "corpus_dir": str(corpus),
        "page_root": str(page_dir) if page_dir else None,
        "deck_count": len(decks),
        "page_count": len(records),
        "decks": decks,
        "pages": records,
        "ingest_errors": errors,
        "vision": {
            "requested": use_vision, "attempted": vision_attempted, "succeeded": vision_succeeded,
            "model": config.get("model", "") if vision_attempted else None,
        },
    }
    (output / "atlas.json").write_text(json.dumps(atlas, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "retrieval_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "review_queue.json").write_text(json.dumps(_review_queue(records), ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "atlas_guide.md").write_text(_guide(), encoding="utf-8")
    return {"output_dir": str(output), "deck_count": len(decks), "page_count": len(records), "ingest_errors": errors, "vision_attempted": vision_attempted, "vision_succeeded": vision_succeeded}


def retrieve_reference_pages(atlas: Dict[str, Any], page_blueprint: Dict[str, Any], top_k: int = 5) -> List[Dict[str, Any]]:
    """按新页蓝图检索参考页；得分是可解释的筛选，不冒充视觉相似度模型。"""
    relation = str(page_blueprint.get("relation") or "")
    role = str(page_blueprint.get("page_role") or "")
    wanted = set(page_blueprint.get("visual_archetypes") or [])
    scored = []
    for record in atlas.get("pages") or []:
        # 新页已经有明确关系时，不能因为“这页图片多”就检索到无关案例。
        # 关系匹配是教学设计迁移的门槛，视觉丰富度只用于同类案例排序。
        if relation and relation not in record.get("relation_tags", []):
            continue
        score = 0
        score += 8 if relation and relation in record.get("relation_tags", []) else 0
        score += 4 if role and role == record.get("page_role") else 0
        score += 3 * len(wanted.intersection(record.get("visual_archetypes") or []))
        score += min(3, int((record.get("visual_evidence") or {}).get("pictures_or_media", 0)))
        if score:
            scored.append((score, record))
    return [record for _score, record in sorted(scored, key=lambda item: item[0], reverse=True)[:top_k]]
