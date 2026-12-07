"""第 2 优先级完整问答闭环：基于检索上下文生成带精准出处的大模型回答（RAGAnswerer）。

最简用法（已直接集成在 KnowledgeBaseManager 里）：
    with KnowledgeBaseManager(storage_dir="./my_kb_data") as kb:
        qa = kb.ask("meiyou_uri", "获取宝宝月龄用哪个协议？需要传什么参数？")
        qa.show()   # Notebook 一键渲染：AI 回答 + 代码高亮 + 参数表 + 参考出处！
"""

from collections.abc import Iterator
import os
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

from .retriever import RetrievalResult

DEFAULT_RAG_SYSTEM_PROMPT = """你是一位严谨、专业的技术知识库问答助手。请严格遵循以下规则回答用户问题：
1. **严格忠实于参考资料**：只根据下方【参考资料】中的事实作答。如果参考资料中完全没有提到答案，请直接回答“知识库中暂未找到相关记录”，绝对不要自行编造协议路径、参数名或数值。
2. **保留关键技术细节**：如果问题涉及接口协议、代码示例、配置参数或数值表格，请直接给出准确的协议路径、参数表和可参考的代码示例（用 Markdown 代码块和表格清晰排版）。
3. **简洁直接、重点突出**：先给出最核心的结论（例如协议路径或直接答案），再补充参数、示例与注意事项。
4. **必须标注出处**：在回答结尾，用简洁列表注明你引用的资料路径（例如：`[1] 分类 / 协议名`）。"""


class QASource(BaseModel):
    """回答引用的单条出处信息。"""

    rank: int
    chunk_id: str
    node_type: str
    score: float
    channel: str
    path: str


class QAResult(BaseModel):
    """RAG 问答的完整返回结果（含 AI 回答 + 引用出处 + 底层检索详情）。"""

    question: str
    answer: str
    model: str
    sources: list[QASource] = Field(default_factory=list)
    retrieval: RetrievalResult
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def to_markdown(self, show_context: bool = False) -> str:
        """生成适合 Notebook 渲染的精美问答卡片。"""
        lines = [
            f"> **💬 问题**：`{self.question}`  ",
            f"> **🤖 模型**：`{self.model}` ｜ **引用资料**：{len(self.sources)} 条 ｜ **检索上下文**：{self.retrieval.total_context_tokens} tokens",
            "",
            self.answer.strip(),
        ]

        if self.sources:
            lines.append("\n---\n**📚 知识库参考来源**")
            for s in self.sources:
                lines.append(
                    f"- **[{s.rank}]** `{s.path}` *(类型={s.node_type} | 通道={s.channel} | 得分={s.score})*"
                )

        if show_context:
            lines.append("\n---\n**🔎 底层召回与父子展开原文**\n")
            lines.append(self.retrieval.to_markdown(clean_refs=True, show_trace=True))

        return "\n".join(lines)

    def show(self, show_context: bool = False) -> None:
        """在 Jupyter Notebook 中渲染为精美 Markdown 卡片，在终端自动 print。"""
        md_text = self.to_markdown(show_context=show_context)
        try:
            from IPython import get_ipython
            from IPython.display import Markdown, display

            if get_ipython() is not None:
                display(Markdown(md_text))
                return
        except Exception:
            pass
        print(md_text)


class RAGAnswerer:
    """基于 OpenAI 兼容大模型接口的 RAG 问答生成器（支持普通与流式两种模式）。"""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        system_prompt: str = DEFAULT_RAG_SYSTEM_PROMPT,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> None:
        load_dotenv()
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL")
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.model = model or os.getenv("OPENAI_DEFAULT_MODEL") or "gpt-4o-mini"
        self.system_prompt = system_prompt
        self.temperature = temperature
        self.max_tokens = max_tokens

        if not self.api_key:
            raise ValueError("未找到大模型 API Key，请检查 .env 中的 OPENAI_API_KEY")

        self._client = OpenAI(base_url=self.base_url, api_key=self.api_key)

    def _build_messages(self, question: str, retrieval: RetrievalResult) -> list[dict[str, str]]:
        context = retrieval.assembled_context.strip() or "（未检索到任何相关资料）"
        user_content = (
            f"【参考资料】\n{context}\n\n"
            f"【用户问题】\n{question}"
        )
        return [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_content},
        ]

    @staticmethod
    def _extract_sources(retrieval: RetrievalResult) -> list[QASource]:
        sources: list[QASource] = []
        for idx, h in enumerate(retrieval.hits, start=1):
            path = " / ".join(h.breadcrumbs) if h.breadcrumbs else h.doc_id
            sources.append(
                QASource(
                    rank=idx,
                    chunk_id=h.chunk_id,
                    node_type=h.node_type,
                    score=h.score,
                    channel=h.retrieval_channel,
                    path=path,
                )
            )
        return sources

    def answer(self, question: str, retrieval: RetrievalResult) -> QAResult:
        """同步生成完整带出处回答。"""
        sources = self._extract_sources(retrieval)
        if not retrieval.hits:
            return QAResult(
                question=question,
                answer="知识库中暂未检索到与该问题相关的记录，请确认已导入对应文档或尝试换个关键词提问。",
                model=self.model,
                sources=[],
                retrieval=retrieval,
            )

        resp = self._client.chat.completions.create(
            model=self.model,
            messages=self._build_messages(question, retrieval),  # type: ignore[arg-type]
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        content = (resp.choices[0].message.content or "").strip()
        usage = getattr(resp, "usage", None)

        return QAResult(
            question=question,
            answer=content,
            model=self.model,
            sources=sources,
            retrieval=retrieval,
            prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
            completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
        )

    def stream_answer(self, question: str, retrieval: RetrievalResult) -> Iterator[str]:
        """流式逐字生成回答（可直接对接前端打字机效果 / FastAPI SSE）。"""
        if not retrieval.hits:
            yield "知识库中暂未检索到与该问题相关的记录。"
            return

        stream: Any = self._client.chat.completions.create(
            model=self.model,
            messages=self._build_messages(question, retrieval),  # type: ignore[arg-type]
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            stream=True,
        )
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            piece = getattr(delta, "content", None)
            if piece:
                yield piece
