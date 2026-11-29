"""把本项目的审美决策层接入 PPT Master 的 SVG→PPTX 制作层。"""

from .engine import (
    build_fusion_workspace,
    export_fusion_workspace,
    validate_ppt_master_runtime,
)

__all__ = [
    "build_fusion_workspace",
    "export_fusion_workspace",
    "validate_ppt_master_runtime",
]
