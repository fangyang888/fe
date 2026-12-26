"""代码精细化切片器（Step 5）。

对应设计文档第 5.3 节的“代码切片最优策略（阈值整留 + 语言语法切分 + 行级重叠兜底）”：

1. 【分支 1：常规短/中代码（<= code_keep_whole_max_tokens，默认 800 tokens）】：
   整体保留为 1 个 Chunk，不拆散！同时注入全模态面包屑（[路径]）、[类型] 代码、[上下文] 紧邻前文、[语言]。

2. 【分支 2：超长编程语言代码（> 800 tokens，且语言在支持列表中，如 Python / JS / TS / Java / Go 等）】：
   调用 `langchain_text_splitters` 的 `RecursiveCharacterTextSplitter.from_language(...)`，
   优先沿着 `class `、`def `、`function ` 等语言语法边界切分（目标 <= 550 tokens，overlap=0），
   并自动提取子块内的类/函数签名注入 `[代码符号]` 头部，极大提升检索准确度！

3. 【分支 3：超长配置/日志/无语言标识文本（如大 JSON、YAML、报错栈、Shell 输出）】：
   无法按编程语言语法树切分，改走“按行打包 + 行级 Overlap（默认 8 行）”兜底策略，
   优先在空行处断开；若遇到单行压缩 JSON（单行就超过上限），再按 Token 安全硬切，绝不超限、绝不死循环。
"""

import re

from langchain_text_splitters import Language, RecursiveCharacterTextSplitter

from ..schemas import Chunk, StructuredDocument
from .base import BaseChunker

# Markdown 围栏代码块常见的语言别名 -> langchain_text_splitters.Language 枚举映射
# 例如 Markdown 里写 ```py 或 ```python3，都能自动识别为 Language.PYTHON
LANGUAGE_ALIAS_MAP: dict[str, Language] = {
    "py": Language.PYTHON,
    "python": Language.PYTHON,
    "python3": Language.PYTHON,
    "js": Language.JS,
    "javascript": Language.JS,
    "jsx": Language.JS,
    "mjs": Language.JS,
    "ts": Language.TS,
    "typescript": Language.TS,
    "tsx": Language.TS,
    "ets": Language.TS,
    "arkts": Language.TS,
    "java": Language.JAVA,
    "go": Language.GO,
    "golang": Language.GO,
    "cpp": Language.CPP,
    "c++": Language.CPP,
    "cc": Language.CPP,
    "cxx": Language.CPP,
    "c": Language.C,
    "rs": Language.RUST,
    "rust": Language.RUST,
    "cs": Language.CSHARP,
    "csharp": Language.CSHARP,
    "c#": Language.CSHARP,
    "kt": Language.KOTLIN,
    "kotlin": Language.KOTLIN,
    "swift": Language.SWIFT,
    "php": Language.PHP,
    "rb": Language.RUBY,
    "ruby": Language.RUBY,
    "scala": Language.SCALA,
    "html": Language.HTML,
    "lua": Language.LUA,
    "proto": Language.PROTO,
    "protobuf": Language.PROTO,
    "sol": Language.SOL,
    "solidity": Language.SOL,
}

# 用于从切出的代码子块中提取关键符号定义（类/函数/接口名），写入 `[代码符号]` 增强检索
SYMBOL_LINE_PATTERN = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?"
    r"(?:def|class|function|interface|type|func|fn|struct|enum)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)


