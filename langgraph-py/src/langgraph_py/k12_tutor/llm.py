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
import threading
import time
from typing import Any, Generic, TypeVar

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)

# 主备模型默认路由：Gemini 免费层优先 -> 阿里云百炼 Qwen 兜底 -> 通用 OpenAI 兼容端点兜底
GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_GEMINI_FAST_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_STRONG_MODEL = "gemini-3.5-flash"

DASHSCOPE_OPENAI_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_QWEN_FAST_MODEL = "qwen-turbo"
DEFAULT_QWEN_STRONG_MODEL = "qwen-plus"


class ModelTier(str, Enum):
    """LLM 能力档位枚举。"""

    FAST = "fast"      # 轻量快模型：意图路由、简短提示、鼓励总结
    STRONG = "strong"  # 强推理模型：应用题 4 步 Rubric 批改、深度探究、出题质检


class LLMResponse(BaseModel):
    """单次 LLM 文本补全返回结果。"""

    content: str
    model: str = ""
    provider: str = ""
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
        messages: list[dict[str, Any]],
        *,
        tier: ModelTier = ModelTier.FAST,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> LLMResponse:
        """同步发起一次对话补全（兼容纯文本与 OpenAI 多模态 content blocks）。"""

    def complete_multimodal(
        self,
        messages: list[dict[str, Any]],
        *,
        tier: ModelTier = ModelTier.STRONG,
        temperature: float = 0.1,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> LLMResponse:
        """多模态对话补全入口（支持 image_url / input_audio 内容块）。"""
        return self.complete(
            messages,
            tier=tier,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=json_mode,
        )

    def complete_structured(
        self,
        messages: list[dict[str, Any]],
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
    """基于 OpenAI 兼容协议（支持 Gemini / DashScope Qwen / OpenAI / DeepSeek 等）的模型分级实现。"""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        fast_model: str | None = None,
        strong_model: str | None = None,
        provider_name: str = "openai",
        timeout: float = 60.0,
    ) -> None:
        load_dotenv()
        self.provider_name = provider_name
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL")
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        default_model = os.getenv("OPENAI_DEFAULT_MODEL") or "gpt-4o-mini"
        self.fast_model = fast_model or os.getenv("K12_FAST_MODEL") or os.getenv("OPENAI_FAST_MODEL") or default_model
        self.strong_model = (
            strong_model or os.getenv("K12_STRONG_MODEL") or os.getenv("OPENAI_STRONG_MODEL") or default_model
        )

        if not self.api_key:
            raise ValueError("未找到大模型 API Key，请检查 .env 中的 GEMINI_API_KEY / DASHSCOPE_API_KEY / OPENAI_API_KEY")

        self._client = OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=timeout)

    def resolve_model(self, tier: ModelTier) -> str:
        return self.strong_model if tier == ModelTier.STRONG else self.fast_model

    def describe(self) -> str:
        return f"{self.provider_name}（fast={self.fast_model} / strong={self.strong_model}）"

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tier: ModelTier = ModelTier.FAST,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> LLMResponse:
        model_name = self.resolve_model(tier)
        effective_max_tokens = max(int(max_tokens), 1024) if self.provider_name == "gemini" else int(max_tokens)
        kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if self.provider_name == "gemini":
            # 防止 Gemini 思考模型在长结构化 JSON 上耗时 60s+，将 reasoning_effort 设为 low 提速 10~15 倍
            kwargs["reasoning_effort"] = os.getenv("GEMINI_REASONING_EFFORT", "low").strip() or "low"

        try:
            resp = self._client.chat.completions.create(**kwargs)
        except Exception:
            # 某些 OpenAI 兼容网关不支持 response_format 或 reasoning_effort，自动降级重试一次
            if json_mode or "reasoning_effort" in kwargs:
                kwargs.pop("response_format", None)
                kwargs.pop("reasoning_effort", None)
                resp = self._client.chat.completions.create(**kwargs)
            else:
                raise

        choice = resp.choices[0]
        content = (choice.message.content or "").strip()
        if not content:
            raise RuntimeError(f"{self.provider_name}({model_name}) 返回空响应")
        usage = getattr(resp, "usage", None)
        return LLMResponse(
            content=content,
            model=model_name,
            provider=self.provider_name,
            tier=tier,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
        )


def _is_rate_limit_error(exc: Exception) -> bool:
    """识别 429 / RESOURCE_EXHAUSTED / 限流类异常以触发短冷却熔断。"""
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in ("429", "resource_exhausted", "rate limit", "too many requests", "quota exceeded")
    )


