"""参考案例图谱：把设计师 PPT 的页面决策转为可检索训练语料。"""

from .engine import build_reference_atlas, retrieve_reference_pages

__all__ = ["build_reference_atlas", "retrieve_reference_pages"]
