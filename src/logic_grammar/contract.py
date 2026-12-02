"""页面蓝图合同及其离线校验。

合同的关键约束是：在生成页面之前描述关系与阅读路径，但不写 x/y 坐标，
以避免重新落回“记录参考页位置”的旧路线。
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Tuple

from .catalog import CATALOG_VERSION, get_visual_grammar, supported_relation_types

_REQUIRED = ("page_id", "page_goal", "core_message", "relation", "visual_form", "nodes")
_NODE_ROLES = {"cause", "effect", "step", "stage", "item", "parent", "child", "claim", "evidence", "center", "comparison_subject"}


def build_page_blueprint_template() -> Dict[str, Any]:
    return {
        "page_id": 1,
        "page_goal": "用一句话说明本页要让观众理解什么。",
        "core_message": "观众离开本页后应记住的结论。",
        "relation": "causal_chain",
        "visual_form": "定向箭头链",
        "reading_direction": "left_to_right",
        "nodes": [
            {"id": "n1", "label": "原因", "role": "cause", "importance": "support"},
            {"id": "n2", "label": "结果", "role": "effect", "importance": "primary"},
        ],
        "edges": [{"from": "n1", "to": "n2", "label": "推动"}],
        "evidence": [],
        "visual_anchor": "本页最有说服力的图片、原文、数据或关系图。",
        "style_intent": "只描述情绪、材质和轻重，不写参考页坐标。",
        "anti_patterns": ["不要把节点做成没有方向的普通卡片。"],
    }


def build_page_blueprint_schema() -> Dict[str, Any]:
    """返回供 Agent 与外部工具阅读的 JSON Schema，不依赖 jsonschema 包。"""
    node = {
        "type": "object",
        "required": ["id", "label", "role"],
        "properties": {
            "id": {"type": "string", "minLength": 1},
            "label": {"type": "string", "minLength": 1, "maxLength": 28},
            "role": {"type": "string", "enum": sorted(_NODE_ROLES)},
            "importance": {"type": "string", "enum": ["primary", "support", "context"]},
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "PPT 页面视觉语法蓝图",
        "type": "object",
        "required": list(_REQUIRED),
        "properties": {
            "page_id": {"oneOf": [{"type": "integer", "minimum": 1}, {"type": "string", "minLength": 1}]},
            "page_goal": {"type": "string", "minLength": 4, "maxLength": 80},
            "core_message": {"type": "string", "minLength": 4, "maxLength": 100},
            "relation": {"type": "string", "enum": supported_relation_types()},
            "visual_form": {"type": "string", "minLength": 2},
            "reading_direction": {"type": "string"},
            "nodes": {"type": "array", "minItems": 2, "maxItems": 9, "items": node},
            "edges": {"type": "array", "items": {"type": "object"}},
            "time_markers": {"type": "array", "items": {"type": "string"}},
            "comparison_axes": {"type": "array", "items": {"type": "string"}},
            "center_node": {"type": "string"},
            "progression_metric": {"type": "string"},
            "evidence": {"type": "array", "items": {"type": "object"}},
            "visual_anchor": {"type": "string"},
            "style_intent": {"type": "string"},
            "anti_patterns": {"type": "array", "items": {"type": "string"}},
        },
        "additionalProperties": True,
    }


def _string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_page_blueprint(blueprint: Dict[str, Any]) -> Dict[str, Any]:
    """检验一页是否先完成逻辑表达设计，再进入美术制作。"""
    errors: List[str] = []
    warnings: List[str] = []
    if not isinstance(blueprint, dict):
        return {"ok": False, "errors": ["页面蓝图必须是 JSON 对象。"], "warnings": []}
    for key in _REQUIRED:
        value = blueprint.get(key)
        if key == "nodes":
            if not isinstance(value, list):
                errors.append("nodes 必须是节点数组。")
        elif key == "page_id":
            if value in (None, ""):
                errors.append("缺少 page_id。")
        elif not _string(value):
            errors.append(f"缺少或为空：{key}。")

    relation = blueprint.get("relation")
    grammar = get_visual_grammar(relation) if isinstance(relation, str) else None
    if relation and grammar is None:
        errors.append(f"未知 relation：{relation}。请使用映射表中的关系类型。")
    if grammar:
        forms = grammar["visual_forms"]
        if blueprint.get("visual_form") not in forms:
            errors.append(
                f"{relation} 不能使用“{blueprint.get('visual_form')}”；可选：{', '.join(forms)}。")
        direction = blueprint.get("reading_direction")
        if direction not in grammar["directions"]:
            errors.append(f"{relation} 的 reading_direction 必须是：{', '.join(grammar['directions'])}。")

    nodes = blueprint.get("nodes")
    if isinstance(nodes, list):
        if grammar:
            low, high = grammar["node_range"]
            if not low <= len(nodes) <= high:
                errors.append(f"{relation} 需要 {low}–{high} 个节点，当前为 {len(nodes)} 个。")
        ids: List[str] = []
        primary = 0
        for index, node in enumerate(nodes, 1):
            if not isinstance(node, dict):
                errors.append(f"第 {index} 个节点必须是对象。")
                continue
            node_id, label, role = node.get("id"), node.get("label"), node.get("role")
            if not _string(node_id) or not _string(label) or not _string(role):
                errors.append(f"第 {index} 个节点必须包含 id、label、role。")
            elif node_id in ids:
                errors.append(f"节点 id 重复：{node_id}。")
            else:
                ids.append(node_id)
            if role not in _NODE_ROLES:
                errors.append(f"第 {index} 个节点 role 不合法：{role}。")
            if len(str(label or "")) > 28:
                warnings.append(f"节点“{label}”超过 28 字，建议拆页或改为注释。")
            primary += node.get("importance") == "primary"
        if primary == 0:
            warnings.append("没有 primary 节点；请明确页面的第一视觉重心。")

        # 关系字段不能只是“有一个数组”：箭头、中心与时间必须真实落在
        # 已声明的节点上，否则 Agent 仍可能画出漂亮但不讲逻辑的空图。
        if grammar and "edges" in grammar["required_fields"]:
            edges = blueprint.get("edges")
            if isinstance(edges, list):
                for edge_index, edge in enumerate(edges, 1):
                    if not isinstance(edge, dict) or not _string(edge.get("from")) or not _string(edge.get("to")):
                        errors.append(f"第 {edge_index} 条关系边必须包含 from 与 to。")
                        continue
                    if edge["from"] not in ids or edge["to"] not in ids:
                        errors.append(f"第 {edge_index} 条关系边引用了不存在的节点。")
                    if edge["from"] == edge["to"] and relation != "cycle_feedback":
                        errors.append(f"第 {edge_index} 条关系边不能连接节点自身。")
        center = blueprint.get("center_node")
        if grammar and "center_node" in grammar["required_fields"] and center not in ids:
            errors.append("center_node 必须引用一个已声明节点的 id。")
        if grammar and "time_markers" in grammar["required_fields"]:
            markers = blueprint.get("time_markers")
            if isinstance(markers, list) and len(markers) != len(nodes):
                warnings.append("time_markers 数量与节点不一致；请明确哪些节点属于同一时期。")
        if grammar and "comparison_axes" in grammar["required_fields"]:
            axes = blueprint.get("comparison_axes")
            if isinstance(axes, list) and not all(_string(axis) for axis in axes):
                errors.append("comparison_axes 中不能有空的比较维度。")

    if grammar:
        for field in grammar["required_fields"]:
            value = blueprint.get(field)
            if not value:
                errors.append(f"{relation} 缺少必填关系字段：{field}。")
        if relation != "independent_list" and not _string(blueprint.get("visual_anchor")):
            warnings.append("没有 visual_anchor；复杂页面应指定证据、图像或关系图作为视觉主角。")
        if relation == "claim_evidence" and not blueprint.get("evidence"):
            errors.append("观点与证据页必须给出 evidence，不能用装饰图形代替证据。")

    forbidden_keys = {"x", "y", "left", "top", "width", "height", "coordinates"}
    geometry_keys = forbidden_keys.intersection(blueprint)
    if geometry_keys:
        errors.append("页面蓝图不得预先写坐标或尺寸：" + ", ".join(sorted(geometry_keys)) + "。")
    return {"ok": not errors, "errors": errors, "warnings": warnings}


def validate_page_blueprints(document: Dict[str, Any]) -> Dict[str, Any]:
    """检验 `{"pages": [...]}` 文件，并检查页码重复。"""
    if not isinstance(document, dict) or not isinstance(document.get("pages"), list):
        return {"ok": False, "errors": ["顶层 JSON 必须包含 pages 数组。"], "warnings": [], "pages": []}
    page_results = []
    errors: List[str] = []
    warnings: List[str] = []
    page_ids = set()
    for index, page in enumerate(document["pages"], 1):
        result = validate_page_blueprint(page)
        page_id = page.get("page_id", index) if isinstance(page, dict) else index
        if page_id in page_ids:
            result["errors"].append(f"page_id 重复：{page_id}。")
            result["ok"] = False
        page_ids.add(page_id)
        page_results.append({"page_id": page_id, **result})
        errors.extend(f"第 {page_id} 页：{item}" for item in result["errors"])
        warnings.extend(f"第 {page_id} 页：{item}" for item in result["warnings"])
    return {"ok": not errors, "errors": errors, "warnings": warnings, "pages": page_results}


def build_page_blueprint_contract_md() -> str:
    return """# 页面视觉语法蓝图合同

