"""公司研发与个人编程知识库模块（基于 doc_chunking，物理隔离在 data/dev_kb_data/）。

最简用法：
    from langgraph_py.dev_kb import DevKnowledgeBase

    with DevKnowledgeBase() as dev_kb:
        report = dev_kb.sync_feishu()
        print(report.summary())
        qa = dev_kb.ask("获取宝宝月龄用哪个协议？需要传什么参数？")
        qa.show()
"""

from .agent_graph import build_dev_kb_agent, create_dev_kb_tools
from .mcp_server import create_dev_kb_mcp_server
from .registry import (
    DEFAULT_COMPANY_KB_ID,
    DEFAULT_DEV_KB_DIR,
    DevKBConfig,
    KBSourceConfig,
    SourceType,
    default_dev_kb_config,
    describe_sources,
    load_dev_kb_config,
    save_dev_kb_config,
)
from .service import COMPANY_DEV_AGENT_PROMPT, DevKnowledgeBase, SourceSyncOutcome
from .web_app import create_dev_kb_web_app

__all__ = [
    "COMPANY_DEV_AGENT_PROMPT",
    "DEFAULT_COMPANY_KB_ID",
    "DEFAULT_DEV_KB_DIR",
    "DevKBConfig",
    "DevKnowledgeBase",
    "KBSourceConfig",
    "SourceSyncOutcome",
    "SourceType",
    "build_dev_kb_agent",
    "create_dev_kb_mcp_server",
    "create_dev_kb_tools",
    "create_dev_kb_web_app",
    "default_dev_kb_config",
    "describe_sources",
    "load_dev_kb_config",
    "save_dev_kb_config",
]
