# -*- coding: utf-8 -*-
"""
llm_json.py —— 大模型回复的 JSON 容错解析（全项目通用基础设施）

功能：
    从大模型返回的文本中稳健地提取 JSON 对象，供各"让 AI 产出 JSON"的
    环节共用：
        - parse_llm_json(text)：剥离 markdown 代码块 → 截取 { ... } → 解析；
        - LlmError：统一的调用/解析异常类型，便于上层分类处理。

为什么独立成模块：
    该实现原先位于 `src/direct_generator/llm_client.py`。视觉通道
    （`src/vision_critic/client.py` 与 `critic.py`）复用它做多模态回复解析，
    而 direct_generator 整体属于被取代的第二代"LLM 直填"路线（已归档到
    legacy/）。为保证**活代码不依赖归档目录**，把这份通用解析能力提到
    src/ 顶层，成为视觉通道与任何后续 LLM 集成的公共依赖。

契约：
    - 只接受能解析为 **JSON 对象**（dict）的回复；数组/标量一律报错，
      避免上层拿到意外结构；
    - 解析失败统一抛 LlmError（不抛 json.JSONDecodeError），
      上层只需捕获一种异常类型。
"""

from __future__ import annotations

import json
from typing import Dict


class LlmError(RuntimeError):
    """大模型调用/解析异常：网络失败、鉴权失败、返回格式错误等统一包装。"""


def parse_llm_json(text: str) -> Dict:
    """
    从大模型回复文本中容错解析出 JSON 字典。

    处理步骤：
        1. 剥离 ```json ... ``` / ``` ... ``` 代码块标记；
        2. 截取首个 `{` 到最后一个 `}` 的片段（兼容前后多余说明文字）；
        3. json.loads 解析并校验为对象结构。

    参数：
        text (str): 大模型回复的原始文本。

    返回值：
        Dict: 解析后的 JSON 字典（如 {"title": "...", "bullets": [...]}）。

    异常：
        LlmError: 未包含 JSON、无法解析或解析结果不是对象时抛出。
    """
    raw = (text or "").strip()
    # 1. 剥离 markdown 代码块标记
    if raw.startswith("```"):
        lines = raw.splitlines()
        # 去掉首行（``` 或 ```json）与末行（```）
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
    # 2. 截取首个 { 到最后一个 } 的片段（兼容前后多余说明文字）
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise LlmError(f"大模型未返回 JSON：{text[:200]}")
    fragment = raw[start:end + 1]
    # 3. json.loads 解析
    try:
        data = json.loads(fragment)
    except ValueError as exc:
        raise LlmError(f"大模型返回的 JSON 无法解析：{fragment[:200]}") from exc
    if not isinstance(data, dict):
        raise LlmError("大模型返回的 JSON 不是对象结构")
    return data


__all__ = ["LlmError", "parse_llm_json"]
