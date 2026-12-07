"""Step 14：飞书知识库自动增量同步器（FeishuWikiSyncer）。

核心能力（把飞书知识库直接当成免费的在线文档管理后台）：
1. 【原生飞书文档（docx）】：直接拉取结构化 blocks -> `FeishuDocParser` -> `TreeNode` -> `kb.add_tree(...)`；
2. 【上传的附件文件（file）】：如你在飞书知识库里上传的 `.md` / `.txt` / `.pdf` / `.docx` / `.pptx` / 图片，
   自动下载到本地缓存目录 -> `kb.add_file(...)`（自动走当前配置的 Docling 免费解析器或阿里云解析器）；
3. 【双重省钱增量同步】：
   - 第一层：用飞书节点的 `obj_edit_time`（最后编辑时间戳）生成版本指纹，没改过的文档连下载/拉 blocks 都不做，0 费用秒跳过！
   - 第二层：即使改了一篇长文档里的两段话，底层 `SQLiteEmbeddingCache` 依然命中未改动切片的向量缓存！
4. 【支持粘贴链接】：不懂 `space_id` 也没关系，直接传知识库任意一页的链接（如 `https://xxx.feishu.cn/wiki/Dk08...`），
   自动反查所属 `space_id` 并同步整个知识空间！
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from .kb_manager import FileIngestReport, KnowledgeBaseManager
from .parsers.feishu_parser import FeishuClient, FeishuDocParser, extract_wiki_node_token
from .storage import compute_text_sha256

SUPPORTED_UPLOAD_EXTENSIONS: tuple[str, ...] = (
    ".md",
    ".markdown",
    ".txt",
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
    ".html",
    ".htm",
    ".png",
    ".jpg",
    ".jpeg",
)


def _sanitize_filename(name: str) -> str:
    """把飞书节点标题清洗为安全文件名（去掉路径分隔符和非法字符）。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip(" ._")
    return cleaned or "untitled"


class FeishuSyncSummary(BaseModel):
    """单次飞书知识库同步的完整汇总报告。"""

    kb_id: str
    space_id: str
    space_name: str = ""
    total_nodes: int = 0
    added: int = 0
    updated: int = 0
    skipped: int = 0
    deleted: int = 0
    unsupported: list[str] = Field(default_factory=list)
    failed: list[str] = Field(default_factory=list)
    reports: list[FileIngestReport] = Field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"🔄 飞书知识库同步完成 | space={self.space_name or self.space_id} -> kb_id={self.kb_id}",
            f"   扫描节点={self.total_nodes} | 新增={self.added} | 更新={self.updated} "
            f"| 跳过(0费用)={self.skipped} | 删除={self.deleted}",
        ]
        if self.unsupported:
            lines.append(f"   ⏭️  暂不支持类型({len(self.unsupported)}): {', '.join(self.unsupported[:5])}")
        if self.failed:
            lines.append(f"   ❌ 失败({len(self.failed)}): {'; '.join(self.failed[:3])}")
        return "\n".join(lines)


