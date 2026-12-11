"""k12_tutor 统一 LLM 适配层（模型分级 + 依赖注入 + 结构化重试与降级兜底）。

设计要点：
1. 模型分级：`ModelTier.FAST`（意图路由/轻提示）与 `ModelTier.STRONG`（应用题 Rubric 批改/深研）；
2. 依赖注入：所有教学与改卷服务均接收 `BaseK12LLM`，离线单测直接注入 `MockK12LLM` 实现 0 API 费用；
3. 防翻车兜底：`complete_structured()` 针对结构化 JSON 判分自动重试（默认最多 2 次），
   若仍解析失败，不抛未捕获异常、不静默判 0 分，而是明确返回 `ok=False, needs_human_review=True`。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
import json
import os
import re
from typing import Any, Generic, TypeVar

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


class ModelTier(str, Enum):
    """LLM 能力档位枚举。"""

    FAST = "fast"      # 轻量快模型：意图路由、简短提示、鼓励总结
    STRONG = "strong"  # 强推理模型：应用题 4 步 Rubric 批改、深度探究、出题质检


class LLMResponse(BaseModel):
    """单次 LLM 文本补全返回结果。"""

    content: str
    model: str = ""
    tier: ModelTier = ModelTier.FAST
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class StructuredCallResult(Generic[T]):
    """结构化输出调用结果（内置重试统计与人工复核降级标志）。"""

    ok: bool
    parsed: T | None = None
    raw_text: str = ""
    attempts: int = 1
    needs_human_review: bool = False
    error: str = ""
    model: str = ""


def extract_json_payload(raw_text: str) -> str:
    """从大模型返回文本中尽量稳健地提取 JSON 对象/数组片段。"""
    text = (raw_text or "").strip()
    if not text:
        return ""

    # 1) 优先提取 ```json ... ``` 代码块
    fence = _CODE_FENCE_RE.search(text)
    if fence:
        candidate = fence.group(1).strip()
        if candidate:
            return candidate

    # 2) 如果本身以 { 或 [ 开头，直接尝试
    if (text.startswith("{") and text.endswith("}")) or (text.startswith("[") and text.endswith("]")):
        return text

    # 3) 截取最外层 {...}
    first_obj = text.find("{")
    last_obj = text.rfind("}")
    if first_obj != -1 and last_obj > first_obj:
        return text[first_obj : last_obj + 1]

    # 4) 截取最外层 [...]
    first_arr = text.find("[")
    last_arr = text.rfind("]")
    if first_arr != -1 and last_arr > first_arr:
        return text[first_arr : last_arr + 1]

    return text


class BaseK12LLM(ABC):
    """k12_tutor 统一大模型抽象基类。"""

    @abstractmethod
    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        tier: ModelTier = ModelTier.FAST,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> LLMResponse:
        """同步发起一次对话补全。"""

    def complete_structured(
        self,
        messages: list[dict[str, str]],
        schema: type[T],
        *,
        tier: ModelTier = ModelTier.STRONG,
        max_retries: int = 2,
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ) -> StructuredCallResult[T]:
        """调用 LLM 并严格校验为指定 Pydantic v2 模型；失败自动重试，耗尽后降级标记人工复核。"""
        working_messages = [dict(m) for m in messages]
        last_raw = ""
        last_error = ""
        last_model = ""
        total_attempts = max(1, max_retries + 1)

        for attempt in range(1, total_attempts + 1):
            try:
                resp = self.complete(
                    working_messages,
                    tier=tier,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=True,
                )
                last_raw = resp.content
                last_model = resp.model
            except Exception as exc:
                last_error = f"LLM 调用异常: {exc}"
                if attempt < total_attempts:
                    continue
                return StructuredCallResult(
                    ok=False,
                    parsed=None,
                    raw_text=last_raw,
                    attempts=attempt,
                    needs_human_review=True,
                    error=last_error,
                    model=last_model,
                )

            payload_str = extract_json_payload(last_raw)
            try:
                data = json.loads(payload_str)
                parsed = schema.model_validate(data)
                return StructuredCallResult(
                    ok=True,
                    parsed=parsed,
                    raw_text=last_raw,
                    attempts=attempt,
                    needs_human_review=False,
                    model=last_model,
                )
            except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as exc:
                last_error = f"结构化校验失败: {exc}"
                if attempt < total_attempts:
                    working_messages.append({"role": "assistant", "content": last_raw})
                    working_messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"你的上一条输出无法解析为目标 JSON Schema（错误：{exc}）。"
                                "请只返回一个合法的纯 JSON 对象，不要附加任何解释性文字。"
                            ),
                        }
                    )

        return StructuredCallResult(
            ok=False,
            parsed=None,
            raw_text=last_raw,
            attempts=total_attempts,
            needs_human_review=True,
            error=last_error,
            model=last_model,
        )


class OpenAIK12LLM(BaseK12LLM):
    """基于 OpenAI 兼容协议（支持 DashScope / OpenAI / DeepSeek 等）的模型分级实现。"""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        fast_model: str | None = None,
        strong_model: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        load_dotenv()
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL")
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        default_model = os.getenv("OPENAI_DEFAULT_MODEL") or "gpt-4o-mini"
        self.fast_model = fast_model or os.getenv("K12_FAST_MODEL") or os.getenv("OPENAI_FAST_MODEL") or default_model
        self.strong_model = (
            strong_model or os.getenv("K12_STRONG_MODEL") or os.getenv("OPENAI_STRONG_MODEL") or default_model
        )

        if not self.api_key:
            raise ValueError("未找到大模型 API Key，请检查 .env 中的 OPENAI_API_KEY 或改用 MockK12LLM 离线运行")

        self._client = OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=timeout)

    def resolve_model(self, tier: ModelTier) -> str:
        return self.strong_model if tier == ModelTier.STRONG else self.fast_model

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        tier: ModelTier = ModelTier.FAST,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> LLMResponse:
        model_name = self.resolve_model(tier)
        kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        try:
            resp = self._client.chat.completions.create(**kwargs)
        except Exception:
            # 某些 OpenAI 兼容网关不支持 response_format=json_object，自动降级为纯文本重试一次
            if json_mode:
                kwargs.pop("response_format", None)
                resp = self._client.chat.completions.create(**kwargs)
            else:
                raise

        choice = resp.choices[0]
        content = choice.message.content or ""
        usage = getattr(resp, "usage", None)
        return LLMResponse(
            content=content,
            model=model_name,
            tier=tier,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
        )


@dataclass
class MockCallRecord:
    """记录 MockK12LLM 收到的调用明细，便于单测断言模型分级与重试次数。"""

    messages: list[dict[str, str]]
    tier: ModelTier
    temperature: float
    json_mode: bool


class MockK12LLM(BaseK12LLM):
    """0 API 费用离线测试用 Fake/Mock LLM。

    支持三种配置方式（优先级从高到低）：
    1. `responder`: 自定义函数 `(messages, tier) -> str`
    2. `responses`: 预置回复列表（按调用顺序依次弹出，用完后回落到最后一个）
    3. `default_response`: 固定兜底字符串
    """

    def __init__(
        self,
        responses: list[str | Exception] | None = None,
        *,
        responder: Callable[[list[dict[str, str]], ModelTier], str] | None = None,
        default_response: str = "{}",
    ) -> None:
        self._responses: list[str | Exception] = list(responses or [])
        self._responder = responder
        self._default_response = default_response
        self.calls: list[MockCallRecord] = []

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        tier: ModelTier = ModelTier.FAST,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> LLMResponse:
        self.calls.append(
            MockCallRecord(
                messages=[dict(m) for m in messages],
                tier=tier,
                temperature=temperature,
                json_mode=json_mode,
            )
        )
        if self._responder is not None:
            text = self._responder(messages, tier)
        elif self._responses:
            item = self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]
            if isinstance(item, Exception):
                raise item
            text = item
        else:
            text = self._default_response

        return LLMResponse(
            content=text,
            model=f"mock-{tier.value}",
            tier=tier,
        )


def build_default_llm(*, allow_none: bool = False) -> BaseK12LLM | None:
    """尝试从 `.env` 构建默认 OpenAIK12LLM；无 API Key 时按 `allow_none` 决定返回 None 或抛错。"""
    load_dotenv()
    if not os.getenv("OPENAI_API_KEY"):
        if allow_none:
            return None
        raise ValueError("未配置 OPENAI_API_KEY，请先配置 .env 或传入自定义 BaseK12LLM / MockK12LLM")
    return OpenAIK12LLM()
