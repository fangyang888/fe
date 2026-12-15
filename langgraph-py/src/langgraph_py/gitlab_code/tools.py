"""GitLab 只读排障工具集（同时支持 LangChain/LangGraph `@tool` 与 FastMCP 注册）。

独立模块：不依赖 `dev_kb` 或 `doc_chunking`，可单独运行或按需挂载到任意 Agent / MCP Server。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .client import GitLabReadOnlyClient

GITLAB_TOOL_NAMES = (
    "gitlab_search_code",
    "gitlab_read_file",
    "gitlab_list_tree",
    "gitlab_recent_commits",
    "gitlab_commit_diff",
)


def _format_error(exc: Exception) -> str:
    return f"GitLab 只读工具执行失败（{type(exc).__name__}）：{exc}"


def _make_handlers(
    client_factory: Callable[[], GitLabReadOnlyClient],
    owns_client: bool,
) -> dict[str, Callable[..., str]]:
    """构造 5 个纯函数工具实现，统一格式化输出与异常处理。"""

    def _run(fn: Callable[[GitLabReadOnlyClient], str]) -> str:
        client = client_factory()
        try:
            return fn(client)
        except Exception as exc:
            return _format_error(exc)
        finally:
            if owns_client:
                client.close()

    def gitlab_search_code(
        query: str,
        repo: str = "",
        ref: str = "",
        path_prefix: str = "",
        max_results: int = 12,
    ) -> str:
        """在白名单允许的 GitLab 仓库中实时搜索代码关键字、报错文案或函数名（0 本地代码落盘）。

        参数：
            query: 搜索词（如报错文案、路由路径、函数名、协议名）
            repo: 可选，仓库路径或 URL（留空默认查唯一白名单仓库；非白名单仓库将被拦截）
            ref: 可选，分支名/Tag/Commit（留空默认用仓库默认分支）
            path_prefix: 可选，按目录前缀过滤（如 `modules/baby-food` 或 `routes`）
            max_results: 返回条数（1~25，默认 12）
        """
        def _exec(c: GitLabReadOnlyClient) -> str:
            hits = c.search_code(
                query=query,
                repo=repo,
                ref=ref or None,
                path_prefix=path_prefix,
                max_results=max(1, min(int(max_results), 25)),
            )
            proj = c.resolve_project(repo)
            if not hits:
                scope = f"{proj}/{path_prefix.strip('/')}" if path_prefix.strip() else proj
                return f"在 `{scope}` 中未搜到与 `{query}` 匹配的代码片段，可尝试缩短关键字或调用 `gitlab_list_tree`。"
            lines = [f"代码搜索完成（仓库=`{proj}`, query=`{query}`, 命中={len(hits)}条）："]
            for idx, h in enumerate(hits, start=1):
                lines.append(
                    f"\n### [{idx}] `{h['path']}` (约第 {h['startline']} 行, ref=`{h['ref']}`)\n"
                    f"```\n{h['snippet']}\n```"
                )
            lines.append("\n提示：可调用 `gitlab_read_file(file_path=..., start_line=..., end_line=...)` 查看完整上下文源码。")
            return "\n".join(lines)

        return _run(_exec)

    def gitlab_read_file(
        file_path: str,
        repo: str = "",
        ref: str = "",
        start_line: int = 1,
        end_line: int = 120,
    ) -> str:
        """按文件路径（或 GitLab blob 链接）实时读取白名单仓库的带行号源码片段。

        参数：
            file_path: 仓库内文件路径（如 `routes/baby-food.js`）或带行号的完整 GitLab 文件链接
            repo: 可选，仓库路径或 URL（留空默认查唯一白名单仓库）
            ref: 可选，分支/Tag/Commit（留空默认用仓库默认分支）
            start_line: 起始行号（从 1 开始）
            end_line: 结束行号（单次最多读取 250 行）
        """
        def _exec(c: GitLabReadOnlyClient) -> str:
            data = c.read_file(
                file_path=file_path,
                repo=repo,
                ref=ref or None,
                start_line=start_line,
                end_line=end_line,
            )
            header = (
                f"### 源码 `{data['project']}@{data['ref']}` -> `{data['file_path']}` "
                f"(L{data['start_line']}-L{data['end_line']} / 共 {data['total_lines']} 行)"
            )
            return f"{header}\n```\n{data['content']}\n```"

        return _run(_exec)

    def gitlab_list_tree(
        path: str = "",
        repo: str = "",
        ref: str = "",
        recursive: bool = False,
        max_items: int = 80,
    ) -> str:
        """列出白名单 GitLab 仓库指定目录下的文件与子目录结构。

        参数：
            path: 目录路径（留空列出仓库根目录，如 `routes` 或 `modules/baby-food/src`）
            repo: 可选，仓库路径或 URL（留空默认查唯一白名单仓库）
            ref: 可选，分支/Tag/Commit
            recursive: 是否递归列出子目录（大目录建议 False）
            max_items: 最大返回条目数（1~200，默认 80）
        """
        def _exec(c: GitLabReadOnlyClient) -> str:
            items = c.list_tree(
                repo=repo,
                path=path,
                ref=ref or None,
                recursive=recursive,
                max_items=max(1, min(int(max_items), 200)),
            )
            proj = c.resolve_project(repo)
            loc = path.strip("/") or "/"
            if not items:
                return f"仓库 `{proj}` 目录 `{loc}` 下暂无条目。"
            lines = [f"目录 `{proj}:{loc}`（返回 {len(items)} 项）："]
            for it in items:
                icon = "📁" if it["type"] == "tree" else "📄"
                lines.append(f"- {icon} `{it['path']}`")
            return "\n".join(lines)

        return _run(_exec)

    def gitlab_recent_commits(
        file_path: str = "",
        repo: str = "",
        ref: str = "",
        limit: int = 8,
    ) -> str:
        """查看白名单 GitLab 仓库或指定文件/目录的最近提交历史，用于排查近期回归 Bug。

        参数：
            file_path: 可选，限定某个文件或目录（如 `routes/baby-food.js`）
            repo: 可选，仓库路径或 URL（留空默认查唯一白名单仓库）
            ref: 可选，分支/Tag/Commit
            limit: 返回提交条数（1~20，默认 8）
        """
        def _exec(c: GitLabReadOnlyClient) -> str:
            commits = c.recent_commits(
                repo=repo,
                file_path=file_path,
                ref=ref or None,
                limit=max(1, min(int(limit), 20)),
            )
            proj = c.resolve_project(repo)
            scope = f"{proj}:{file_path.strip('/')}" if file_path.strip() else proj
            if not commits:
                return f"`{scope}` 暂无提交记录。"
            lines = [f"最近提交记录（`{scope}`，共 {len(commits)} 条，可用 `gitlab_commit_diff` 查看具体改动）："]
            for cm in commits:
                lines.append(
                    f"- `{cm['short_id']}` ({cm['committed_date'][:19]}, {cm['author_name']}): {cm['title']}"
                )
            return "\n".join(lines)

        return _run(_exec)

    def gitlab_commit_diff(
        commit_sha: str,
        repo: str = "",
        file_path: str = "",
    ) -> str:
        """查看白名单 GitLab 仓库中指定 Commit 的代码 Diff（自动过滤锁文件噪音）。

        参数：
            commit_sha: 提交哈希（短 SHA 或完整 SHA）
            repo: 可选，仓库路径或 URL（留空默认查唯一白名单仓库）
            file_path: 可选，只看某个文件或路径前缀的 Diff
        """
        def _exec(c: GitLabReadOnlyClient) -> str:
            diffs = c.commit_diff(commit_sha=commit_sha, repo=repo, file_path=file_path)
            proj = c.resolve_project(repo)
            if not diffs:
                return f"未找到 `{proj}` 提交 `{commit_sha}` 对应的代码 Diff（可能仅改动锁文件或路径不匹配）。"
            lines = [f"Commit `{commit_sha}` 代码变更（仓库=`{proj}`, 共 {len(diffs)} 个文件）："]
            for d in diffs:
                tag = "新增" if d["new_file"] else ("删除" if d["deleted_file"] else "修改")
                lines.append(f"\n### [{tag}] `{d['new_path']}`\n```diff\n{d['diff']}\n```")
            return "\n".join(lines)

        return _run(_exec)

    return {
        "gitlab_search_code": gitlab_search_code,
        "gitlab_read_file": gitlab_read_file,
        "gitlab_list_tree": gitlab_list_tree,
        "gitlab_recent_commits": gitlab_recent_commits,
        "gitlab_commit_diff": gitlab_commit_diff,
    }


def is_gitlab_code_configured(client: GitLabReadOnlyClient | None = None) -> bool:
    """判断当前环境变量或显式客户端是否已具备 GitLab 只读白名单配置。"""
    if client is not None:
        return client.is_configured
    probe = GitLabReadOnlyClient()
    try:
        return probe.is_configured
    finally:
        probe.close()


def _allowed_projects_hint(client: GitLabReadOnlyClient | None) -> str:
    if client is not None:
        projects = list(client.allowed_projects)
    else:
        probe = GitLabReadOnlyClient()
        try:
            projects = list(probe.allowed_projects)
        finally:
            probe.close()
    if not projects:
        return ""
    return f"\n\n当前白名单允许访问的仓库：{', '.join(f'`{p}`' for p in projects)}（多仓库时请传 `repo` 参数指定目标仓库）。"


def create_gitlab_langchain_tools(
    client: GitLabReadOnlyClient | None = None,
) -> list[Any]:
    """构建 5 个标准 LangChain/LangGraph `@tool`（可插拔挂载到任意 Agent）。"""
    from langchain_core.tools import tool

    hint = _allowed_projects_hint(client)
    handlers = _make_handlers(
        client_factory=(lambda: client) if client is not None else GitLabReadOnlyClient,
        owns_client=client is None,
    )
    built = []
    for name in GITLAB_TOOL_NAMES:
        fn = handlers[name]
        if hint and fn.__doc__:
            fn.__doc__ = fn.__doc__.rstrip() + hint
        built.append(tool(fn))
    return built


def register_gitlab_mcp_tools(
    mcp: Any,
    client: GitLabReadOnlyClient | None = None,
) -> list[str]:
    """将 5 个 GitLab 只读排障工具注册到任意 FastMCP 实例。"""
    hint = _allowed_projects_hint(client)
    handlers = _make_handlers(
        client_factory=(lambda: client) if client is not None else GitLabReadOnlyClient,
        owns_client=client is None,
    )
    for name in GITLAB_TOOL_NAMES:
        fn = handlers[name]
        if hint and fn.__doc__:
            fn.__doc__ = fn.__doc__.rstrip() + hint
        mcp.tool()(fn)
    return list(GITLAB_TOOL_NAMES)
