"""视觉语法映射表：关系是什么，才决定图形应当是什么。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional

CATALOG_VERSION = 1

# 每种关系的 visual_forms 是允许的视觉骨架，而不是一套可直接套用的模板。
# Agent 仍须根据主题、证据和审美 Skill 决定材质、配色、图像与构图。
_GRAMMARS: List[Dict[str, Any]] = [
    {
        "relation": "causal_chain",
        "label": "因果链",
        "meaning": "一个因素推动、阻碍或引出另一个结果。",
        "language_cues": ["导致", "促成", "因此", "使得", "原因", "结果", "影响"],
        "visual_forms": ["定向箭头链", "分叉因果图", "汇聚因果图"],
        "directions": ["left_to_right", "top_to_bottom", "converging", "branching"],
        "node_range": [2, 6],
        "required_fields": ["edges"],
        "must_show": ["箭头方向", "原因与结果的层级差", "关键转折或汇聚点"],
        "avoid": ["没有方向的并列卡片", "用一条线串起并无因果的事项"],
    },
    {
        "relation": "process_sequence",
        "label": "流程或方法",
        "meaning": "任务按步骤完成，前一步产出支撑下一步。",
        "language_cues": ["首先", "然后", "最后", "步骤", "流程", "经过", "实施"],
        "visual_forms": ["阶段路径", "泳道流程", "步骤带"],
        "directions": ["left_to_right", "top_to_bottom"],
        "node_range": [3, 7],
        "required_fields": ["edges"],
        "must_show": ["起点", "终点", "步骤顺序", "必要的责任或产出"],
        "avoid": ["把无先后关系的要点伪装成流程", "所有步骤同等强调"],
    },
    {
        "relation": "chronological_timeline",
        "label": "时间演进",
        "meaning": "事件、阶段或思想沿时间发生变化。",
        "language_cues": ["时期", "年代", "从", "直到", "演变", "历史", "阶段"],
        "visual_forms": ["横向时间轴", "阶段带", "转折路径"],
        "directions": ["left_to_right", "top_to_bottom"],
        "node_range": [3, 7],
        "required_fields": ["time_markers"],
        "must_show": ["连续时间轴", "时期或年份", "转折节点"],
        "avoid": ["四张等大的时期卡片加一根装饰线", "没有时间信息的伪时间轴"],
    },
    {
        "relation": "comparison",
        "label": "对比与辨析",
        "meaning": "两到四个对象围绕同一维度存在异同或张力。",
        "language_cues": ["相比", "不同", "相同", "区别", "一方面", "另一方面", "对照"],
        "visual_forms": ["对照矩阵", "镜像双栏", "共同问题加差异分区"],
        "directions": ["left_right", "matrix"],
        "node_range": [2, 4],
        "required_fields": ["comparison_axes"],
        "must_show": ["共享比较维度", "差异", "必要时的共同点或交集"],
        "avoid": ["两列不共享比较轴的普通列表", "只换颜色而没有对照关系"],
    },
    {
        "relation": "hierarchy",
        "label": "层级与归属",
        "meaning": "上位概念统摄下位概念，或组织存在明确的隶属关系。",
        "language_cues": ["包括", "由…构成", "分为", "属于", "层级", "体系"],
        "visual_forms": ["树状图", "金字塔", "嵌套框架"],
        "directions": ["top_to_bottom", "inside_out"],
        "node_range": [3, 9],
        "required_fields": ["edges"],
        "must_show": ["父子关系", "层级深度", "同层项目的一致性"],
        "avoid": ["把重要性、时间和层级混在同一棵树中", "超过三层而没有分页"],
    },
    {
        "relation": "cycle_feedback",
        "label": "循环与反馈",
        "meaning": "过程会回到起点，形成反复、迭代或反馈机制。",
        "language_cues": ["循环", "反复", "反馈", "迭代", "闭环", "相互作用"],
        "visual_forms": ["环形闭环", "螺旋迭代", "双向反馈图"],
        "directions": ["clockwise", "counter_clockwise", "bidirectional"],
        "node_range": [3, 6],
        "required_fields": ["edges"],
        "must_show": ["闭合回路", "箭头方向", "反馈如何改变下一轮"],
        "avoid": ["把一次性的顺序流程画成圆环", "圆环中没有任何反馈含义"],
    },
    {
        "relation": "composition",
        "label": "构成与系统",
        "meaning": "多个部分共同构成一个整体，强调组成、支撑或协同。",
        "language_cues": ["构成", "要素", "组成", "系统", "支撑", "共同"],
        "visual_forms": ["中心辐射", "拼合结构", "同心层", "系统地图"],
        "directions": ["radial", "inside_out", "network"],
        "node_range": [3, 7],
        "required_fields": ["center_node"],
        "must_show": ["整体中心或边界", "组成部分", "各部分与整体的关系"],
        "avoid": ["把彼此独立的列表硬塞进中心辐射图", "所有部分比核心更抢眼"],
    },
    {
        "relation": "progression",
        "label": "递进与路径",
        "meaning": "能力、程度、优先级或状态沿单一方向提升、收敛或筛选。",
        "language_cues": ["逐步", "提升", "由低到高", "递进", "筛选", "路径", "阶段目标"],
        "visual_forms": ["阶梯图", "漏斗", "成长路径", "成熟度阶梯"],
        "directions": ["bottom_to_top", "left_to_right", "narrowing"],
        "node_range": [3, 6],
        "required_fields": ["progression_metric"],
        "must_show": ["递进方向", "度量或成熟度依据", "终点状态"],
        "avoid": ["没有高低或筛选依据的装饰阶梯", "把普通时间顺序误做成能力递进"],
    },
    {
        "relation": "claim_evidence",
        "label": "观点与证据",
        "meaning": "一个中心结论由事实、原文、数据、案例或图像证据支撑。",
        "language_cues": ["表明", "证明", "依据", "数据", "案例", "证据", "说明"],
        "visual_forms": ["中心论点加证据注释", "证据卡与索引线", "引文或数据主视觉"],
        "directions": ["converging", "annotated"],
        "node_range": [2, 5],
        "required_fields": ["center_node", "evidence"],
        "must_show": ["中心结论", "可核验的证据来源", "证据如何支撑结论"],
        "avoid": ["把抽象形状当证据", "图片只作装饰却不说明其证明什么"],
    },
    {
        "relation": "independent_list",
        "label": "独立并列信息",
        "meaning": "项目只需被逐项阅读，不存在可视化的因果、层级、时间或对比关系。",
        "language_cues": ["注意事项", "材料", "清单", "特点", "包含以下"],
        "visual_forms": ["有节奏的短列表", "注释式清单", "小型目录"],
        "directions": ["top_to_bottom", "grid"],
        "node_range": [2, 5],
        "required_fields": [],
        "must_show": ["明确分组", "阅读顺序", "少量且独立的条目"],
        "avoid": ["为显得高级硬加箭头、环形或金字塔", "超过五条仍不分组"],
    },
]


def visual_grammar_catalog() -> Dict[str, Any]:
    """返回可安全序列化的映射表副本。"""
    return {"version": CATALOG_VERSION, "grammars": deepcopy(_GRAMMARS)}


def supported_relation_types() -> List[str]:
    return [item["relation"] for item in _GRAMMARS]


def get_visual_grammar(relation: str) -> Optional[Dict[str, Any]]:
    for item in _GRAMMARS:
        if item["relation"] == relation:
            return deepcopy(item)
    return None