class CodeChunker(BaseChunker):
    """负责切分 CODE（代码块、配置文件、日志片段）的精细化切片器。"""

    def chunk(self, doc: StructuredDocument) -> list[Chunk]:
        """将一个代码 StructuredDocument 切分为 1 个（或超长时的多个）Chunk。"""
        # 守门员：空壳或空代码直接跳过
        if not doc.indexable or not doc.content.strip():
            return []

        code = doc.content.strip("\n")
        raw_lang = str(doc.meta.get("language") or "").strip().lower()
        display_lang = raw_lang or "plain"

        # -----------------------------------------------------
        # 分支 1：常规短/中代码（<= 800 tokens）-> 整体保留！
        # -----------------------------------------------------
        if self.token_counter.count(code) <= self.config.code_keep_whole_max_tokens:
            symbols = self._extract_symbols(code)
            extra_headers = self._build_code_headers(display_lang, symbols)
            return [
                self.make_chunk(
                    doc=doc,
                    chunk_index=0,
                    content=code,
                    extra_header_lines=extra_headers,
                    extra_meta={
                        "language": display_lang,
                        "is_split_code": False,
                        "split_strategy": "keep_whole",
                        "symbols": symbols,
                    },
                )
            ]

        # -----------------------------------------------------
        # 分支 2 & 3：超长代码（> 800 tokens）-> 根据语言选择最优切分策略
        # -----------------------------------------------------
        lang_enum = LANGUAGE_ALIAS_MAP.get(raw_lang)
        if lang_enum is not None:
            pieces = self._split_by_language_syntax(code, lang_enum)
            strategy = "language_aware"
        else:
            pieces = self._split_by_lines_with_overlap(code)
            strategy = "line_fallback"

        # 逐块组装 Chunk，附带代码符号与分段进度元信息
        total = len(pieces)
        chunks: list[Chunk] = []
        for idx, piece in enumerate(pieces):
            symbols = self._extract_symbols(piece)
            extra_headers = self._build_code_headers(display_lang, symbols, part=f"{idx + 1}/{total}")
            chunks.append(
                self.make_chunk(
                    doc=doc,
                    chunk_index=idx,
                    content=piece,
                    extra_header_lines=extra_headers,
                    extra_meta={
                        "language": display_lang,
                        "is_split_code": True,
                        "split_strategy": strategy,
                        "code_part": f"{idx + 1}/{total}",
                        "symbols": symbols,
                    },
                )
            )
        return chunks

    def _split_by_language_syntax(self, code: str, language: Language) -> list[str]:
        """分支 2：使用 langchain-text-splitters 按编程语言语法边界切分。

        核心 API 说明：
        - RecursiveCharacterTextSplitter.from_language(...) 会根据不同语言自动选择分隔符优先级：
          例如 Python 依次优先按 "\nclass " -> "\ndef " -> "\n\tdef " -> "\n\n" -> "\n" 切分；
        - 传入 `length_function=self.token_counter.count` 后，chunk_size 严格按【Token 数】计量！
        - 语法切分时设 `chunk_overlap=0`，避免把上一个函数的最后几行残片拼到下一个函数开头破坏语法。
        """
        splitter = RecursiveCharacterTextSplitter.from_language(
            language=language,
            chunk_size=self.config.code_chunk_target_tokens,
            chunk_overlap=0,
            length_function=self.token_counter.count,
        )
        raw_pieces = [p.strip("\n") for p in splitter.split_text(code) if p.strip()]

        # 二次安全兜底：万一某个单行字符串常量超长导致语言切分器也切不动，走按 Token 安全硬切
        safe_pieces: list[str] = []
        for piece in raw_pieces:
            if self.token_counter.count(piece) <= self.config.code_chunk_target_tokens:
                safe_pieces.append(piece)
            else:
                safe_pieces.extend(self._hard_split_long_piece(piece))
        return safe_pieces

    def _split_by_lines_with_overlap(self, code: str) -> list[str]:
        """分支 3：非编程语言文本（JSON / YAML / 日志 / 纯文本）的按行打包 + 行级 Overlap 兜底。

        切分逻辑：
        1. 先把每一行都确保 <= target_tokens（如果遇到单行压缩 JSON，先安全硬切）；
        2. 按行累加到当前块，快超过 code_chunk_target_tokens 时封包；
        3. 开启下一块前，从上一块末尾保留最多 `code_fallback_overlap_lines`（默认 8 行），
           且必须保证重叠行 + 新行 <= target_tokens，防止撑爆或死循环。
        """
        target_tokens = self.config.code_chunk_target_tokens
        overlap_lines = self.config.code_fallback_overlap_lines

        # 预处理：展开极端超长单行（例如单行 2000 tokens 的压缩 JSON）
        normalized_lines: list[str] = []
        for line in code.splitlines():
            if self.token_counter.count(line) <= target_tokens:
                normalized_lines.append(line)
            else:
                normalized_lines.extend(self._hard_split_long_piece(line))

        chunks: list[str] = []
        current_lines: list[str] = []

        for line in normalized_lines:
            candidate = current_lines + [line]
            if not current_lines or self.token_counter.count("\n".join(candidate)) <= target_tokens:
                current_lines = candidate
                continue

            # 当前块已满 -> 封包落盘
            chunks.append("\n".join(current_lines).strip("\n"))

            # 计算行级 Overlap：从上一块末尾倒着拿最多 overlap_lines 行
            overlap: list[str] = []
            if overlap_lines > 0:
                tail_candidates = current_lines[-overlap_lines:]
                # 如果整段 tail_candidates 加上新行会超限，就从前面逐行削减，直到装得下
                while tail_candidates:
                    trial = tail_candidates + [line]
                    if self.token_counter.count("\n".join(trial)) <= target_tokens:
                        overlap = tail_candidates
                        break
                    tail_candidates = tail_candidates[1:]

            current_lines = overlap + [line]

        if current_lines:
            final_text = "\n".join(current_lines).strip("\n")
            if final_text:
                chunks.append(final_text)

        return chunks

    def _hard_split_long_piece(self, text: str) -> list[str]:
        """极端兜底：对单行超长字符串（如压缩 JSON）按 Token 安全截断，无中文乱码。"""
        limit = self.config.code_chunk_target_tokens
        pieces: list[str] = []
        remaining = text
        while remaining:
            if self.token_counter.count(remaining) <= limit:
                pieces.append(remaining)
                break
            head = self.token_counter.truncate_head(remaining, max_tokens=limit)
            if not head:
                head = remaining[:1]
            pieces.append(head)
            remaining = remaining[len(head):]
        return [p for p in pieces if p.strip()]

    @staticmethod
    def _extract_symbols(code_piece: str) -> list[str]:
        """提取代码片段中出现的类/函数/接口名（保序去重，最多保留前 8 个防止头部过长）。"""
        found = SYMBOL_LINE_PATTERN.findall(code_piece)
        return list(dict.fromkeys(found))[:8]

    @staticmethod
    def _build_code_headers(
        display_lang: str,
        symbols: list[str],
        part: str | None = None,
    ) -> list[str]:
        """构造注入到 index_text 顶部的代码专属元信息行。"""
        headers = [f"[语言] {display_lang}"]
        if symbols:
            headers.append(f"[代码符号] {', '.join(symbols)}")
        if part:
            headers.append(f"[分段] {part}")
        return headers
