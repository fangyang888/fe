"""公司研发知识库 LangGraph Agent（可直接挂载到 LangGraph Studio / `langgraph dev`）。

图结构（标准 LangGraph Agentic RAG ReAct 循环）：
    START -> call_model --(有 tool_calls)--> tools -> call_model
                        --(无 tool_calls)--> END

内置 5 个研发知识库工具（绑定到项目根目录 `data/dev_kb_data/`，每次调用随用随关不占 Milvus 锁）：
1. `list_dev_kbs`     -> 查看已配置的公司库/个人学习库及入库统计
2. `list_dev_files`   -> 查看已同步的文档清单
3. `search_dev_kb`    -> 向量 + BM25 混合检索 + 父子展开（支持逗号分隔多库 `kb_ids` 联查）
4. `read_dev_doc`     -> 按 `doc_id` 点开阅读完整参数表、代码示例或父子章节
5. `sync_dev_feishu`  -> 飞书更新文档后，直接在 Studio 对话里触发增量同步

在 `langgraph.json` 中已注册为 `"dev_kb_agent"`，启动 `langgraph dev` 后选中即可对话调试！
"""

from __future__ import annotations

from collections import Counter
import os
from pathlib import Path
import threading
from typing import Any

from dotenv import load_dotenv
import httpx
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from langgraph_py.doc_chunking import NodeType

from .registry import DEFAULT_COMPANY_KB_ID, DEFAULT_DEV_KB_DIR, load_dev_kb_config
from .service import COMPANY_DEV_AGENT_PROMPT, DevKnowledgeBase

DEFAULT_LOCAL_MCP_URL = "http://127.0.0.1:8765/mcp"


def _parse_kb_ids(raw: str) -> list[str] | None:
    parts = [p.strip() for p in (raw or "").replace("，", ",").split(",") if p.strip()]
    return parts or None


def _call_running_mcp_tool(tool_name: str, arguments: dict[str, Any], mcp_url: str) -> str | None:
    """当本机已启动 dev-kb HTTP MCP 服务端占用 Milvus 文件锁时，透明转发到运行中的 MCP 服务。"""
    try:
        resp = httpx.post(
            mcp_url,
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            },
            timeout=60.0,
        )
        if resp.status_code != 200:
            return None
        raw = resp.text.strip()
        # Streamable HTTP 可能返回 JSON 或 SSE (`data: {...}`)
        payload: dict[str, Any] | None = None
        if raw.startswith("{"):
            payload = resp.json()
        else:
            for line in raw.splitlines():
                if line.startswith("data:"):
                    import json

                    payload = json.loads(line[5:].strip())
                    break
        if not payload or "result" not in payload:
            return None
        content = payload["result"].get("content") or []
        texts = [str(item.get("text", "")) for item in content if isinstance(item, dict) and item.get("text")]
        return "\n".join(texts) if texts else None
    except Exception:
        return None


