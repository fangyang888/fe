"""公司研发 & 个人编程知识库 MCP Server（支持本地 stdio + 局域网 Streamable HTTP / SSE 服务端）。

两种使用方式：
1. 【推荐：本机当公司内网服务器，发 URL 给同事用（源码与密钥 0 泄露）】
   uv run python -m langgraph_py.dev_kb.mcp_server --transport streamable-http --host 0.0.0.0 --port 8765

   服务端模式下自动开启：
   - 进程内单例持有 DevKnowledgeBase + 线程锁（彻底解决 Milvus Lite 并发文件锁冲突，查询从秒级降至毫秒级）；
   - 放开局域网 Host 校验（支持同事通过 `http://<你的内网IP>:8765/mcp` 直接连接）；
   - 启动时自动打印本机局域网 IP 和可直接发给同事复制的 MCP 客户端配置 JSON。

2. 【单人本机 stdio 模式】
   uv run python -m langgraph_py.dev_kb.mcp_server
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
import json
from pathlib import Path
import platform
import socket
import subprocess
import threading
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from langgraph_py.doc_chunking import NodeType

from .registry import DEFAULT_COMPANY_KB_ID, DEFAULT_DEV_KB_DIR, load_dev_kb_config
from .service import DevKnowledgeBase


def _parse_kb_ids(raw: str) -> list[str] | None:
    parts = [p.strip() for p in (raw or "").replace("，", ",").split(",") if p.strip()]
    return parts or None


def detect_lan_ip() -> str:
    """探测本机真实局域网 IPv4 地址（优先读物理网卡 en0/en1，避开 VPN/Clash 等 utun 虚拟网卡地址）。"""
    if platform.system() == "Darwin":
        for iface in ("en0", "en1", "en2", "en3"):
            try:
                proc = subprocess.run(
                    ["ipconfig", "getifaddr", iface],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                )
                ip = proc.stdout.strip()
                if proc.returncode == 0 and ip and not ip.startswith(("127.", "169.254.")):
                    return ip
            except Exception:
                continue

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        return ip or "127.0.0.1"
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def build_client_mcp_config(url: str, server_name: str = "dev-kb") -> dict[str, Any]:
    """生成可直接发给同事复制的远程 MCP 客户端配置 JSON。"""
    return {
        "mcpServers": {
            server_name: {
                "url": url,
            }
        }
    }


def format_lan_startup_banner(
    host: str,
    port: int,
    transport: str,
    storage_dir: Path,
) -> str:
    """格式化启动提示：展示本机地址、局域网地址和同事即拷即用的 JSON 配置。"""
    path = "/mcp" if transport == "streamable-http" else "/sse"
    lan_ip = detect_lan_ip() if host in ("0.0.0.0", "::", "") else host
    local_url = f"http://127.0.0.1:{port}{path}"
    lan_url = f"http://{lan_ip}:{port}{path}"
    hostname = socket.gethostname()
    bonjour_url = f"http://{hostname}.local:{port}{path}" if not hostname.endswith(".local") else f"http://{hostname}:{port}{path}"
    client_json = json.dumps(build_client_mcp_config(lan_url), ensure_ascii=False, indent=2)

    lines = [
        "=" * 68,
        f"🚀 dev-kb MCP 服务端已启动 ({transport})",
        f"   知识库目录 : {storage_dir.resolve()}",
        f"   本机连接   : {local_url}",
        f"   局域网连接 : {lan_url}",
        f"   Mac 域名   : {bonjour_url}",
        "-" * 68,
        "📋 发给同事的 MCP 配置（直接粘贴到 Cursor / Antigravity / Claude Code）：",
        client_json,
        "-" * 68,
        "💡 提示：白天防 Mac 自动休眠可用 `caffeinate -s uv run python -m langgraph_py.dev_kb.mcp_server --transport streamable-http`",
        "=" * 68,
    ]
    return "\n".join(lines)


class _ManagedDevKB:
    """管理 DevKnowledgeBase 生命周期：
    - `persistent=True`（HTTP/SSE 服务端模式）：进程内单例 + 线程锁，避免 Milvus Lite 并发冲突并大幅提速；
    - `persistent=False`（stdio 模式）：每次调用随开随关，不长期占用本地文件锁。
    """

    def __init__(
        self,
        storage_dir: Path,
        kb_kwargs: dict[str, Any] | None = None,
        persistent: bool = False,
    ) -> None:
        self.storage_dir = storage_dir
        self.kb_kwargs = dict(kb_kwargs or {})
        self.persistent = persistent
        self._lock = threading.RLock()
        self._instance: DevKnowledgeBase | None = None

    @contextmanager
    def acquire(self) -> Iterator[DevKnowledgeBase]:
        if not self.persistent:
            with self._lock:
                with DevKnowledgeBase(storage_dir=self.storage_dir, kb_kwargs=self.kb_kwargs) as dev_kb:
                    yield dev_kb
            return

        with self._lock:
            if self._instance is None:
                self._instance = DevKnowledgeBase(storage_dir=self.storage_dir, kb_kwargs=self.kb_kwargs)
            yield self._instance

    def close(self) -> None:
        with self._lock:
            if self._instance is not None:
                self._instance.close()
                self._instance = None


def create_dev_kb_mcp_server(
    storage_dir: str | Path = DEFAULT_DEV_KB_DIR,
    kb_kwargs: dict[str, Any] | None = None,
    host: str = "127.0.0.1",
    port: int = 8765,
    persistent_kb: bool = False,
    stateless_http: bool = True,
    include_gitlab_tools: bool = True,
    gitlab_client: Any = None,
    include_wiki_tools: bool = True,
    wiki_dir: str | Path | None = None,
    include_ui_component_tools: bool = True,
    ui_components_dir: str | Path | None = None,
    harmony_ui_components_dir: str | Path | None = None,
    ui_vision_client: Any = None,
) -> FastMCP:
    """构建绑定到指定 `dev_kb_data` 目录的 FastMCP 实例。"""
    resolved_dir = Path(storage_dir)
    manager = _ManagedDevKB(
        storage_dir=resolved_dir,
        kb_kwargs=kb_kwargs,
        persistent=persistent_kb,
    )

    @asynccontextmanager
    async def _lifespan(_server: FastMCP[Any]) -> AsyncIterator[None]:
        try:
            yield
        finally:
            manager.close()

    # 局域网监听（0.0.0.0）时关闭仅限 localhost 的 Host 校验，允许同事用内网 IP / .local 域名访问
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=False)
        if host not in ("127.0.0.1", "localhost", "::1")
        else None
    )

    mcp = FastMCP(
        "dev-kb",
        instructions="公司研发与个人编程知识库检索服务（基于 doc_chunking 混合检索与父子文档展开）。",
        host=host,
        port=port,
        stateless_http=stateless_http,
        lifespan=_lifespan,
        transport_security=security,
    )
    # 挂载管理器引用，便于测试或外部优雅释放连接
    mcp._dev_kb_manager = manager  # type: ignore[attr-defined]

    @mcp.tool()
    def list_dev_kbs() -> str:
        """查看当前研发知识库（公司库 + 个人编程学习库）的所有逻辑分库、数据源与已入库统计。"""
        cfg = load_dev_kb_config(storage_dir=resolved_dir)
        with manager.acquire() as dev_kb:
            files = dev_kb.list_files()

        file_counts = Counter(f.kb_id for f in files)
        chunk_counts: Counter[str] = Counter()
        for f in files:
            chunk_counts[f.kb_id] += f.chunk_count

        known_ids = list(dict.fromkeys([s.kb_id for s in cfg.sources] + list(file_counts.keys())))
        if not known_ids:
            return f"研发知识库目录 `{cfg.storage_dir}` 暂无已配置或已入库的知识库。"

        lines = [f"研发知识库目录：`{cfg.storage_dir}`（共 {len(files)} 份已入库文档）"]
        for kid in known_ids:
            src = cfg.get_source(kid)
            src_info = f"type={src.source_type.value} | uri={src.source_uri()}" if src else "type=manual"
            desc = f" | {src.description}" if (src and src.description) else ""
            lines.append(
                f"- kb_id=`{kid}` | 文档={file_counts.get(kid, 0)} | 切片={chunk_counts.get(kid, 0)} | {src_info}{desc}"
            )
        return "\n".join(lines)

    @mcp.tool()
    def list_dev_files(kb_id: str = "") -> str:
        """列出研发知识库中已同步的文档清单。kb_id 留空则返回全部研发分库的文档。"""
        target = kb_id.strip() or None
        with manager.acquire() as dev_kb:
            records = dev_kb.list_files(kb_id=target)

        if not records:
            scope = f"kb_id=`{target}`" if target else "当前研发知识库"
            return f"{scope} 暂无已同步文档。可先运行同步命令或调用 sync_dev_feishu。"

        lines = [f"共找到 {len(records)} 份研发文档："]
        for r in records:
            lines.append(
                f"- kb_id=`{r.kb_id}` | file_id=`{r.file_id}` | 文件名=`{r.file_name}` "
                f"| 状态={r.status} | 卡片={r.doc_count} | 切片={r.chunk_count}"
            )
        return "\n".join(lines)

    @mcp.tool()
    def search_dev_kb(
        query: str,
        kb_ids: str = "",
        top_k: int = 5,
        search_mode: str = "hybrid",
    ) -> str:
        """在公司研发知识库与个人编程学习库中执行混合检索（向量 + BM25 + 父子展开）。

        参数：
            query: 问题、协议路径、函数名或关键词（如 `tools/babyFeed/getBabyMonth` 或 `JS 闭包`）
            kb_ids: 可选，逗号分隔的逻辑库 ID 列表（如 `company_feishu` 或 `company_feishu,study_frontend_js`）；留空则搜全部研发库
            top_k: 返回条数，默认 5（1~12）
            search_mode: 检索模式 `hybrid`（默认推荐）| `bm25`（0 费用精确协议/标识符搜索）| `vector`
        """
        parsed_ids = _parse_kb_ids(kb_ids)
        safe_k = max(1, min(int(top_k), 12))
        mode = search_mode if search_mode in ("hybrid", "bm25", "vector") else "hybrid"

        with manager.acquire() as dev_kb:
            res = dev_kb.search(
                query=query,
                kb_ids=parsed_ids,
                top_k=safe_k,
                search_mode=mode,
            )

        scope_label = ",".join(parsed_ids) if parsed_ids else "ALL_DEV_KBS"
        if not res.hits:
            return (
                f"未检索到与 `{query}` 相关的研发文档（scope={scope_label}, mode={mode}）。"
                "建议换关键词、改用 search_mode='bm25'，或先调用 list_dev_files 查看已有文档。"
            )

        header = [
            f"检索完成（query=`{query}`, scope=`{scope_label}`, mode=`{mode}`, 命中={len(res.hits)}条）：",
            "命中索引（如需读取完整参数表/代码块或父章节，请将 doc_id 或 parent_id 传给 read_dev_doc）：",
        ]
        for idx, h in enumerate(res.hits, start=1):
            path = " / ".join(h.breadcrumbs) if h.breadcrumbs else h.doc_id
            header.append(
                f"  [{idx}] kb=`{h.kb_id}` | doc_id=`{h.doc_id}` | parent_id=`{h.parent_doc_id or 'None'}` "
                f"| 类型={h.node_type} | 通道={h.retrieval_channel} | 得分={h.score} | 路径={path}"
            )

        return "\n".join(header) + "\n\n---\n\n" + res.assembled_context

    @mcp.tool()
    def read_dev_doc(doc_id: str) -> str:
        """按 doc_id 读取研发知识库中的完整逻辑文档卡片（完整协议参数表 / 代码示例 / 章节正文）。"""
        cleaned = doc_id.strip()
        with manager.acquire() as dev_kb:
            doc = dev_kb.read_document(cleaned)

        if doc is None:
            return f"未找到 doc_id=`{cleaned}` 对应的研发文档卡片。"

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

    @mcp.tool()
    def sync_dev_feishu(
        kb_id: str = DEFAULT_COMPANY_KB_ID,
        delete_removed: bool = True,
        force: bool = False,
    ) -> str:
        """按需触发一次飞书知识空间增量同步（仅在飞书更新/新增文档后调用，未改动文档 0 费用跳过）。"""
        with manager.acquire() as dev_kb:
            report = dev_kb.sync_feishu(
                kb_id=kb_id.strip() or DEFAULT_COMPANY_KB_ID,
                delete_removed=delete_removed,
                force=force,
            )
        return report.summary()

    # 可选松耦合挂载独立包 `gitlab_code` 的只读排障工具；剥离该目录后不影响 dev_kb MCP
    if include_gitlab_tools:
        try:
            from langgraph_py.gitlab_code import is_gitlab_code_configured, register_gitlab_mcp_tools

            if gitlab_client is not None or is_gitlab_code_configured():
                register_gitlab_mcp_tools(mcp, client=gitlab_client)
        except ImportError:
            pass

    # 可选松耦合挂载独立包 `llm_wiki` 的团队百科工具；写入时顺带增量同步进 dev_wiki 分库
    if include_wiki_tools:
        try:
            from langgraph_py.llm_wiki import register_wiki_mcp_tools

            def _index_wiki_file(saved_path: Path) -> None:
                try:
                    with manager.acquire() as dev_kb:
                        dev_kb.kb.add_file(kb_id="dev_wiki", file_path=saved_path)
                except Exception:
                    pass

            register_wiki_mcp_tools(mcp, wiki_dir=wiki_dir, on_saved=_index_wiki_file)
        except ImportError:
            pass

    # 可选松耦合挂载独立包 `ui_components`：H5 React 与 HarmonyOS 原生分目录、分库、分工具彻底隔离
    if include_ui_component_tools:
        try:
            from langgraph_py.ui_components import (
                DEFAULT_HARMONY_UI_COMPONENTS_KB_ID,
                DEFAULT_UI_COMPONENTS_KB_ID,
                register_harmony_ui_component_mcp_tools,
                register_ui_component_mcp_tools,
            )

            resolved_h5_dir = Path(ui_components_dir) if ui_components_dir else (resolved_dir / "ui_components")
            resolved_hm_dir = (
                Path(harmony_ui_components_dir)
                if harmony_ui_components_dir
                else (resolved_dir / "harmony_ui_components")
            )

            def _make_kb_search(target_kb: str):
                def _search(query: str, top_k: int) -> list[str]:
                    try:
                        with manager.acquire() as dev_kb:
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

            def _make_kb_indexer(target_kb: str):
                def _index(md_path: Path) -> None:
                    try:
                        with manager.acquire() as dev_kb:
                            dev_kb.kb.add_file(kb_id=target_kb, file_path=md_path)
                    except Exception:
                        pass

                return _index

            # 1) H5 React 组件库工具组
            register_ui_component_mcp_tools(
                mcp,
                root_dir=resolved_h5_dir,
                kb_search_fn=_make_kb_search(DEFAULT_UI_COMPONENTS_KB_ID),
                on_markdown_written=_make_kb_indexer(DEFAULT_UI_COMPONENTS_KB_ID),
                vision_client=ui_vision_client,
            )
            # 2) HarmonyOS 原生组件库工具组（独立目录 + 独立分库）
            register_harmony_ui_component_mcp_tools(
                mcp,
                root_dir=resolved_hm_dir,
                kb_search_fn=_make_kb_search(DEFAULT_HARMONY_UI_COMPONENTS_KB_ID),
                on_markdown_written=_make_kb_indexer(DEFAULT_HARMONY_UI_COMPONENTS_KB_ID),
                vision_client=ui_vision_client,
            )
        except ImportError:
            pass

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="启动公司研发知识库 MCP Server（支持 stdio / streamable-http / sse）")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http", "sse"),
        default="stdio",
        help="传输模式：本机 stdio（默认）| 局域网服务端推荐 streamable-http | 兼容旧客户端 sse",
    )
    parser.add_argument("--host", default=None, help="HTTP/SSE 监听地址（默认 0.0.0.0）")
    parser.add_argument("--port", type=int, default=8765, help="HTTP/SSE 监听端口（默认 8765）")
    parser.add_argument("--storage-dir", default=str(DEFAULT_DEV_KB_DIR), help="知识库目录（默认 data/dev_kb_data）")
    args = parser.parse_args()

    transport: Literal["stdio", "streamable-http", "sse"] = args.transport
    is_http = transport in ("streamable-http", "sse")
    host = args.host or ("0.0.0.0" if is_http else "127.0.0.1")
    storage_dir = Path(args.storage_dir)

    server = create_dev_kb_mcp_server(
        storage_dir=storage_dir,
        host=host,
        port=args.port,
        persistent_kb=is_http,
    )

    if is_http:
        print(
            format_lan_startup_banner(
                host=host,
                port=args.port,
                transport=transport,
                storage_dir=storage_dir,
            ),
            flush=True,
        )

    server.run(transport=transport)


if __name__ == "__main__":
    main()
