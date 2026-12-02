# -*- coding: utf-8 -*-
"""
client.py —— vision_critic：视觉大模型客户端（OpenAI 兼容多模态）

功能：
    封装对 OpenAI 兼容 chat/completions 端点的**多模态**调用：
        - encode_image_base64()：本地图片编码为 base64 data URL；
        - chat_vision()：system 文本 + 用户文本 + 一张图片，返回模型回复。
    复用通用 JSON 容错解析（src.llm_json.parse_llm_json）与异常类型
    （LlmError），保证全项目"让 AI 产出 JSON"的环节解析风格一致。

说明：
    视觉端点通过 config.py 管理；本模块只负责网络调用与图片编码，
    看图与批评逻辑见同模块 critic.py。
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List

from ..llm_json import LlmError, parse_llm_json  # noqa: F401

# 聊天补全路径（拼接在 base_url 之后，兼容 /v1 与不带 /v1 的端点）
_CHAT_COMPLETIONS_PATH: str = "/chat/completions"
# 请求超时（秒）：视觉模型生成较慢，默认给足时间
_DEFAULT_TIMEOUT: int = 120


def encode_image_base64(image_path: str) -> str:
    """
    将本地图片编码为 base64 字符串（data URL 的 data 部分）。

    说明：
        OpenAI 兼容多模态接口以 image_url 形式接收图片；本地文件需先
        读取字节并 base64 编码，再拼成 data:image/png;base64,xxx 的 URL。

    参数：
        image_path (str): 图片文件绝对路径。

    返回值：
        str: base64 编码的图片数据（不含 data: 前缀）。

    异常：
        FileNotFoundError: 图片文件不存在。
    """
    img = Path(image_path)
    if not img.exists():
        raise FileNotFoundError(f"图片不存在：{img}")
    return base64.b64encode(img.read_bytes()).decode("ascii")


class VisionClient:
    """
    OpenAI 兼容视觉大模型客户端。

    说明：
        用标准库 urllib 直接 POST /chat/completions，不引入第三方 SDK；
        图片以 data URL 形式内嵌在 content 数组中；api_key 为空（本地
        端点如 Ollama）时省略 Authorization 头。

    属性：
        base_url (str): API 服务地址。
        api_key (str): API 密钥。
        model (str): 模型名。
        timeout (int): 请求超时秒数。
    """

    def __init__(self, base_url: str, api_key: str, model: str,
                 timeout: int = _DEFAULT_TIMEOUT) -> None:
        """
        初始化客户端。

        参数：
            base_url (str): API 服务地址（如 https://dashscope.aliyuncs.com/compatible-mode/v1）。
            api_key (str): API 密钥（本地端点可为空）。
            model (str): 视觉模型名。
            timeout (int): 请求超时秒数（默认 120）。
        """
        self.base_url = str(base_url).rstrip("/")
        self.api_key = str(api_key or "")
        self.model = str(model)
        self.timeout = timeout

    def chat_vision(self, system: str, user_text: str,
                    image_path: str,
                    temperature: float = 0.3) -> str:
        """
        发送「系统指令 + 用户文本 + 一张图片」到视觉模型，返回回复文本。

        说明：
            - temperature 默认取低值（0.3），保证批评输出稳定可复现；
            - 图片以 data URL 内嵌，兼容大多数 OpenAI 兼容视觉端点。

        参数：
            system (str): 系统提示词（角色与输出规范）。
            user_text (str): 用户提示词（要模型分析的问题）。
            image_path (str): 待分析的本地图片绝对路径。
            temperature (float): 采样温度（默认 0.3）。

        返回值：
            str: 模型回复的文本内容。

        异常：
            LlmError: 网络 / 鉴权 / 服务端错误或响应结构异常时抛出。
        """
        # 1. 拼接完整请求地址
        url = self.base_url + _CHAT_COMPLETIONS_PATH
        # 2. 构造多模态消息：文本 + 图片（base64 data URL）
        image_b64 = encode_image_base64(image_path)
        messages: List[Dict] = [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
                ],
            },
        ]
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        # 3. 构造请求头：Content-Type 必须为 JSON；有密钥时带 Bearer 鉴权
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            # 4. 发送请求并读取响应
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            # 4xx/5xx：读取错误详情后抛出（常见 401 鉴权失败 / 429 限流）
            detail = ""
            try:
                detail = exc.read().decode("utf-8")
            except Exception:
                pass
            raise LlmError(f"视觉模型接口返回 HTTP {exc.code}：{detail}") from exc
        except Exception as exc:
            raise LlmError(f"调用视觉模型接口失败：{exc}") from exc
        # 5. 解析响应 JSON 并提取回复文本
        try:
            result = json.loads(body)
            return result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise LlmError(f"视觉模型响应格式异常：{body[:200]}") from exc

    def chat_vision_json(self, system: str, user_text: str,
                         image_path: str,
                         temperature: float = 0.3) -> Dict:
        """
        发送多模态请求并要求返回 JSON，容错解析为字典。

        说明：
            复用 src.llm_json.parse_llm_json 的容错解析
            （剥离 markdown 代码块 / 截取首个 { 到最后一个 }）。

        参数：
            system (str): 系统提示词。
            user_text (str): 用户提示词。
            image_path (str): 待分析的本地图片绝对路径。
            temperature (float): 采样温度（默认 0.3）。

        返回值：
            Dict: 解析后的 JSON 字典（如 {"issues": [...]}）。

        异常：
            LlmError: 无法解析出合法 JSON 时抛出。
        """
        text = self.chat_vision(system, user_text, image_path,
                                temperature=temperature)
        return parse_llm_json(text)


__all__ = ["VisionClient", "encode_image_base64"]
