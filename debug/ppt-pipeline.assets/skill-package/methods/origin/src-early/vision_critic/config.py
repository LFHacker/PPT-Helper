# -*- coding: utf-8 -*-
"""
config.py —— vision_critic：视觉模型接入配置管理

功能：
    管理「看图自省引擎」调用视觉大模型所需的接入配置：
        - base_url：API 服务地址（OpenAI 兼容端点）；
        - api_key ：API 密钥（用户自行提供，本程序不提供任何大模型服务）；
        - model   ：视觉模型名（如 qwen-vl-max / glm-4v / llava / qwen2.5vl 等）。
    提供本地 JSON 配置文件（config/vision_config.json）的读取 / 保存 /
    有效性判断 API。

说明：
    视觉配置与主流程（模板解析 / Skill 生成）完全解耦：二者指向不同端点与
    密钥是常态。未配置视觉模型时，涉及看图的环节（美学 Skill 归纳、交付
    门禁的视觉发现）会自动降级为"仅规则体检"，不阻断主流程产出。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, Optional

# 默认接入配置模板：全部留空，由用户填写视觉模型端点。
# 参考端点（OpenAI 兼容）：
#   - 云端：如 通义千问 qwen-vl-max、智谱 GLM-4V 等厂商的 /v1 地址；
#   - 本地：Ollama（http://localhost:11434/v1，model=llava/qwen2.5vl，api_key 可留空）。
_DEFAULT_CONFIG: Dict[str, str] = {
    "base_url": "",
    "api_key": "",
    "model": "",
}


def get_default_config_path() -> Path:
    """
    计算视觉模型配置文件的默认保存路径。

    规则（与项目其他配置目录规则一致）：
        - 打包环境（sys.frozen 为 True）：取可执行文件所在目录下的
          config/vision_config.json；
        - 开发环境：取项目根目录下的 config/vision_config.json
          （本文件位于 src/vision_critic/config.py，向上三级即项目根目录）。

    返回值：
        Path: 配置文件默认路径。
    """
    if getattr(sys, "frozen", False):
        # 打包后的 exe 所在目录
        base_dir = Path(sys.executable).resolve().parent
    else:
        # 开发环境：src/vision_critic/config.py -> 项目根目录
        base_dir = Path(__file__).resolve().parent.parent.parent
    return base_dir / "config" / "vision_config.json"


def load_config(path: Optional[str] = None) -> Dict[str, str]:
    """
    读取本地视觉模型配置文件。

    说明：
        - 文件不存在或解析失败时返回默认模板（_DEFAULT_CONFIG 的副本），
          保证调用方拿到的字典键完整；
        - 文件存在时读取其中各字段，缺失字段用默认值补齐。

    参数：
        path (Optional[str]): 配置文件路径；为 None 时取默认路径。

    返回值：
        Dict[str, str]: 配置字典，含 base_url / api_key / model 三个键。
    """
    config_path = Path(path) if path else get_default_config_path()
    config: Dict[str, str] = dict(_DEFAULT_CONFIG)
    if config_path.exists():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                # 用默认值补齐缺失字段，保证键完整
                for key in _DEFAULT_CONFIG:
                    config[key] = str(data.get(key) or _DEFAULT_CONFIG[key])
        except Exception:
            # 配置文件损坏时回退到默认模板，不影响程序启动
            pass
    return config


def save_config(config: Dict[str, str], path: Optional[str] = None) -> Path:
    """
    保存视觉模型配置到本地 JSON 文件（自动创建父目录）。

    参数：
        config (Dict[str, str]): 配置字典（base_url / api_key / model）。
        path (Optional[str]): 保存路径；为 None 时取默认路径。

    返回值：
        Path: 实际写入的配置文件路径。
    """
    config_path = Path(path) if path else get_default_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    return config_path


def is_local_endpoint(base_url: str) -> bool:
    """
    判断端点是否为本地服务（Ollama 等，无需密钥）。

    参数：
        base_url (str): API 服务地址。

    返回值：
        bool: True 表示本地端点。
    """
    url = str(base_url or "").lower()
    return "localhost" in url or "127.0.0.1" in url


def is_configured(config: Dict[str, str]) -> bool:
    """
    判断视觉模型配置是否已可用。

    规则：
        - base_url 与 model 必须非空（空则视为未配置视觉模型）；
        - 本地端点（localhost / 127.0.0.1，如 Ollama）允许 api_key 为空；
        - 远程端点必须提供 api_key。

    参数：
        config (Dict[str, str]): 配置字典。

    返回值：
        bool: True 表示可调用视觉模型；False 表示需降级为本地规则批评器。
    """
    if not (config.get("base_url") and config.get("model")):
        return False
    if is_local_endpoint(config.get("base_url", "")):
        return True
    return bool(config.get("api_key"))


__all__ = [
    "get_default_config_path", "load_config", "save_config",
    "is_configured", "is_local_endpoint",
]
