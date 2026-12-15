"""独立 GitLab 只读代码排障与飞书 Code 地图生成模块（零本地代码落盘、强白名单）。

本包与 `dev_kb` / `doc_chunking` / `k12_tutor` 完全零耦合，后续可直接整体迁出为独立仓库或独立 MCP 服务。
"""

from .client import (
    GitLabReadOnlyClient,
    GitLabRef,
    normalize_gitlab_project,
    parse_gitlab_reference,
)
from .mcp_server import create_gitlab_code_mcp_server
from .repo_map import DEFAULT_GITLAB_DATA_DIR, RepoMapResult, generate_repo_map
from .tools import (
    GITLAB_TOOL_NAMES,
    create_gitlab_langchain_tools,
    is_gitlab_code_configured,
    register_gitlab_mcp_tools,
)

__all__ = [
    "DEFAULT_GITLAB_DATA_DIR",
    "GITLAB_TOOL_NAMES",
    "GitLabReadOnlyClient",
    "GitLabRef",
    "RepoMapResult",
    "create_gitlab_code_mcp_server",
    "create_gitlab_langchain_tools",
    "generate_repo_map",
    "is_gitlab_code_configured",
    "normalize_gitlab_project",
    "parse_gitlab_reference",
    "register_gitlab_mcp_tools",
]