在制作任何页面之前，必须把原稿拆成 `page_blueprints.json`。这不是 PPT 的坐标说明书，而是“这一页如何让人看见逻辑”的设计合同。

## 强制顺序

1. 读原稿，确定每页唯一的 `page_goal` 与 `core_message`。
2. 在 `visual_grammar_catalog.json` 选择一个且仅一个主 `relation`。
3. 选择该关系允许的 `visual_form` 和 `reading_direction`，填入节点、边、比较轴、时间点或证据。
4. 运行 `python scripts/validate_page_blueprints.py references/page_blueprints.json`。
5. 只有校验通过，才能开始选择图片、颜色、字体和制作页面。

## 关键限制

- 不得用 `independent_list` 逃避真实存在的因果、时间、对比或层级关系。
- 不得把无关的并列事项伪装成箭头链、闭环或金字塔。
- 蓝图不得写参考页的 x/y 坐标、尺寸或固定模板位置；美术与布局在逻辑成立后再决定。
- 每页只有一个主视觉语法。若同时有两种核心关系，拆为两页。
- 图形必须承担关系表达。删掉箭头、包裹、轴线或连接后关系仍然完全成立时，该图形只是装饰，应重做。

JSON 结构见 `page_blueprint.schema.json`，可从 `page_blueprint.example.json` 复制开始。
"""


def build_agent_workflow_md() -> str:
    return """# 从文字到图形的工作流