class FallbackK12LLM(BaseK12LLM):
    """多引擎自动降级路由器（支持 429 冷却熔断器 + 调用统计，适配海外 Gemini 优先与国内百炼主力模式）。

    任意主引擎发生超时、限流（429）、鉴权或空响应异常时，自动无缝切换至下一顺位引擎；
    触发 429 限流时进入短冷却窗口（默认 60 秒），期间请求直走兜底引擎、不再重复等报错。
    """

    def __init__(
        self,
        providers: list[tuple[str, BaseK12LLM]],
        *,
        cooldown_seconds: float = 60.0,
    ) -> None:
        if not providers:
            raise ValueError("FallbackK12LLM 至少需要一个可用 provider")
        self.providers = list(providers)
        self.cooldown_seconds = max(0.0, float(cooldown_seconds))
        self._lock = threading.RLock()
        self._cooldown_until: dict[str, float] = {}
        self._call_counts: dict[str, int] = {name: 0 for name, _ in self.providers}
        self._error_counts: dict[str, int] = {name: 0 for name, _ in self.providers}
        self.last_used_provider: str = ""
        self.last_error: str = ""
        self.fallback_count: int = 0
        self.cooldown_skip_count: int = 0

    @property
    def provider_names(self) -> list[str]:
        return [name for name, _ in self.providers]

    def describe(self) -> str:
        parts: list[str] = []
        for name, llm in self.providers:
            if isinstance(llm, OpenAIK12LLM):
                parts.append(f"{name}({llm.fast_model}/{llm.strong_model})")
            else:
                parts.append(name)
        return " → 兜底 ".join(parts)

    def get_stats(self) -> dict[str, Any]:
        """返回各引擎调用次数、降级次数与当前 429 冷却状态（供 `/api/llm/stats` 观测）。"""
        now = time.monotonic()
        with self._lock:
            active_cooldowns = {
                name: round(max(0.0, until - now), 1)
                for name, until in self._cooldown_until.items()
                if until > now
            }
            return {
                "providers": self.provider_names,
                "last_used_provider": self.last_used_provider,
                "fallback_count": self.fallback_count,
                "cooldown_skip_count": self.cooldown_skip_count,
                "cooldown_seconds": self.cooldown_seconds,
                "active_cooldowns": active_cooldowns,
                "call_counts": dict(self._call_counts),
                "error_counts": dict(self._error_counts),
                "last_error": self.last_error,
            }

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tier: ModelTier = ModelTier.FAST,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> LLMResponse:
        now = time.monotonic()
        with self._lock:
            ready: list[tuple[int, str, BaseK12LLM]] = []
            cooling: list[tuple[int, str, BaseK12LLM]] = []
            for idx, (name, prov) in enumerate(self.providers):
                if self._cooldown_until.get(name, 0.0) > now:
                    cooling.append((idx, name, prov))
                else:
                    ready.append((idx, name, prov))

        if ready and cooling:
            with self._lock:
                self.cooldown_skip_count += len(cooling)
            ordered = ready + cooling
        else:
            ordered = ready if ready else cooling

        errors: list[str] = []
        for pos, (orig_idx, name, provider) in enumerate(ordered):
            try:
                resp = provider.complete(
                    messages,
                    tier=tier,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=json_mode,
                )
                with self._lock:
                    self.last_used_provider = name
                    self._call_counts[name] = self._call_counts.get(name, 0) + 1
                    self._cooldown_until.pop(name, None)
                    if orig_idx > 0 or pos > 0:
                        self.fallback_count += 1
                if not resp.provider:
                    resp = resp.model_copy(update={"provider": name})
                return resp
            except Exception as exc:
                msg = f"{name}: {exc}"
                errors.append(msg)
                with self._lock:
                    self.last_error = msg
                    self._error_counts[name] = self._error_counts.get(name, 0) + 1
                    if self.cooldown_seconds > 0 and _is_rate_limit_error(exc):
                        self._cooldown_until[name] = time.monotonic() + self.cooldown_seconds
        raise RuntimeError("所有 LLM 引擎均调用失败：" + " | ".join(errors))


