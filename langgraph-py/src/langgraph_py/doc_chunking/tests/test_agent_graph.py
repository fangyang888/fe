"""Step 13 端到端验收测试：LangGraph 知识库 Agent 工具（Agentic RAG）真实运行测试！

验证：
1. 3 个 `@tool` 工具（list_knowledge_files / search_knowledge_base / read_knowledge_document）均可独立调用；
2. 真实运行 `build_kb_agent(...)`：给 Agent 一个复合问题，亲眼观察它自主调用工具查文档、搜参数表与代码，
   最后整合出准确带出处的回答！

运行方式（在项目根目录执行）：
    uv run python src/langgraph_py/doc_chunking/tests/test_agent_graph.py
"""

from pathlib import Path
import tempfile

from langchain_core.messages import AIMessage, ToolMessage

from langgraph_py.doc_chunking import KnowledgeBaseManager, build_kb_agent, create_kb_tools

SAMPLES_DIR = Path(__file__).parent / "samples"


def test_langgraph_kb_agent_end_to_end() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        storage_dir = Path(tmp) / "agent_kb"

        # 1) 先把 05_full_demo.md 导进临时知识库
        with KnowledgeBaseManager(storage_dir=storage_dir) as kb:
            rep = kb.add_file("device_kb", SAMPLES_DIR / "05_full_demo.md", page_title="产品手册")
            print(f"[PASS] 1. 临时知识库准备完成: {rep.summary()}")

        # 2) 先单测 3 个独立 @tool 工具
        tools = create_kb_tools(storage_dir=storage_dir, default_kb_id="device_kb")
        list_tool, search_tool, read_tool = tools

        list_out = list_tool.invoke({"kb_id": "device_kb"})
        assert "05_full_demo.md" in list_out
        print("[PASS] 2. list_knowledge_files 工具调用正常")

        search_out = search_tool.invoke({"query": "户外场景选哪款型号", "top_k": 2})
        assert "IP65" in search_out and "A200" in search_out
        print("[PASS] 3. search_knowledge_base 工具调用正常")

        # 从结果里抓出一个真实 doc_id 测试 read_knowledge_document
        with KnowledgeBaseManager(storage_dir=storage_dir) as kb:
            any_doc_id = kb.search("device_kb", "快速启动代码", top_k=1).hits[0].doc_id
        read_out = read_tool.invoke({"doc_id": any_doc_id})
        assert any_doc_id in read_out
        print(f"[PASS] 4. read_knowledge_document 工具调用正常 (doc_id={any_doc_id})")

        # 3) 真实启动 LangGraph Agent，提一个跨段落/跨表格+代码的复合问题！
        agent = build_kb_agent(storage_dir=storage_dir, default_kb_id="device_kb")
        question = "请先查一下知识库里有什么文档，再告诉我：1) 户外场景应该选哪几款型号及功率；2) 用 Python 怎么初始化设备？"
        print(f"\n🤖 正在运行真实 LangGraph Agent，提问：{question}\n")

        result = agent.invoke({"messages": [("user", question)]})
        messages = result["messages"]

        tool_calls_used: list[str] = []
        for msg in messages:
            if isinstance(msg, AIMessage) and msg.tool_calls:
                for tc in msg.tool_calls:
                    tool_calls_used.append(tc["name"])
                    print(f"  🔧 Agent 决定调用工具: {tc['name']}({tc['args']})")
            elif isinstance(msg, ToolMessage):
                print(f"  📥 工具返回长度: {len(str(msg.content))} 字符")

        final_answer = str(messages[-1].content).strip()
        assert len(tool_calls_used) >= 1, "Agent 应该至少调用 1 次知识库工具！"
        assert "A200" in final_answer and "A300" in final_answer, f"最终回答缺少型号:\n{final_answer}"
        assert "init_device" in final_answer, f"最终回答缺少初始化函数:\n{final_answer}"

        print(f"\n[PASS] 5. LangGraph Agent 自主多步调用完成！共调用工具 {len(tool_calls_used)} 次: {tool_calls_used}")
        print("\n=== Agent 最终回答 ===")
        print(final_answer)


if __name__ == "__main__":
    test_langgraph_kb_agent_end_to_end()
    print("\n🎉 Step 13（LangGraph 知识库 Agent 工具）全部验收通过！")
