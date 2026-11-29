# -*- coding: utf-8 -*-
"""
src/vision_critic —— 视觉模型接入（多模态看图）能力

功能：
    提供"把渲染出的逐页 PNG 交给视觉大模型看图"的基础设施，
    供美学 Skill 构建（aesthetic_engine.engine）与交付门禁
    （aesthetic_engine.delivery_audit）使用：未配置视觉模型时自动降级，
    不影响主流程产出。

子模块：
    config  —— 视觉模型接入配置管理（config/vision_config.json）；
    client  —— OpenAI 兼容多模态客户端（图片 base64 内嵌调用）。

对外 API：
    load_config() / save_config() / is_configured() / get_default_config_path()
    VisionClient                      —— 多模态客户端
    encode_image_base64(image_path)   —— 本地图片转 base64 data 部分

说明：
    原 critic.py（VisionCritic 看图批评器 + 本地像素降级）只被已取代的
    ppt_refine 自省闭环使用，随该闭环一并归档到
    legacy/src/vision_critic_critic.py（见 legacy/README.md）。
"""

from .config import (  # noqa: F401
    get_default_config_path,
    is_configured,
    load_config,
    save_config,
)
from .client import VisionClient, encode_image_base64  # noqa: F401

__all__ = [
    # 配置
    "get_default_config_path", "load_config", "save_config", "is_configured",
    # 客户端
    "VisionClient", "encode_image_base64",
]