@dataclass
class MockCallRecord:
    """记录 MockK12LLM 收到的调用明细，便于单测断言模型分级与重试次数。"""

    messages: list[dict[str, Any]]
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
        responder: Callable[[list[dict[str, Any]], ModelTier], str] | None = None,
        default_response: str = "{}",
    ) -> None:
        self._responses: list[str | Exception] = list(responses or [])
        self._responder = responder
        self._default_response = default_response
        self.calls: list[MockCallRecord] = []

    def complete(
        self,
        messages: list[dict[str, Any]],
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


def build_default_llm(
    *,
    allow_none: bool = False,
    prefer_gemini: bool | None = None,
    deploy_region: str | None = None,
) -> BaseK12LLM | None:
    """从 `.env` 构建统一 LLM 路由链（自动适配海外与国内服务器线路 + 429 冷却熔断）。

    区域与优先路由规则：
    - `K12_DEPLOY_REGION=cn`（国内服务器模式）：优先使用 **阿里云百炼 Qwen → OpenAI 兼容**，
      默认跳过直连不通的 Google Gemini（除非显式设置 `K12_ALLOW_GEMINI_IN_CN=true`），杜绝 45 秒超时卡顿；
    - `K12_DEPLOY_REGION=global`（默认 / 海外香港新加坡服务器）：
      默认 **Gemini 免费层优先 → 阿里云百炼 Qwen 兜底 → OpenAI 兼容兜底**；
      也可单独用 `K12_LLM_PRIMARY=qwen` 反转主备顺序。
    """
    load_dotenv()
    region = (deploy_region or os.getenv("K12_DEPLOY_REGION") or "global").strip().lower()
    primary_env = (os.getenv("K12_LLM_PRIMARY") or "").strip().lower()
    allow_gemini_cn = (os.getenv("K12_ALLOW_GEMINI_IN_CN") or "false").strip().lower() in ("1", "true", "yes")
    cooldown_sec = float(os.getenv("K12_LLM_COOLDOWN_SECONDS") or "60")

    if prefer_gemini is None:
        if region == "cn" or primary_env in ("qwen", "bailian", "dashscope"):
            use_gemini_first = False
        else:
            use_gemini_first = True
    else:
        use_gemini_first = bool(prefer_gemini)

    gemini_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    dashscope_key = (os.getenv("DASHSCOPE_API_KEY") or "").strip()
    openai_key = (os.getenv("OPENAI_API_KEY") or "").strip()

    gemini_pair: tuple[str, BaseK12LLM] | None = None
    if gemini_key and (region != "cn" or allow_gemini_cn):
        gemini_pair = (
            "gemini",
            OpenAIK12LLM(
                provider_name="gemini",
                base_url=(os.getenv("GEMINI_BASE_URL") or GEMINI_OPENAI_BASE_URL).strip(),
                api_key=gemini_key,
                fast_model=(os.getenv("GEMINI_FAST_MODEL") or DEFAULT_GEMINI_FAST_MODEL).strip(),
                strong_model=(os.getenv("GEMINI_STRONG_MODEL") or DEFAULT_GEMINI_STRONG_MODEL).strip(),
                timeout=45.0,
            ),
        )

    qwen_pair: tuple[str, BaseK12LLM] | None = None
    if dashscope_key:
        qwen_pair = (
            "qwen",
            OpenAIK12LLM(
                provider_name="qwen",
                base_url=(os.getenv("DASHSCOPE_LLM_BASE_URL") or DASHSCOPE_OPENAI_BASE_URL).strip(),
                api_key=dashscope_key,
                fast_model=(os.getenv("QWEN_FAST_MODEL") or DEFAULT_QWEN_FAST_MODEL).strip(),
                strong_model=(os.getenv("QWEN_STRONG_MODEL") or DEFAULT_QWEN_STRONG_MODEL).strip(),
                timeout=45.0,
            ),
        )

    openai_pair: tuple[str, BaseK12LLM] | None = None
    if openai_key:
        openai_pair = ("openai", OpenAIK12LLM(provider_name="openai", api_key=openai_key, timeout=45.0))

    providers: list[tuple[str, BaseK12LLM]] = []
    if use_gemini_first:
        for p in (gemini_pair, qwen_pair, openai_pair):
            if p is not None:
                providers.append(p)
    else:
        for p in (qwen_pair, gemini_pair, openai_pair):
            if p is not None:
                providers.append(p)

    if not providers:
        if allow_none:
            return None
        raise ValueError(
            "未配置 GEMINI_API_KEY / DASHSCOPE_API_KEY / OPENAI_API_KEY，请先配置 .env 或传入自定义 BaseK12LLM / MockK12LLM"
        )
    if len(providers) == 1:
        return providers[0][1]
    return FallbackK12LLM(providers, cooldown_seconds=cooldown_sec)