def create_dev_kb_tools(
    storage_dir: str | Path = DEFAULT_DEV_KB_DIR,
    default_kb_ids: list[str] | None = None,
    kb_kwargs: dict[str, Any] | None = None,
    fallback_mcp_url: str | None = None,
    kb_acquire: Any = None,
    include_gitlab_tools: bool = True,
    gitlab_client: Any = None,
    include_wiki_tools: bool = True,
    wiki_dir: str | Path | None = None,
    include_ui_component_tools: bool = True,
    ui_components_dir: str | Path | None = None,
    harmony_ui_components_dir: str | Path | None = None,
    ui_vision_client: Any = None,
) -> list[BaseTool]:
    """创建绑定到 `data/dev_kb_data/` 的 5 个标准 LangGraph Agent 工具。

    内置三重防锁保护：
    1. 支持传入外部共享 `kb_acquire`（如 web_app 单例管理器），让 RAG 与 Agent 共享同一 Milvus 实例与锁；
    2. 进程内 `threading.RLock()`：防止 LangGraph ToolNode 并行调用多个工具时争抢 Milvus Lite 锁；
    3. 跨进程透明转发：若你已在终端启动了 `dev-kb` 8765 HTTP 服务，Studio 会自动走 HTTP 复用该服务，零锁报错！
    """
    resolved_dir = Path(storage_dir)
    extra_kwargs = dict(kb_kwargs or {})
    tool_lock = threading.RLock()
    mcp_url = fallback_mcp_url or os.getenv("DEV_KB_MCP_URL") or DEFAULT_LOCAL_MCP_URL

    def _run_with_kb(
        tool_name: str,
        mcp_args: dict[str, Any],
        local_fn: Any,
    ) -> str:
        with tool_lock:
            try:
                if kb_acquire is not None:
                    with kb_acquire() as dev_kb:
                        return str(local_fn(dev_kb))
                with DevKnowledgeBase(storage_dir=resolved_dir, kb_kwargs=extra_kwargs) as dev_kb:
                    return str(local_fn(dev_kb))
            except Exception as exc:
                msg = str(exc)
                if "Open local milvus failed" in msg or "lock" in msg.lower():
                    forwarded = _call_running_mcp_tool(tool_name, mcp_args, mcp_url)
                    if forwarded is not None:
                        return forwarded
                raise

    @tool
    def list_dev_kbs() -> str:
        """查看当前研发知识库（公司库 + 个人编程学习库）的所有逻辑分库、数据源与入库统计。"""
        def _local(dev_kb: DevKnowledgeBase) -> str:
            cfg = load_dev_kb_config(storage_dir=resolved_dir)
            files = dev_kb.list_files()
            file_counts = Counter(f.kb_id for f in files)
            chunk_counts: Counter[str] = Counter()
            for f in files:
                chunk_counts[f.kb_id] += f.chunk_count

            known_ids = list(dict.fromkeys([s.kb_id for s in cfg.sources] + list(file_counts.keys())))
            if not known_ids:
                return f"研发知识库目录 `{cfg.storage_dir}` 暂无已同步文档。"

            lines = [f"研发知识库目录：`{cfg.storage_dir}`（共 {len(files)} 份已入库文档）"]
            for kid in known_ids:
                src = cfg.get_source(kid)
                src_info = f"type={src.source_type.value} | uri={src.source_uri()}" if src else "type=manual"
                desc = f" | {src.description}" if (src and src.description) else ""
                lines.append(
                    f"- kb_id=`{kid}` | 文档={file_counts.get(kid, 0)} | 切片={chunk_counts.get(kid, 0)} | {src_info}{desc}"
                )
            return "\n".join(lines)

        return _run_with_kb("list_dev_kbs", {}, _local)

    @tool
    def list_dev_files(kb_id: str = "") -> str:
        """列出研发知识库中已同步的文档清单。kb_id 留空则返回全部研发分库的文件。"""
        target = kb_id.strip() or None

        def _local(dev_kb: DevKnowledgeBase) -> str:
            records = dev_kb.list_files(kb_id=target)
            if not records:
                scope = f"kb_id=`{target}`" if target else "当前研发知识库"
                return f"{scope} 暂无已同步文档，可调用 `sync_dev_feishu` 同步飞书文档。"

            lines = [f"共找到 {len(records)} 份已入库研发文档："]
            for r in records:
                lines.append(
                    f"- kb_id=`{r.kb_id}` | file_id=`{r.file_id}` | 文件名=`{r.file_name}` "
                    f"| 状态={r.status} | 卡片={r.doc_count} | 切片={r.chunk_count}"
                )
            return "\n".join(lines)

        return _run_with_kb("list_dev_files", {"kb_id": kb_id}, _local)

    @tool
    def search_dev_kb(
        query: str,
        kb_ids: str = "",
        top_k: int = 5,
        search_mode: str = "hybrid",
    ) -> str:
        """在公司研发知识库与个人编程学习库中执行混合检索（向量 + BM25 + 父子展开）。

        参数：
            query: 检索问题、协议路径、参数名或关键词
            kb_ids: 可选，逗号分隔的逻辑库 ID（如 `company_feishu` 或 `company_feishu,study_frontend_js`）；留空查全部研发库
            top_k: 返回条数，默认 5（1~12）
            search_mode: `hybrid`（默认）| `bm25`（0 费用精确搜协议路径/函数名）| `vector`
        """
        parsed_ids = _parse_kb_ids(kb_ids) or default_kb_ids
        safe_k = max(1, min(int(top_k), 12))
        mode = search_mode if search_mode in ("hybrid", "bm25", "vector") else "hybrid"

        def _local(dev_kb: DevKnowledgeBase) -> str:
            res = dev_kb.search(
                query=query,
                kb_ids=parsed_ids,
                top_k=safe_k,
                search_mode=mode,
            )
            scope = ",".join(parsed_ids) if parsed_ids else "ALL_DEV_KBS"
            if not res.hits:
                return f"未检索到与 `{query}` 相关的记录（scope={scope}, mode={mode}）。建议换关键词或先调用 list_dev_files。"

            header = [
                f"检索完成（query=`{query}`, scope=`{scope}`, mode=`{mode}`, 命中={len(res.hits)}条）：",
                "命中索引（如需读取完整参数表/代码块或父章节，请将 doc_id / parent_id 传给 read_dev_doc）：",
            ]
            for idx, h in enumerate(res.hits, start=1):
                path = " / ".join(h.breadcrumbs) if h.breadcrumbs else h.doc_id
                header.append(
                    f"  [{idx}] kb=`{h.kb_id}` | doc_id=`{h.doc_id}` | parent_id=`{h.parent_doc_id or 'None'}` "
                    f"| 类型={h.node_type} | 通道={h.retrieval_channel} | 得分={h.score} | 路径={path}"
                )
            return "\n".join(header) + "\n\n---\n\n" + res.assembled_context

        mcp_kb_ids = ",".join(parsed_ids) if parsed_ids else ""
        return _run_with_kb(
            "search_dev_kb",
            {"query": query, "kb_ids": mcp_kb_ids, "top_k": safe_k, "search_mode": mode},
            _local,
        )

    @tool
    def read_dev_doc(doc_id: str) -> str:
        """按 doc_id 读取研发知识库中的完整逻辑文档卡片（完整协议参数表 / 代码示例 / 章节正文）。"""
        cleaned = doc_id.strip()

        def _local(dev_kb: DevKnowledgeBase) -> str:
            doc = dev_kb.read_document(cleaned)
            if doc is None:
                return f"未找到 doc_id=`{cleaned}` 对应的文档卡片，请确认 ID 是否正确。"

            lines = [
                f"### 文档卡片 `{doc.doc_id}`",
                f"- **所属分库**: `{doc.kb_id}` | **文件**: `{doc.source_id}` (`{doc.file_id}`)",
                f"- **路径**: {doc.breadcrumb_path()}",
                f"- **类型**: `{doc.node_type.value}` | **父节点 parent_id**: `{doc.parent_id or 'None'}`",
            ]
            if doc.surrounding_context:
                lines.append(f"- **紧邻前文**: {doc.surrounding_context}")

            body = doc.content
            if doc.node_type == NodeType.CODE and not body.lstrip().startswith("```"):
                lang = str(doc.meta.get("language", ""))
                body = f"```{lang}\n{body}\n```"
            lines.append("\n**正文内容**：\n" + body)

            if doc.child_refs:
                lines.append("\n**包含的子结构引用（可继续用 read_dev_doc 展开）**：")
                for ref in doc.child_refs:
                    lines.append(f"- `{ref.ref_doc_id}` ({ref.node_type.value}): {ref.summary}")
            return "\n".join(lines)

        return _run_with_kb("read_dev_doc", {"doc_id": cleaned}, _local)

    @tool
    def sync_dev_feishu(
        kb_id: str = DEFAULT_COMPANY_KB_ID,
        delete_removed: bool = True,
    ) -> str:
        """当用户明确要求“同步飞书最新文档”时调用此工具，执行增量同步（未改动文档 0 费用跳过）。"""
        target_kb = kb_id.strip() or DEFAULT_COMPANY_KB_ID

        def _local(dev_kb: DevKnowledgeBase) -> str:
            report = dev_kb.sync_feishu(
                kb_id=target_kb,
                delete_removed=delete_removed,
            )
            return report.summary()

        return _run_with_kb(
            "sync_dev_feishu",
            {"kb_id": target_kb, "delete_removed": delete_removed},
            _local,
        )

    tools: list[BaseTool] = [list_dev_kbs, list_dev_files, search_dev_kb, read_dev_doc, sync_dev_feishu]

    # 可选松耦合挂载独立包 `gitlab_code` 的只读代码排障工具；剥离该目录后自动降级不影响 dev_kb
    if include_gitlab_tools:
        try:
            from langgraph_py.gitlab_code import create_gitlab_langchain_tools, is_gitlab_code_configured

            if gitlab_client is not None or is_gitlab_code_configured():
                tools.extend(create_gitlab_langchain_tools(client=gitlab_client))
        except ImportError:
            pass

    # 可选松耦合挂载独立包 `llm_wiki` 的团队百科工具；写入时顺带增量同步进 dev_wiki 分库
    if include_wiki_tools:
        try:
            from langgraph_py.llm_wiki import create_wiki_langchain_tools

            def _index_wiki_file(saved_path: Path) -> None:
                with tool_lock:
                    try:
                        if kb_acquire is not None:
                            with kb_acquire() as dev_kb:
                                dev_kb.kb.add_file(kb_id="dev_wiki", file_path=saved_path)
                        else:
                            with DevKnowledgeBase(storage_dir=resolved_dir, kb_kwargs=extra_kwargs) as dev_kb:
                                dev_kb.kb.add_file(kb_id="dev_wiki", file_path=saved_path)
                    except Exception:
                        pass

            tools.extend(create_wiki_langchain_tools(wiki_dir=wiki_dir, on_saved=_index_wiki_file))
        except ImportError:
            pass

    # 可选松耦合挂载独立包 `ui_components`：H5 React 与 HarmonyOS 原生彻底分目录、分库、分工具
    if include_ui_component_tools:
        try:
            from langgraph_py.ui_components import (
                DEFAULT_HARMONY_UI_COMPONENTS_KB_ID,
                DEFAULT_UI_COMPONENTS_KB_ID,
                create_harmony_ui_component_langchain_tools,
                create_ui_component_langchain_tools,
            )

            resolved_h5_dir = Path(ui_components_dir) if ui_components_dir else (resolved_dir / "ui_components")
            resolved_hm_dir = (
                Path(harmony_ui_components_dir)
                if harmony_ui_components_dir
                else (resolved_dir / "harmony_ui_components")
            )

            def _make_agent_kb_search(target_kb: str):
                def _search(query: str, top_k: int) -> list[str]:
                    with tool_lock:
                        try:
                            if kb_acquire is not None:
                                with kb_acquire() as dev_kb:
                                    res = dev_kb.search(
                                        query=query,
                                        kb_ids=[target_kb],
                                        top_k=top_k,
                                        search_mode="hybrid",
                                    )
                            else:
                                with DevKnowledgeBase(storage_dir=resolved_dir, kb_kwargs=extra_kwargs) as dev_kb:
                                    res = dev_kb.search(
                                        query=query,
                                        kb_ids=[target_kb],
                                        top_k=top_k,
                                        search_mode="hybrid",
                                    )
                            cids: list[str] = []
                            for hit in res.hits:
                                src = Path(str(hit.source_id or "")).stem
                                cid = src.replace("__", "/") if "__" in src else src
                                if cid and cid not in cids:
                                    cids.append(cid)
                            return cids
                        except Exception:
                            return []

                return _search

            def _make_agent_kb_indexer(target_kb: str):
                def _index(md_path: Path) -> None:
                    with tool_lock:
                        try:
                            if kb_acquire is not None:
                                with kb_acquire() as dev_kb:
                                    dev_kb.kb.add_file(kb_id=target_kb, file_path=md_path)
                            else:
                                with DevKnowledgeBase(storage_dir=resolved_dir, kb_kwargs=extra_kwargs) as dev_kb:
                                    dev_kb.kb.add_file(kb_id=target_kb, file_path=md_path)
                        except Exception:
                            pass

                return _index

            tools.extend(
                create_ui_component_langchain_tools(
                    root_dir=resolved_h5_dir,
                    kb_search_fn=_make_agent_kb_search(DEFAULT_UI_COMPONENTS_KB_ID),
                    on_markdown_written=_make_agent_kb_indexer(DEFAULT_UI_COMPONENTS_KB_ID),
                    vision_client=ui_vision_client,
                )
            )
            tools.extend(
                create_harmony_ui_component_langchain_tools(
                    root_dir=resolved_hm_dir,
                    kb_search_fn=_make_agent_kb_search(DEFAULT_HARMONY_UI_COMPONENTS_KB_ID),
                    on_markdown_written=_make_agent_kb_indexer(DEFAULT_HARMONY_UI_COMPONENTS_KB_ID),
                    vision_client=ui_vision_client,
                )
            )
        except ImportError:
            pass

    return tools


