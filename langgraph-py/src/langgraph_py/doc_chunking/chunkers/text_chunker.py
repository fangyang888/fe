"""页面 / 章节正文精细化切片器（Step 4）。

对应第二张架构图里的“页面”与“章节”精细切片流程：
    段落  ->  句子  ->  长度控制  +  Overlap 重叠  +  全模态面包屑

核心思想（三级降级切分 + 滑动重叠）：
1. 【第 1 级：按段落切】：优先把文本按空行 `\n\n` 拆成自然段（`{{REF:...}}` 占位符天然独立成段）。
2. 【第 2 级：超长段落按句子切】：如果某一个段落自己就超过 `text_max_tokens`，
   就按中英文句末标点（`。！？；.!?`）拆成句子。
3. 【第 3 级：极端超长单句强制按 Token 切】：如果连单个句子都超过 `text_max_tokens`
   （例如一大段没打任何标点的纯文字），用 `TokenCounter.truncate_head` 按 Token 安全硬切，
   保证绝对不超长、绝对不切出中文乱码。
4. 【贪心打包 + Overlap 重叠】：
   把上面拆好的“原子文本片段”依次往当前块里塞，快装满 `text_max_tokens` 时封包；
   开启下一块前，从上一块末尾拿回最多 `text_overlap_tokens` 的尾部内容放到新块开头，
   确保跨块之间的语义衔接不断层！
"""

import re

from ..schemas import Chunk, StructuredDocument
from .base import BaseChunker, REF_PLACEHOLDER_PATTERN

# 第 1 级分隔符：匹配一个或多个空行（按自然段拆）
PARAGRAPH_SPLIT_PATTERN = re.compile(r"\n\s*\n+")

# 第 2 级分隔符：中英文句末断句正则（使用正向后行断言 `(?<=...)`，切分同时保留句末标点！）
# 例子："你好。世界！Hello? Next" -> ["你好。", "世界！", "Hello?", "Next"]
SENTENCE_SPLIT_PATTERN = re.compile(r"(?<=[。！？；!?])\s*|(?<=\.)\s+|\n+")


