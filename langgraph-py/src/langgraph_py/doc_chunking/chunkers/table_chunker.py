"""表格精细化切片器（Step 6）。

对应设计文档第 5.3 节与第二张架构图“图 5：表格”的升级最优策略：

1. 【先归一化（TableNormalizer）】：
   不管输入来自 Markdown 还是未来来自 PDF/Word，先统一压平多级表头、补齐列数、按需填充合并单元格。

2. 【分支 1：小表整体保留（<= table_keep_whole_max_tokens，默认 600 tokens）】：
   整张表保留为 1 个 Chunk，不拆行！方便大模型准确回答“哪款功率最大”“总共有哪些型号”等对比/聚合类问题。

3. 【分支 2：大表按多行打包 + 每块重复表头（> 600 tokens）】：
   【绝不强行每行切 1 块！】
   每一块固定带上压平后的首行表头，再往里逐行累加数据行，直到快超过 `table_chunk_target_tokens`（默认 550 tokens）时封包；
   开启下一块时再次重复表头，并把当前块覆盖的 1-based 行范围（如 `1-8/30`）写入头部与 meta。

4. 【分支 3：极端超宽单行兜底（单行 + 表头本身就超过 550 tokens）】：
   遇到某一行包含十几列、且格子里面塞满几百字长段落的“巨无霸行”，
   自动将该行转为 `列名: 值` 键值对清单，复用 `TextChunker.split_text(...)` 安全切分，
   保证绝对不会超限、绝不丢失列名语义！
"""

from ..schemas import Chunk, StructuredDocument
from ..table_normalizer import NormalizedTable, TableNormalizer
from .base import BaseChunker
from .text_chunker import TextChunker