先判断内容关系，再选择视觉表达，最后才做美术设计。请勿直接把段落拆成多个文本框。

| 内容关系 | 优先视觉表达 | 何时用列表 |
| --- | --- | --- |
| 因果、影响、机制 | 定向箭头链、分叉或汇聚 | 没有因果时才用 |
| 步骤、方法、流程 | 阶段路径、泳道、步骤带 | 步骤不具顺序时才用 |
| 历史、发展、阶段 | 时间轴、阶段带、转折路径 | 没有时间标记时才用 |
| 异同、立场、方案 | 对照矩阵、镜像双栏 | 项目不共享比较维度时才用 |
| 归属、分类、体系 | 树状图、金字塔、嵌套 | 没有父子关系时才用 |
| 循环、反馈、迭代 | 环形闭环、螺旋、双向反馈 | 没有回路时才用 |
| 构成、系统、支撑 | 中心辐射、同心层、系统地图 | 项目不共同构成整体时才用 |
| 递进、筛选、成熟度 | 阶梯、漏斗、成长路径 | 没有高低或筛选依据时才用 |
| 观点与事实支撑 | 论点加证据、索引线、数据主视觉 | 没有证据链时才用 |
| 纯独立事项 | 有节奏的短列表 | 仅限无可视化关系的信息 |

美学 Skill 只决定这张关系图看起来像谁的设计；视觉语法决定它是否讲清了内容。两者不得互相替代。
"""