class TextChunker(BaseChunker):
    """负责切分 PAGE（页面）与 HEADING（章节）正文内容的精细化切片器。"""

    def chunk(self, doc: StructuredDocument) -> list[Chunk]:
        """将一个正文 StructuredDocument 切分为一个或多个 Chunk。"""
        # 1) 空壳标题（indexable=False）或空正文直接跳过，不产出向量切片
        if not doc.indexable or not doc.content.strip():
            return []

        raw_pieces = self.split_text(
            text=doc.content,
            max_tokens=self.config.text_max_tokens,
            overlap_tokens=self.config.text_overlap_tokens,
        )

        # 过滤掉仅包含 {{REF:...}} 占位符、无任何实质正文的噪音切片（父子关系仍完整保存在 DocStore 中）
        meaningful_pieces = [
            piece for piece in raw_pieces if REF_PLACEHOLDER_PATTERN.sub("", piece).strip()
        ]

        return [
            self.make_chunk(doc=doc, chunk_index=idx, content=piece)
            for idx, piece in enumerate(meaningful_pieces)
        ]

    def split_text(
        self,
        text: str,
        max_tokens: int,
        overlap_tokens: int,
    ) -> list[str]:
        """通用的三级递归文本切分器（段落 -> 句子 -> Token 硬切 + Overlap）。

        特意做成独立公开方法，这样 ImageChunker 在遇到超长截图 OCR 描述时也能直接复用！
        """
        cleaned = text.strip()
        if not cleaned:
            return []

        # 快捷路径：整段正文都不超限，直接整体保留为 1 块，无需切分
        if self.token_counter.count(cleaned) <= max_tokens:
            return [cleaned]

        # 阶段 A：把全文拆成“每一个都 <= max_tokens”的原子单元列表
        # 每个元素是 (unit_text, join_sep)：
        #   - 来自不同自然段时，合并用 "\n\n"
        #   - 来自同一自然段拆出的句子时，合并用 ""（中文）或 " "
        units = self._split_into_atomic_units(cleaned, max_tokens=max_tokens)

        # 阶段 B：把原子单元贪心合并成块，并在相邻块之间加入 Overlap
        return self._pack_units_with_overlap(
            units=units,
            max_tokens=max_tokens,
            overlap_tokens=overlap_tokens,
        )

    def _split_into_atomic_units(self, text: str, max_tokens: int) -> list[tuple[str, str]]:
        """三级降级拆解：段落 -> 句子 -> Token 强制控长。

        返回 list[(片段文本, 与前一片段的连接符)]。
        """
        units: list[tuple[str, str]] = []
        paragraphs = [p.strip() for p in PARAGRAPH_SPLIT_PATTERN.split(text) if p.strip()]

        for para in paragraphs:
            # 保护占位符：单独一行的 {{REF:...}} 不拆开，保持引用完整
            if REF_PLACEHOLDER_PATTERN.fullmatch(para):
                units.append((para, "\n\n"))
                continue

            # 第 1 级：整个自然段 <= max_tokens，直接作为一个原子单元保留
            if self.token_counter.count(para) <= max_tokens:
                units.append((para, "\n\n"))
                continue

            # 第 2 级：自然段超长 -> 按中英文句子拆分
            sentences = [s.strip() for s in SENTENCE_SPLIT_PATTERN.split(para) if s.strip()]
            for sent_idx, sent in enumerate(sentences):
                # 段落第一句和前一段之间用 "\n\n"，段内后续句子之间用空格或直接拼接
                sep = "\n\n" if sent_idx == 0 else self._choose_sentence_sep(sent)

                if self.token_counter.count(sent) <= max_tokens:
                    units.append((sent, sep))
                    continue

                # 第 3 级：极端超长单句（例如没打标点的一整段）-> 按 Token 安全硬切
                hard_pieces = self._hard_split_by_tokens(sent, max_tokens=max_tokens)
                for piece_idx, piece in enumerate(hard_pieces):
                    piece_sep = sep if piece_idx == 0 else ""
                    units.append((piece, piece_sep))

        return units

    def _hard_split_by_tokens(self, text: str, max_tokens: int) -> list[str]:
        """第 3 级兜底：按 Token 数量安全切分超长无标点文本（保证不死循环、不乱码）。"""
        pieces: list[str] = []
        remaining = text.strip()
        while remaining:
            if self.token_counter.count(remaining) <= max_tokens:
                pieces.append(remaining)
                break
            head = self.token_counter.truncate_head(remaining, max_tokens=max_tokens)
            # 极端保护：万一 max_tokens 极小导致 head 为空，至少前进 1 个字符防止死循环
            if not head:
                head = remaining[:1]
            pieces.append(head.strip())
            remaining = remaining[len(head):].strip()
        return [p for p in pieces if p]

    def _pack_units_with_overlap(
        self,
        units: list[tuple[str, str]],
        max_tokens: int,
        overlap_tokens: int,
    ) -> list[str]:
        """贪心把原子单元打包成最终 Chunk 文本，并在相邻块之间拼接 Overlap 重叠内容。"""
        chunks: list[str] = []
        current: list[tuple[str, str]] = []

        for unit_text, unit_sep in units:
            # 试探性把新单元拼到当前块后面，算一算总 Token 数
            candidate = current + [(unit_text, unit_sep)]
            candidate_text = self._join_units(candidate)

            if not current or self.token_counter.count(candidate_text) <= max_tokens:
                current = candidate
                continue

            # 放不下 -> 先把当前块封包落盘
            chunks.append(self._join_units(current))

            # 从刚封包的块末尾提取 Overlap，作为下一块的开头
            overlap_units = self._build_overlap_prefix(
                prev_units=current,
                overlap_tokens=overlap_tokens,
                next_unit=(unit_text, unit_sep),
                max_tokens=max_tokens,
            )
            current = overlap_units + [(unit_text, unit_sep)]

        # 把最后剩下的内容落盘
        if current:
            chunks.append(self._join_units(current))

        return chunks

    def _build_overlap_prefix(
        self,
        prev_units: list[tuple[str, str]],
        overlap_tokens: int,
        next_unit: tuple[str, str],
        max_tokens: int,
    ) -> list[tuple[str, str]]:
        """从上一块末尾提取不超过 overlap_tokens 的重叠片段。

        关键工程细节：
        1. 优先保留上一块末尾的【完整单元】（例如完整的上一句话或上一行占位符）；
        2. 如果上一块最后一个单元本身就比 overlap_tokens 还长，就用 `take_tail` 截取干净的尾部；
        3. 必须保证 `overlap + next_unit <= max_tokens`，绝不因为加了 overlap 反而把下一块撑爆！
        """
        if overlap_tokens <= 0 or not prev_units:
            return []

        next_text, next_sep = next_unit
        next_tokens = self.token_counter.count(next_text)
        # 留给 overlap 的实际最大预算：既不能超过配置的 overlap_tokens，也不能把下一块撑破
        budget = min(overlap_tokens, max(0, max_tokens - next_tokens - 2))
        if budget <= 0:
            return []

        # 策略 1：从后往前尽量多拿几个“完整单元”
        selected_reversed: list[tuple[str, str]] = []
        for item in reversed(prev_units):
            trial = list(reversed(selected_reversed + [item]))
            trial_text = self._join_units(trial)
            if self.token_counter.count(trial_text) <= budget:
                selected_reversed.append(item)
            else:
                break

        if selected_reversed:
            overlap = list(reversed(selected_reversed))
            # 再次兜底校验拼接 next_unit 后的总长
            if self.token_counter.count(self._join_units(overlap + [(next_text, next_sep)])) <= max_tokens:
                return overlap

        # 策略 2：最后一个单元太大，整句塞不下预算 -> 安全截取它的尾部 budget 个 Token
        last_text = prev_units[-1][0]
        # 如果最后一个单元是 {{REF:...}} 占位符，绝不能从中间截断！直接跳过策略 2
        if REF_PLACEHOLDER_PATTERN.fullmatch(last_text):
            return []

        tail_text = self.token_counter.take_tail(last_text, max_tokens=budget).strip()
        if not tail_text:
            return []
        candidate = [(tail_text, "\n\n"), (next_text, next_sep)]
        if self.token_counter.count(self._join_units(candidate)) <= max_tokens:
            return [(tail_text, "\n\n")]
        return []

    @staticmethod
    def _join_units(units: list[tuple[str, str]]) -> str:
        """把 [(text, sep), ...] 按各自记录的连接符还原成自然文本。"""
        if not units:
            return ""
        parts = [units[0][0]]
        for text, sep in units[1:]:
            parts.append(sep + text)
        return "".join(parts).strip()

    @staticmethod
    def _choose_sentence_sep(next_sentence: str) -> str:
        """判断段内两句之间是否需要加空格（英文开头加空格，中文直接拼接更自然）。"""
        if next_sentence and next_sentence[0].isascii() and next_sentence[0].isalnum():
            return " "
        return ""
