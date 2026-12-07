"""Step 13：开箱即用的 LangGraph 知识库 Agent（Agentic RAG Graph）。

图结构（标准 LangGraph ReAct 循环）：
    START -> call_model --(有 tool_calls)--> tools -> call_model
                        --(无 tool_calls)--> END

相比传统“一问一搜一答”的固定管道，LangGraph Agent 的优势在于：
- 可以先查目录（list_knowledge_files），再多次换关键词混合检索（search_knowledge_base）；
- 看到父章节里的 `{{REF:doc_id|...}}` 占位符时，能自己决定调用 `read_knowledge_document(doc_id)` 点开深读；
- 信息收集齐全后再一次性整合出带准确代码、参数表和出处的最终回答！

Notebook 3 行用法：
    from langgraph_py.doc_chunking import build_kb_agent

    agent = build_kb_agent(storage_dir="./my_kb_data", default_kb_id="meiyou_uri")
    res = agent.invoke({"messages": [("user", "获取宝宝月龄用哪个协议？需要传什么参数？")]})
    print(res["messages"][-1].content)
"""

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.messages import SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from .agent_tools import create_kb_tools

DEFAULT_AGENT_SYSTEM_PROMPT = """你是一个严谨、高效的技术知识库 Agent（Agentic RAG 助手），配备了 3 个知识库工具：
1. `list_knowledge_files`：查看知识库中已入库的文档清单和 kb_id。
2. `search_knowledge_base`：执行向量 + BM25 混合检索（支持中英文、协议路径、函数名精确搜索）。
3. `read_knowledge_document`：按 doc_id 点开阅读完整章节、表格或代码块（尤其是检索结果中出现的 `{{REF:doc_id|...}}` 占位符或 `parent_id`）。

工作规范：
- 回答任何与知识库文档相关的问题前，**必须先调用工具查证**，绝不凭记忆猜测协议名、字段名或代码。
- 如果第一次检索的信息不够完整（例如看到了子章节占位符 `{{REF:...}}`，或需要补查兄弟章节代码），主动继续调用 `read_knowledge_document` 或换关键词再次 `search_knowledge_base`。
- 最终回答要条理清晰：先给核心结论，再附准确的参数表/代码示例，并在结尾注明引用出处路径；如果知识库确实没有相关记录，如实说明即可。"""


def build_kb_agent(
    storage_dir: str | Path | None = None,
    default_kb_id: str | None = None,
    model_name: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    temperature: float = 0.2,
    system_prompt: str = DEFAULT_AGENT_SYSTEM_PROMPT,
    kb_kwargs: dict[str, Any] | None = None,
) -> Any:
    """构建并编译一个独立的 LangGraph 知识库 Agent（CompiledStateGraph）。"""
    load_dotenv()

    resolved_dir = Path(
        storage_dir
        or os.getenv("KB_STORAGE_DIR")
        or (Path(__file__).parent / "my_kb_data")
    )
    resolved_kb_id = default_kb_id if default_kb_id is not None else (os.getenv("KB_DEFAULT_ID") or None)

    tools = create_kb_tools(
        storage_dir=resolved_dir,
        default_kb_id=resolved_kb_id,
        kb_kwargs=kb_kwargs,
    )

    llm = ChatOpenAI(
        model=model_name or os.getenv("OPENAI_DEFAULT_MODEL") or "gpt-4o-mini",
        base_url=base_url or os.getenv("OPENAI_BASE_URL"),
        api_key=api_key or os.getenv("OPENAI_API_KEY"),
        temperature=temperature,
    )
    llm_with_tools = llm.bind_tools(tools)

    def call_model(state: MessagesState) -> dict[str, Any]:
        messages = [SystemMessage(content=system_prompt), *state["messages"]]
        response = llm_with_tools.invoke(messages)
        return {"messages": [response]}

    workflow = StateGraph(MessagesState)
    workflow.add_node("call_model", call_model)
    workflow.add_node("tools", ToolNode(tools))

    workflow.add_edge(START, "call_model")
    workflow.add_conditional_edges(
        "call_model",
        tools_condition,
        {
            "tools": "tools",
            END: END,
        },
    )
    workflow.add_edge("tools", "call_model")

    return workflow.compile()


# 供 `langgraph dev`（langgraph.json）直接挂载的默认图实例
graph = build_kb_agent()