class TableChunker(BaseChunker):
    """负责切分 TABLE（二维表格）的精细化切片器。"""

    def chunk(self, doc: StructuredDocument) -> list[Chunk]:
        """将一个表格 StructuredDocument 切分为 1 个（或大表时的多个）Chunk。"""
        if not doc.indexable or not doc.content.strip():
            return []

        # -----------------------------------------------------
        # 第 0 步：表格预处理归一化（支持单级表头 / 多级表头 / 纯 Markdown 兜底）
        # -----------------------------------------------------
        normalizer = TableNormalizer()
        table = normalizer.normalize(
            headers=doc.meta.get("headers"),
            rows=doc.meta.get("rows"),
            header_rows=doc.meta.get("header_rows"),
            raw_markdown=doc.content,
            forward_fill_cols=doc.meta.get("forward_fill_cols"),
        )

        # 极端兜底：如果解析不出任何行列，退化为普通文本整块保留
        if not table.headers and not table.rows:
            return [
                self.make_chunk(
                    doc=doc,
                    chunk_index=0,
                    content=doc.content.strip(),
                    extra_meta={"is_split_table": False, "split_strategy": "raw_fallback"},
                )
            ]

        full_md = table.to_markdown()
        total_rows = table.num_rows
        col_summary = " / ".join(table.headers[:6]) + (" ..." if len(table.headers) > 6 else "")

        # -----------------------------------------------------
        # 分支 1：小表整体保留（<= table_keep_whole_max_tokens，默认 600 tokens）
        # -----------------------------------------------------
        if self.token_counter.count(full_md) <= self.config.table_keep_whole_max_tokens:
            extra_headers = [f"[表格信息] 列: {col_summary} | 共 {total_rows} 行"]
            return [
                self.make_chunk(
                    doc=doc,
                    chunk_index=0,
                    content=full_md,
                    extra_header_lines=extra_headers,
                    extra_meta={
                        "headers": table.headers,
                        "num_rows": total_rows,
                        "num_cols": table.num_cols,
                        "is_split_table": False,
                        "split_strategy": "keep_whole",
                        "row_range": [1, total_rows] if total_rows > 0 else [0, 0],
                    },
                )
            ]

        # -----------------------------------------------------
        # 分支 2 & 3：大表多行打包（每块重复表头）+ 超宽单行转 KV 兜底
        # -----------------------------------------------------
        raw_blocks = self._pack_table_rows(table)
        total_parts = len(raw_blocks)

        chunks: list[Chunk] = []
        for idx, block in enumerate(raw_blocks):
            start_row, end_row = block["row_range"]
            strategy = block["strategy"]
            content = block["content"]

            extra_headers = [
                f"[表格信息] 列: {col_summary} | 行范围: 第 {start_row}-{end_row} 行 (共 {total_rows} 行)",
                f"[分段] {idx + 1}/{total_parts}",
            ]
            chunks.append(
                self.make_chunk(
                    doc=doc,
                    chunk_index=idx,
                    content=content,
                    extra_header_lines=extra_headers,
                    extra_meta={
                        "headers": table.headers,
                        "num_rows": total_rows,
                        "num_cols": table.num_cols,
                        "is_split_table": True,
                        "split_strategy": strategy,
                        "table_part": f"{idx + 1}/{total_parts}",
                        "row_range": [start_row, end_row],
                    },
                )
            )
        return chunks

    def _pack_table_rows(self, table: NormalizedTable) -> list[dict]:
        """按 Token 上限批量打包多行数据，每块重复携带首行表头。

        返回列表每项形如：
            {
                "content": "| 型号 | 功率 |\\n| --- | --- |\\n...",
                "row_range": (start_row_1based, end_row_1based),
                "strategy": "row_batch_repeat_header" | "wide_row_kv",
            }
        """
        target_tokens = self.config.table_chunk_target_tokens
        blocks: list[dict] = []

        current_rows: list[list[str]] = []
        current_start_row = 1  # 1-based 行号，方便人类和 LLM 定位“第几行”

        def flush_current_batch() -> None:
            if not current_rows:
                return
            end_row = current_start_row + len(current_rows) - 1
            blocks.append(
                {
                    "content": table.to_markdown(current_rows),
                    "row_range": (current_start_row, end_row),
                    "strategy": "row_batch_repeat_header",
                }
            )
            current_rows.clear()

        for row_idx, row in enumerate(table.rows, start=1):
            # 先检查单行自己（带上表头）是不是就已经超过 target_tokens（超宽巨无霸行）
            single_row_md = table.to_markdown([row])
            if self.token_counter.count(single_row_md) > target_tokens:
                # 先把前面攒着的正常行封包，避免顺序错乱
                flush_current_batch()
                # 分支 3：将该超宽单行转为 `列名: 值` KV 格式，再安全切分
                kv_pieces = self._split_wide_row_as_kv(table.headers, row, row_idx)
                for kv_text in kv_pieces:
                    blocks.append(
                        {
                            "content": kv_text,
                            "row_range": (row_idx, row_idx),
                            "strategy": "wide_row_kv",
                        }
                    )
                current_start_row = row_idx + 1
                continue

            # 正常行：试探性地加入当前打包批次
            if not current_rows:
                current_start_row = row_idx
                current_rows.append(row)
                continue

            trial_md = table.to_markdown(current_rows + [row])
            if self.token_counter.count(trial_md) <= target_tokens:
                current_rows.append(row)
            else:
                # 当前批次已满 -> 封包，再以当前行开启新批次（新批次会自动重复表头！）
                flush_current_batch()
                current_start_row = row_idx
                current_rows.append(row)

        flush_current_batch()
        return blocks

    def _split_wide_row_as_kv(
        self,
        headers: list[str],
        row: list[str],
        row_idx: int,
    ) -> list[str]:
        """分支 3：把单行超宽记录转成“列名: 值”键值对清单，再复用 TextChunker 切分。"""
        kv_lines = [f"第 {row_idx} 行记录："]
        for col_name, cell_val in zip(headers, row):
            if cell_val:
                kv_lines.append(f"- {col_name}: {cell_val}")

        kv_text = "\n".join(kv_lines)
        target = self.config.table_chunk_target_tokens
        if self.token_counter.count(kv_text) <= target:
            return [kv_text]

        splitter = TextChunker(config=self.config, token_counter=self.token_counter)
        return splitter.split_text(
            text=kv_text,
            max_tokens=target,
            overlap_tokens=min(self.config.text_overlap_tokens, max(0, target // 5)),
        )
