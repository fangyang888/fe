"""公司研发知识库门面服务（DevKnowledgeBase）：飞书一键增量同步 + 混合检索 + 带出处问答 + Agent 接入。

最简 4 行用法（Notebook / Python 脚本）：
    from langgraph_py.dev_kb import DevKnowledgeBase

    with DevKnowledgeBase() as dev_kb:
        report = dev_kb.sync_feishu()  # 自动读取 .env 飞书配置并增量同步到 data/dev_kb_data/
        print(report.summary())
        qa = dev_kb.ask("获取宝宝月龄用哪个协议？需要传什么参数？")
        qa.show()

命令行用法：
    uv run python -m langgraph_py.dev_kb.service --list-spaces
    uv run python -m langgraph_py.dev_kb.service --sync
    uv run python -m langgraph_py.dev_kb.service --ask "获取宝宝月龄用哪个协议？"
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from langgraph_py.doc_chunking import (
    FeishuClient,
    FeishuSyncSummary,
    FeishuWikiSyncer,
    FileIngestReport,
    FileRecord,
    KnowledgeBaseManager,
    QAResult,
    RetrievalResult,
    StructuredDocument,
    build_kb_agent,
)

from .registry import (
    DEFAULT_COMPANY_KB_ID,
    DEFAULT_DEV_KB_DIR,
    DevKBConfig,
    KBSourceConfig,
    SourceType,
    describe_sources,
    load_dev_kb_config,
    save_dev_kb_config,
)

COMPANY_DEV_AGENT_PROMPT = """你是严谨高效的公司研发知识库与代码排障助手，配备知识库检索/深读工具以及（如已启用）团队 LLM Wiki、GitLab 白名单仓库只读排障工具与公司前端 UI 组件识别工具。
工作规则：
1. 回答任何公司协议、接口参数、SDK 用法、组件 Props 或开发规范前，必须先调用检索工具查证，绝不凭记忆编造路径或字段名；
2. 看到 `{{REF:doc_id|...}}` 占位符或需要完整参数表/代码示例时，按需调用文档深读工具展开原文；优先精读与问题最直接相关的最新/核心卡片（通常 2~5 份即可），避免对明显已标记 `[废弃]` 或无关的卡片批量逐一展开；
3. 遇到 UI 组件选型或用户提供原型图片时，**必须先区分目标是「H5 页面（React）」还是「鸿蒙原生页面（HarmonyOS ArkUI）」，两者完全独立、严禁混用**：
   - **H5 页面（React）**：只调用 `list_ui_components` / `search_ui_components` / `get_ui_component_detail` / `match_prototype_image`（输出 TSX）；
   - **鸿蒙原生页面（ArkUI）**：只调用 `list_harmony_ui_components` / `search_harmony_ui_components` / `get_harmony_ui_component_detail` / `match_harmony_prototype_image`（输出合规 ArkTS + `$r('app.color.dm_*')`）；
   - 若用户未说明目标端别，先结合上下文/截图形态明确判断是 H5 还是鸿蒙，或在答复中明确告知并建议切换；绝不编造组件库不存在的属性；
