"""精细化切片器公共基类与工具方法（Step 4）。

设计理念：
正文（Step 4）、图片（Step 4）、代码（Step 5）、表格（Step 6）虽然切分算法各不相同，
但它们最终产出的 Chunk 有 3 件完全相同的公共工作：
1. 拼接全模态统一头部（[路径] + [类型] + [上下文]），生成用于检索的 `index_text`；
2. 扫描正文里出现的 `{{REF:doc_id|...}}` 占位符，自动提取去重后的 `referenced_doc_ids`；
3. 按统一格式生成 `chunk_id`（如 `doc_0002_chunk_000`）并统计 `token_count`。

把这 3 件事抽到 `BaseChunker` 里后，4 个子类就只需要专心写各自的切分算法，干净不重复！
"""

from abc import ABC, abstractmethod
import re
from typing import Any

from ..config import ChunkingConfig
from ..schemas import Chunk, NodeType, StructuredDocument
from ..tokenizer import TokenCounter

# 节点类型对应的中文展示标签（放进 index_text 的 `[类型]` 行）
NODE_TYPE_LABELS: dict[NodeType, str] = {
    NodeType.PAGE: "页面",
    NodeType.HEADING: "章节",
    NodeType.PARAGRAPH: "正文",
    NodeType.CODE: "代码",
    NodeType.TABLE: "表格",
    NodeType.IMAGE: "图片",
}

# 匹配 Step 3 插入的占位符：{{REF:doc_0003|类型=表格|摘要=...}}
# 正则拆解（小白可对照复习文档看）：
# - \{\{REF:       匹配字面量 "{{REF:"
# - ([^|}\s]+)     捕获组 1：抓取 doc_id（遇到 "|" 或 "}" 或空白就停）
# - \|[^}]*\}\}    匹配后面的 "|类型=...|摘要=...}}"
REF_PLACEHOLDER_PATTERN = re.compile(r"\{\{REF:([^|}\s]+)\|[^}]*\}\}")


class BaseChunker(ABC):
    """所有模态精细化切片器的抽象基类。"""

    def __init__(
        self,
        config: ChunkingConfig | None = None,
        token_counter: TokenCounter | None = None,
    ) -> None:
        self.config = config or ChunkingConfig()
        self.token_counter = token_counter or TokenCounter(self.config.encoding_name)

    @abstractmethod
    def chunk(self, doc: StructuredDocument) -> list[Chunk]:
        """将单个 StructuredDocument 切分为一个或多个精细 Chunk。"""
        raise NotImplementedError

    def build_index_text(
        self,
        doc: StructuredDocument,
        body: str,
        extra_header_lines: list[str] | None = None,
    ) -> str:
        """构造全模态统一的检索增强文本 `index_text`。

        统一格式示例：
            [路径] 产品手册 / 安装指南
            [类型] 图片
            [上下文] > 注意：户外场景请至少选择 IP65 及以上型号。
            ---
            设备接线示意图 - 标准接线图
        """
        header_lines: list[str] = []

        # 1) 全模态统一面包屑路径
        breadcrumb_str = doc.breadcrumb_path(self.config.breadcrumb_separator)
        if breadcrumb_str:
            header_lines.append(f"[路径] {breadcrumb_str}")

        # 2) 明确模态类型
        type_label = NODE_TYPE_LABELS.get(doc.node_type, doc.node_type.value)
        header_lines.append(f"[类型] {type_label}")

        # 3) 针对代码/表格/图片：注入 Step 3 抓取的紧邻前文，补足业务语境
        if doc.surrounding_context.strip():
            header_lines.append(f"[上下文] {doc.surrounding_context.strip()}")

        # 4) 允许具体模态追加额外元信息行（例如代码块的 “[语言] python”）
        if extra_header_lines:
            header_lines.extend(line for line in extra_header_lines if line.strip())

        if not header_lines:
            return body
        return "\n".join(header_lines) + "\n---\n" + body

    @staticmethod
    def extract_ref_doc_ids(text: str) -> list[str]:
        """从文本中提取所有 {{REF:doc_id|...}} 的 doc_id，按首次出现顺序去重。"""
        found = REF_PLACEHOLDER_PATTERN.findall(text)
        # dict.fromkeys(...) 是 Python 3.7+ 经典的“保序去重”一行写法
        return list(dict.fromkeys(found))

    def make_chunk(
        self,
        doc: StructuredDocument,
        chunk_index: int,
        content: str,
        index_body: str | None = None,
        extra_header_lines: list[str] | None = None,
        extra_meta: dict[str, Any] | None = None,
    ) -> Chunk:
        """统一组装并返回一个合法的 Chunk 对象。

        参数说明：
            doc: 来源 StructuredDocument
            chunk_index: 在当前 Document 内的切片序号（0, 1, 2...）
            content: 干净的展示文本（喂给 LLM 看）
            index_body: 用于拼 index_text 的主体文本（默认与 content 相同）
            extra_header_lines: 额外注入到 index_text 头部的元信息行
            extra_meta: 本切片特有的扩展元数据（如 image_id、table_row_range）
        """
        body_for_index = content if index_body is None else index_body
        index_text = self.build_index_text(
            doc=doc,
            body=body_for_index,
            extra_header_lines=extra_header_lines,
        )

        # 合并文档级元数据与切片级元数据（不修改原 doc.meta）
        merged_meta = dict(doc.meta)
        if extra_meta:
            merged_meta.update(extra_meta)

        return Chunk(
            chunk_id=f"{doc.doc_id}_chunk_{chunk_index:03d}",
            doc_id=doc.doc_id,
            kb_id=doc.kb_id,
            file_id=doc.file_id,
            parent_doc_id=doc.parent_id,
            source_id=doc.source_id,
            node_type=doc.node_type,
            chunk_index=chunk_index,
            breadcrumbs=list(doc.breadcrumbs),
            index_text=index_text,
            content=content,
            token_count=self.token_counter.count(index_text),
            referenced_doc_ids=self.extract_ref_doc_ids(content),
            meta=merged_meta,
        )
