"""
template_engine —— 模板合同（template contract）能力。

对外 API：
    build_template_contract(blueprint) -> dict
        由蓝图推导"固定元素 + 可填槽位"的模板合同，是 Skill 与网页制作
        必须遵守的硬约束（写入 references/template_contract.json）。

说明：
    原 quality.py（evaluate_page_plan：页面计划验收）在重构后已无任何调用方，
    作为被取代的第二代能力归档到 legacy/src/template_engine_quality.py，
    需要时可按 legacy/README.md 的说明还原。
"""

from .contract import build_template_contract

__all__ = ["build_template_contract"]
