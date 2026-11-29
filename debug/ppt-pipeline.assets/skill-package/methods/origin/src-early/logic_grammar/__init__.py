"""内容逻辑到视觉表达的可执行合同。

这一层不负责画 PPT，也不替代审美 Skill。它要求制作 Agent 先把文字拆成
可验证的关系，再选择相应的视觉语法，避免把一篇 Word 文档装进一堆卡片。
"""

from .catalog import (
    CATALOG_VERSION,
    get_visual_grammar,
    supported_relation_types,
    visual_grammar_catalog,
)
from .contract import (
    build_agent_workflow_md,
    build_page_blueprint_contract_md,
    build_page_blueprint_schema,
    build_page_blueprint_template,
    validate_page_blueprint,
    validate_page_blueprints,
)
from .artifacts import write_visual_grammar_references

__all__ = [
    "CATALOG_VERSION",
    "build_agent_workflow_md",
    "build_page_blueprint_contract_md",
    "build_page_blueprint_schema",
    "build_page_blueprint_template",
    "get_visual_grammar",
    "supported_relation_types",
    "validate_page_blueprint",
    "validate_page_blueprints",
    "visual_grammar_catalog",
    "write_visual_grammar_references",
]
