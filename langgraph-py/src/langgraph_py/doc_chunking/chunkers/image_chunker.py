"""图片精细化切片器（Step 4）。

对应第二张架构图里的“图 1：图片整体保留”策略 + 超长 OCR 描述安全兜底：
1. 【常规情况（描述 <= image_desc_max_tokens，默认 600 tokens）】：
   图片与配文/描述作为一个整体保留为 1 个 Chunk，不拆散！
   同时注入全模态面包屑（[路径]）、[类型] 图片、[上下文] 紧邻前文。
2. 【极端情况（如一张包含大段文字的长截图，OCR/VLM 描述 > 600 tokens）】：
   图片本身不切，但复用了 TextChunker 的递归切分逻辑把超长描述切分成多个子 Chunk；
   所有子 Chunk 都在 meta 中共享同一个 `image_id` 和 `url`，
   这样检索命中其中任意一段文字，都能精准找回同一张原图！
"""

from ..schemas import Chunk, StructuredDocument
from .base import BaseChunker
from .text_chunker import TextChunker


class ImageChunker(BaseChunker):
    """负责切分 IMAGE（图片及其描述/OCR）的精细化切片器。"""

    def chunk(self, doc: StructuredDocument) -> list[Chunk]:
        """将一个图片 StructuredDocument 切分为 1 个（或超长 OCR 时的多个）Chunk。"""
        if not doc.indexable or not doc.content.strip():
            return []

        desc = doc.content.strip()
        # 为图片生成一个稳定的 image_id（优先用已有 meta 里的，否则直接用 doc_id）
        image_id = str(doc.meta.get("image_id") or doc.doc_id)
        image_url = str(doc.meta.get("url") or "")

        extra_headers: list[str] = []
        if image_url:
            extra_headers.append(f"[图片地址] {image_url}")

        # 情况 1：常规图片（描述 <= 阈值）-> 整体保留为 1 个 Chunk
        if self.token_counter.count(desc) <= self.config.image_desc_max_tokens:
            return [
                self.make_chunk(
                    doc=doc,
                    chunk_index=0,
                    content=desc,
                    extra_header_lines=extra_headers,
                    extra_meta={
                        "image_id": image_id,
                        "is_split_description": False,
                    },
                )
            ]

        # 情况 2：极长截图 OCR / VLM 描述超长 -> 复用 TextChunker 切分描述文本，全部共享 image_id
        splitter = TextChunker(config=self.config, token_counter=self.token_counter)
        pieces = splitter.split_text(
            text=desc,
            max_tokens=self.config.image_desc_max_tokens,
            overlap_tokens=self.config.text_overlap_tokens,
        )

        return [
            self.make_chunk(
                doc=doc,
                chunk_index=idx,
                content=piece,
                extra_header_lines=extra_headers,
                extra_meta={
                    "image_id": image_id,
                    "is_split_description": True,
                    "description_part": f"{idx + 1}/{len(pieces)}",
                },
            )
            for idx, piece in enumerate(pieces)
        ]