def _trim_messages_by_turns(
    messages: list[BaseMessage],
    max_turns: int | None,
) -> list[BaseMessage]:
    """按用户轮次（HumanMessage 边界）裁剪上下文窗口，永不拆散 tool_calls 与 ToolMessage。"""
    if not max_turns or max_turns <= 0:
        return messages
    human_indices = [idx for idx, msg in enumerate(messages) if isinstance(msg, HumanMessage)]
    if len(human_indices) <= max_turns:
        return messages
    return messages[human_indices[-max_turns] :]


def build_dev_kb_agent(
    storage_dir: str | Path = DEFAULT_DEV_KB_DIR,
    default_kb_ids: list[str] | None = None,
    model_name: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    temperature: float = 0.2,
    system_prompt: str = COMPANY_DEV_AGENT_PROMPT,
    kb_kwargs: dict[str, Any] | None = None,
    kb_acquire: Any = None,
    checkpointer: Any = None,
    llm: Any = None,
    max_history_turns: int | None = 12,
    include_gitlab_tools: bool = True,
    gitlab_client: Any = None,
    include_wiki_tools: bool = True,
    wiki_dir: str | Path | None = None,
    include_ui_component_tools: bool = True,
    ui_components_dir: str | Path | None = None,
    harmony_ui_components_dir: str | Path | None = None,
    ui_vision_client: Any = None,
) -> Any:
    """构建并编译 `dev_kb` 专属 LangGraph Agent（CompiledStateGraph）。

    参数说明：
    - `checkpointer`: 可选 LangGraph Checkpointer（如 `SqliteSaver`），开启按 `thread_id` 持久化服务端记忆；
      默认 `None` 以兼容 `langgraph dev`（Studio 会自动注入平台持久化层）。
    - `max_history_turns`: 传给模型时的最大历史轮次滑动窗口（按 HumanMessage 切分，不影响底层完整存档）。
    """
    load_dotenv()

    tools = create_dev_kb_tools(
        storage_dir=storage_dir,
        default_kb_ids=default_kb_ids,
        kb_kwargs=kb_kwargs,
        kb_acquire=kb_acquire,
        include_gitlab_tools=include_gitlab_tools,
        gitlab_client=gitlab_client,
        include_wiki_tools=include_wiki_tools,
        wiki_dir=wiki_dir,
        include_ui_component_tools=include_ui_component_tools,
        ui_components_dir=ui_components_dir,
        harmony_ui_components_dir=harmony_ui_components_dir,
        ui_vision_client=ui_vision_client,
    )

    chat_model = llm or ChatOpenAI(
        model=model_name or os.getenv("OPENAI_DEFAULT_MODEL") or "gpt-4o-mini",
        base_url=base_url or os.getenv("OPENAI_BASE_URL"),
        api_key=api_key or os.getenv("OPENAI_API_KEY"),
        temperature=temperature,
        streaming=True,
    )
    llm_with_tools = chat_model.bind_tools(tools)

    def call_model(state: MessagesState, config: RunnableConfig) -> dict[str, Any]:
        configurable = (config or {}).get("configurable") or {}
        scoped_kb_id = str(configurable.get("kb_id") or "").strip()
        effective_prompt = system_prompt
        if scoped_kb_id:
            effective_prompt = (
                f"{system_prompt}\n\n"
                f"当前会话已限定检索知识库：kb_id=`{scoped_kb_id}`。"
                f"调用 `search_dev_kb` 时请务必传入 `kb_ids=\"{scoped_kb_id}\"`。"
            )
        windowed = _trim_messages_by_turns(list(state["messages"]), max_history_turns)
        messages = [SystemMessage(content=effective_prompt), *windowed]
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

    return workflow.compile(checkpointer=checkpointer)


# 供 `langgraph dev`（langgraph.json 中的 "dev_kb_agent"）直接加载的图实例
graph = build_dev_kb_agent()