4. 遇到线上报错、跨文档业务链路或疑似历史踩坑问题时，可先看 `wiki_read_index`（或搜 `dev_wiki`）确认是否已有沉淀案例，再结合仓库 Code 地图与 `gitlab_*` 工具实时核查真实源码和近期提交；若用户明确要求“沉淀/记录到 Wiki”，调用 `wiki_save_note` 归档；
5. 输出直接面向编码实战：先给明确结论/根因，再贴精确文件路径行号、参数表或可复制修复代码示例，最后标注文档、Wiki 或源码出处。"""


class SourceSyncOutcome(BaseModel):
    """单个数据源的统一同步结果包装（兼容 feishu / local / 未来 oss）。"""

    kb_id: str
    source_type: SourceType
    source_uri: str
    added: int = 0
    updated: int = 0
    skipped: int = 0
    deleted: int = 0
    failed: list[str] = Field(default_factory=list)
    detail: str = ""

    def summary(self) -> str:
        return (
            f"🔄 [{self.source_type.value}] kb_id={self.kb_id} | 新增={self.added} | 更新={self.updated} "
            f"| 跳过(0费用)={self.skipped} | 删除={self.deleted} | 失败={len(self.failed)}"
        )


class DevKnowledgeBase:
    """公司研发与个人编程知识库统一管家（底层组合调用 `doc_chunking.KnowledgeBaseManager`）。"""

    def __init__(
        self,
        storage_dir: str | Path = DEFAULT_DEV_KB_DIR,
        config: DevKBConfig | None = None,
        kb: KnowledgeBaseManager | None = None,
        feishu_client: FeishuClient | None = None,
        parser_provider: str | None = None,
        enable_ocr: bool | None = None,
        kb_kwargs: dict[str, Any] | None = None,
    ) -> None:
        self.config = config or load_dev_kb_config(storage_dir=storage_dir)
        self.storage_dir = Path(self.config.storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        self._feishu_client = feishu_client
        self._owns_kb = kb is None

        if kb is not None:
            self.kb = kb
        else:
            resolved_provider = parser_provider or self.config.parser_provider
            resolved_ocr = self.config.enable_ocr if enable_ocr is None else enable_ocr
            extra = dict(kb_kwargs or {})
            p_kwargs = dict(extra.pop("parser_kwargs", {}) or {})
            if resolved_provider == "docling":
                p_kwargs.setdefault("enable_ocr", resolved_ocr)
            self.kb = KnowledgeBaseManager(
                storage_dir=self.storage_dir,
                parser_provider=resolved_provider,
                parser_kwargs=p_kwargs,
                **extra,
            )

    def close(self) -> None:
        if self._owns_kb:
            self.kb.close()

    def __enter__(self) -> "DevKnowledgeBase":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # 飞书知识库同步（公司文档主入口）
    # ------------------------------------------------------------------
    def list_feishu_spaces(self) -> list[dict[str, Any]]:
        """列出当前飞书自建应用有权限访问的全部知识空间。"""
        with FeishuWikiSyncer(kb=self.kb, client=self._feishu_client) as syncer:
            return syncer.list_spaces()

    def sync_feishu(
        self,
        kb_id: str = DEFAULT_COMPANY_KB_ID,
        space_id: str | None = None,
        space_name: str | None = None,
        wiki_url_or_token: str | None = None,
        parent_node_token: str | None = None,
        recursive: bool = True,
        force: bool = False,
        delete_removed: bool = True,
    ) -> FeishuSyncSummary:
        """从飞书知识空间增量拉取公司文档（docx + 上传附件）到 `data/dev_kb_data/`。"""
        # 如果未显式传空间参数，尝试读取已注册配置中的同名 kb_id 配置
        reg = self.config.get_source(kb_id)
        if reg and reg.source_type == SourceType.FEISHU:
            space_id = space_id or reg.space_id
            space_name = space_name or reg.space_name
            wiki_url_or_token = wiki_url_or_token or reg.wiki_url_or_token
            parent_node_token = parent_node_token or reg.parent_node_token

        with FeishuWikiSyncer(kb=self.kb, client=self._feishu_client) as syncer:
            return syncer.sync_space(
                kb_id=kb_id,
                space_id=space_id,
                space_name=space_name,
                wiki_url_or_token=wiki_url_or_token,
                parent_node_token=parent_node_token,
                recursive=recursive,
                force=force,
                delete_removed=delete_removed,
            )

    def sync_local(
        self,
        kb_id: str,
        folder_path: str | Path,
        extensions: tuple[str, ...] = (".md", ".txt", ".pdf", ".docx", ".pptx"),
        recursive: bool = True,
        force: bool = False,
    ) -> list[FileIngestReport]:
        """将本地学习笔记/项目文档目录增量导入到 `data/dev_kb_data/`。"""
        return self.kb.add_folder(
            kb_id=kb_id,
            folder_path=folder_path,
            extensions=extensions,
            recursive=recursive,
            force=force,
        )

    def sync_source(self, source: KBSourceConfig, force: bool = False) -> SourceSyncOutcome:
        """按声明式 `KBSourceConfig` 同步单个数据源（统一分发 feishu / local / 预留 oss）。"""
        if source.source_type == SourceType.FEISHU:
            res = self.sync_feishu(
                kb_id=source.kb_id,
                space_id=source.space_id,
                space_name=source.space_name,
                wiki_url_or_token=source.wiki_url_or_token,
                parent_node_token=source.parent_node_token,
                recursive=source.recursive,
                force=force,
                delete_removed=source.delete_removed,
            )
            return SourceSyncOutcome(
                kb_id=source.kb_id,
                source_type=SourceType.FEISHU,
                source_uri=source.source_uri(),
                added=res.added,
                updated=res.updated,
                skipped=res.skipped,
                deleted=res.deleted,
                failed=list(res.failed),
                detail=res.summary(),
            )

        if source.source_type == SourceType.LOCAL:
            if not source.local_path:
                raise ValueError(f"本地数据源 kb_id={source.kb_id!r} 缺少 local_path 配置")
            reports = self.sync_local(
                kb_id=source.kb_id,
                folder_path=source.local_path,
                extensions=tuple(source.extensions),
                recursive=source.recursive,
                force=force,
            )
            return SourceSyncOutcome(
                kb_id=source.kb_id,
                source_type=SourceType.LOCAL,
                source_uri=source.source_uri(),
                added=sum(1 for r in reports if r.action == "added"),
                updated=sum(1 for r in reports if r.action == "updated"),
                skipped=sum(1 for r in reports if r.action == "skipped"),
                detail=f"本地目录同步完成，共扫描 {len(reports)} 个文件",
            )

        if source.source_type == SourceType.OSS:
            raise NotImplementedError(
                f"阿里云 OSS 数据源 ({source.source_uri()}) 已在 registry 中预留接口，"
                "待启用 OSS 同步时接入 OssBucketSyncer（按 ETag 增量拉取/parse_url）即可。"
            )

        raise ValueError(f"不支持的数据源类型: {source.source_type!r}")

    def sync_all(self, force: bool = False) -> list[SourceSyncOutcome]:
        """一键同步 `config.sources` 中全部已启用的数据源。"""
        outcomes: list[SourceSyncOutcome] = []
        for src in self.config.sources:
            if not src.enabled:
                continue
            outcomes.append(self.sync_source(src, force=force))
        return outcomes

    # ------------------------------------------------------------------
    # 查询、阅读、问答与 Agent 入口
    # ------------------------------------------------------------------
    def list_files(self, kb_id: str | None = None) -> list[FileRecord]:
        return self.kb.list_files(kb_id=kb_id)

    def list_documents(
        self,
        kb_id: str | None = None,
        file_id: str | None = None,
        node_type: str | None = None,
    ) -> list[StructuredDocument]:
        return self.kb.list_documents(kb_id=kb_id, file_id=file_id, node_type=node_type)

    def read_document(self, doc_id: str) -> StructuredDocument | None:
        return self.kb.docstore.get(doc_id)

    def search(
        self,
        query: str,
        kb_id: str | None = None,
        kb_ids: list[str] | None = None,
        top_k: int = 5,
        search_mode: str = "hybrid",
        max_context_tokens: int = 3000,
    ) -> RetrievalResult:
        return self.kb.search(
            kb_id=kb_id,
            kb_ids=kb_ids,
            query=query,
            top_k=top_k,
            search_mode=search_mode,
            max_context_tokens=max_context_tokens,
        )

    def ask(
        self,
        question: str,
        kb_id: str | None = None,
        kb_ids: list[str] | None = None,
        top_k: int = 5,
        search_mode: str = "hybrid",
        max_context_tokens: int = 3000,
    ) -> QAResult:
        return self.kb.ask(
            kb_id=kb_id,
            kb_ids=kb_ids,
            question=question,
            top_k=top_k,
            search_mode=search_mode,
            max_context_tokens=max_context_tokens,
        )

    def ask_stream(
        self,
        question: str,
        kb_id: str | None = None,
        kb_ids: list[str] | None = None,
        top_k: int = 5,
        search_mode: str = "hybrid",
        max_context_tokens: int = 3000,
    ) -> tuple[RetrievalResult, Iterator[str]]:
        return self.kb.ask_stream(
            kb_id=kb_id,
            kb_ids=kb_ids,
            question=question,
            top_k=top_k,
            search_mode=search_mode,
            max_context_tokens=max_context_tokens,
        )

    def build_agent(
        self,
        default_kb_id: str | None = DEFAULT_COMPANY_KB_ID,
        system_prompt: str = COMPANY_DEV_AGENT_PROMPT,
        **kwargs: Any,
    ) -> Any:
        """构建绑定到 `data/dev_kb_data/` 的公司研发 LangGraph Agent。"""
        return build_kb_agent(
            storage_dir=self.storage_dir,
            default_kb_id=default_kb_id,
            system_prompt=system_prompt,
            **kwargs,
        )


def _cli() -> None:
    parser = argparse.ArgumentParser(description="公司研发知识库 CLI（从飞书增量拉取 + 混合检索与问答）")
    parser.add_argument("--storage-dir", default=str(DEFAULT_DEV_KB_DIR), help="知识库目录（默认 data/dev_kb_data）")
    parser.add_argument("--kb-id", default=DEFAULT_COMPANY_KB_ID, help=f"逻辑库 ID（默认 {DEFAULT_COMPANY_KB_ID}）")
    parser.add_argument("--space-id", default=None, help="飞书知识空间 space_id")
    parser.add_argument("--space-name", default=None, help="飞书知识空间名称（如 AI_REG）")
    parser.add_argument("--wiki-url", default=None, help="飞书知识库任意页面链接或 node_token")
    parser.add_argument("--init-config", action="store_true", help="生成默认 data/dev_kb_data/sources.json 配置文件")
    parser.add_argument("--list-spaces", action="store_true", help="列出当前飞书应用可见的知识空间")
    parser.add_argument("--list-files", action="store_true", help="列出当前知识库中已同步的文档")
    parser.add_argument("--sync", action="store_true", help="从飞书知识空间增量同步公司文档")
    parser.add_argument("--force", action="store_true", help="强制全量重同步")
    parser.add_argument("--ask", default=None, help="向公司知识库提问并输出带出处的 Markdown 回答")
    parser.add_argument("--search", default=None, help="仅执行混合检索并打印命中上下文")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()

    if args.init_config:
        cfg = load_dev_kb_config(storage_dir=args.storage_dir)
        saved = save_dev_kb_config(cfg)
        print(f"✅ 已保存配置: {saved}\n" + describe_sources(cfg))
        return

    with DevKnowledgeBase(storage_dir=args.storage_dir) as dev_kb:
        if args.list_spaces:
            spaces = dev_kb.list_feishu_spaces()
            print(f"共找到 {len(spaces)} 个可见飞书知识空间：")
            for sp in spaces:
                print(f"- name={sp.get('name')!r} | space_id={sp.get('space_id')!r} | desc={sp.get('description', '')!r}")
            return

        if args.sync:
            report = dev_kb.sync_feishu(
                kb_id=args.kb_id,
                space_id=args.space_id,
                space_name=args.space_name,
                wiki_url_or_token=args.wiki_url,
                force=args.force,
            )
            print(report.summary())

        if args.list_files:
            records = dev_kb.list_files()
            print(f"当前共入库 {len(records)} 份文档：")
            for r in records:
                print(f"- kb={r.kb_id} | {r.file_name} | status={r.status} | 卡片={r.doc_count} | 切片={r.chunk_count}")

        if args.search:
            res = dev_kb.search(query=args.search, kb_id=args.kb_id or None, top_k=args.top_k)
            print(res.to_markdown(show_trace=True))

        if args.ask:
            qa = dev_kb.ask(question=args.ask, kb_id=args.kb_id or None, top_k=args.top_k)
            print(qa.to_markdown())


if __name__ == "__main__":
    _cli()
