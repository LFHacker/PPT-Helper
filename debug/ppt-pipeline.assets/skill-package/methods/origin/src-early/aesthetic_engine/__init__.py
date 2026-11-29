"""把一组参考 PPT 转化为可供 Agent 学习的设计师美学 Skill。"""

from .engine import build_aesthetic_skill, get_default_aesthetic_output_dir
from .delivery_audit import audit_delivery_pptx
from .shadow_training import DEFAULT_TRAINING_OUTPUT_DIR, run_shadow_training

__all__ = ["build_aesthetic_skill", "get_default_aesthetic_output_dir", "audit_delivery_pptx",
           "run_shadow_training", "DEFAULT_TRAINING_OUTPUT_DIR"]