class FeishuWikiSyncer:
    """将飞书知识库（Wiki Space）增量同步到本地 `KnowledgeBaseManager` 的管家类。"""

    def __init__(
        self,
        kb: KnowledgeBaseManager,
        client: FeishuClient | None = None,
        doc_parser: FeishuDocParser | None = None,
        download_dir: str | Path | None = None,
    ) -> None:
        self.kb = kb
        self._owns_client = client is None
        self.client = client or FeishuClient()
        self.doc_parser = doc_parser or FeishuDocParser(client=self.client)
        self.download_dir = Path(download_dir) if download_dir else (kb.storage_dir / "feishu_downloads")
        self.download_dir.mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> "FeishuWikiSyncer":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def list_spaces(self) -> list[dict[str, Any]]:
        """列出当前飞书自建应用可见的所有知识空间。"""
        return self.client.list_spaces()

    def resolve_space(
        self,
        space_id: str | None = None,
        space_name: str | None = None,
        wiki_url_or_token: str | None = None,
    ) -> tuple[str, str]:
        """自动解析目标知识空间的 `(space_id, space_name)`。

        优先级：
        1. 显式 `space_id`
        2. 传入任意飞书知识库页面链接或 `node_token`（自动调用 `get_wiki_node` 反查 `space_id`）
        3. 按 `space_name` 在可见知识空间中匹配
        4. `.env` 中的 `FEISHU_SPACE_ID`
        5. 如果应用仅可见 1 个知识空间，自动选中该空间
        """
        load_dotenv(override=False)

        if space_id:
            return space_id.strip(), space_name or space_id.strip()

        if wiki_url_or_token:
            node = self.client.get_wiki_node(extract_wiki_node_token(wiki_url_or_token))
            sid = str(node.get("space_id") or "").strip()
            if not sid:
                raise ValueError(f"无法从节点 {wiki_url_or_token!r} 解析出 space_id，请检查应用是否有权访问该知识库。")
            return sid, space_name or sid

        env_space_id = (os.getenv("FEISHU_SPACE_ID") or "").strip()
        if env_space_id and not space_name:
            return env_space_id, env_space_id

        spaces = self.list_spaces()
        if not spaces:
            raise ValueError(
                "当前飞书应用还没有任何可访问的知识空间！\n"
                "请打开你的飞书知识库 -> 知识库设置 -> 成员设置 -> 添加成员，把你的自建应用加为「可阅读」成员。"
            )

        if space_name:
            for sp in spaces:
                if str(sp.get("name") or "").strip() == space_name.strip():
                    return str(sp["space_id"]), str(sp["name"])
            available = [f"{sp.get('name')} ({sp.get('space_id')})" for sp in spaces]
            raise ValueError(f"找不到名为 {space_name!r} 的知识空间。当前可见空间: {available}")

        if len(spaces) == 1:
            return str(spaces[0]["space_id"]), str(spaces[0].get("name") or spaces[0]["space_id"])

        available = [f"{sp.get('name')} ({sp.get('space_id')})" for sp in spaces]
        raise ValueError(
            f"检测到多个可见飞书知识空间，请通过 space_id / space_name / wiki_url_or_token 指定其一：{available}"
        )

    def sync_space(
        self,
        kb_id: str,
        space_id: str | None = None,
        space_name: str | None = None,
        wiki_url_or_token: str | None = None,
        parent_node_token: str | None = None,
        recursive: bool = True,
        force: bool = False,
        delete_removed: bool = False,
    ) -> FeishuSyncSummary:
        """一键增量同步飞书知识空间里的所有新版文档（docx）和上传文件（file）到本地知识库。"""
        resolved_space_id, resolved_space_name = self.resolve_space(
            space_id=space_id,
            space_name=space_name,
            wiki_url_or_token=wiki_url_or_token,
        )
        nodes = self.client.list_wiki_nodes(
            space_id=resolved_space_id,
            parent_node_token=parent_node_token,
            recursive=recursive,
        )

        summary = FeishuSyncSummary(
            kb_id=kb_id,
            space_id=resolved_space_id,
            space_name=resolved_space_name,
            total_nodes=len(nodes),
        )
        active_file_names: set[str] = set()

        for node in nodes:
            node_token = str(node.get("node_token") or "")
            obj_token = str(node.get("obj_token") or "")
            obj_type = str(node.get("obj_type") or "").lower()
            title = str(node.get("title") or node_token or "未命名文档").strip()
            wiki_path = str(node.get("wiki_path") or title)
            edit_time = str(node.get("obj_edit_time") or node.get("node_create_time") or "")

            if not obj_token:
                continue

            # 用稳定标识构造 kb 内的逻辑文件名，避免不同目录下同名文档撞车
            logical_name = f"feishu/{node_token}_{_sanitize_filename(title)}"
            active_file_names.add(logical_name)

            # 版本指纹（只要飞书里没编辑过，连远端 blocks 拉取和文件下载都直接跳过，极速 0 费用！）
            version_hash = compute_text_sha256(f"feishu:{obj_type}:{obj_token}:{edit_time}:{title}")

            try:
                if obj_type == "docx":
                    report = self._sync_docx_node(
                        kb_id=kb_id,
                        space_id=resolved_space_id,
                        logical_name=logical_name,
                        obj_token=obj_token,
                        title=title,
                        wiki_path=wiki_path,
                        node_token=node_token,
                        version_hash=version_hash,
                        force=force,
                    )
                elif obj_type == "file":
                    report = self._sync_file_node(
                        kb_id=kb_id,
                        space_id=resolved_space_id,
                        logical_name=logical_name,
                        obj_token=obj_token,
                        title=title,
                        node_token=node_token,
                        version_hash=version_hash,
                        force=force,
                    )
                else:
                    summary.unsupported.append(f"{title} ({obj_type or 'unknown'})")
                    continue

                if report is None:
                    summary.unsupported.append(f"{title} (file格式暂不支持)")
                    continue

                summary.reports.append(report)
                if report.action == "added":
                    summary.added += 1
                elif report.action == "updated":
                    summary.updated += 1
                elif report.action == "skipped":
                    summary.skipped += 1
            except Exception as exc:
                summary.failed.append(f"{title}: {type(exc).__name__}: {exc}")

        # 可选：如果飞书知识库中删掉了某些文档，同步从本地 Milvus + SQLite 清理
        if delete_removed:
            prefix = f"feishu://{resolved_space_id}/"
            for rec in self.kb.list_files(kb_id=kb_id):
                if rec.file_path.startswith(prefix) and rec.file_name not in active_file_names:
                    if self.kb.delete_file(rec.file_id):
                        summary.deleted += 1

        return summary

    def _sync_docx_node(
        self,
        kb_id: str,
        space_id: str,
        logical_name: str,
        obj_token: str,
        title: str,
        wiki_path: str,
        node_token: str,
        version_hash: str,
        force: bool,
    ) -> FileIngestReport:
        """增量同步单篇飞书新版云文档（docx）。"""
        existing = self.kb.docstore.get_file_by_name(kb_id=kb_id, file_name=logical_name)
        if existing and existing.status == "ready" and existing.content_hash == version_hash and not force:
            return FileIngestReport(
                action="skipped",
                kb_id=kb_id,
                file_id=existing.file_id,
                file_name=logical_name,
                content_hash=version_hash,
                doc_count=existing.doc_count,
                chunk_count=existing.chunk_count,
                cache_hits=0,
                api_embedded=0,
            )

        blocks = self.client.list_docx_blocks(obj_token)
        tree = self.doc_parser.parse_blocks(
            blocks=blocks,
            source_id=logical_name,
            page_title=wiki_path,
        )
        return self.kb.add_tree(
            kb_id=kb_id,
            tree=tree,
            file_name=logical_name,
            content_hash=version_hash,
            file_path=f"feishu://{space_id}/{node_token}/docx/{obj_token}",
            force=force,
        )

    def _sync_file_node(
        self,
        kb_id: str,
        space_id: str,
        logical_name: str,
        obj_token: str,
        title: str,
        node_token: str,
        version_hash: str,
        force: bool,
    ) -> FileIngestReport | None:
        """增量同步飞书知识库中上传的本地文件（如 .md / .pdf / .docx / .pptx / 图片）。"""
        suffix = Path(title).suffix.lower()
        if suffix not in SUPPORTED_UPLOAD_EXTENSIONS:
            return None

        existing = self.kb.docstore.get_file_by_name(kb_id=kb_id, file_name=logical_name)
        if existing and existing.status == "ready" and existing.content_hash == version_hash and not force:
            return FileIngestReport(
                action="skipped",
                kb_id=kb_id,
                file_id=existing.file_id,
                file_name=logical_name,
                content_hash=version_hash,
                doc_count=existing.doc_count,
                chunk_count=existing.chunk_count,
                cache_hits=0,
                api_embedded=0,
            )

        local_name = f"{node_token}_{_sanitize_filename(title)}"
        if not local_name.lower().endswith(suffix):
            local_name = f"{local_name}{suffix}"
        local_path = self.download_dir / local_name
        self.client.download_drive_file(file_token=obj_token, dest_path=local_path)

        # 复用当前 kb.pipeline.parser（默认 Docling 免费解析，也可无缝切换阿里云！）
        tree = self.kb.pipeline.parser.parse_file(file_path=local_path, page_title=Path(title).stem)
        return self.kb.add_tree(
            kb_id=kb_id,
            tree=tree,
            file_name=logical_name,
            content_hash=version_hash,
            file_path=f"feishu://{space_id}/{node_token}/file/{obj_token}",
            force=force,
        )
