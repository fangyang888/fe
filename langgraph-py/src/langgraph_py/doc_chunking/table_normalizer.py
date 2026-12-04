"""表格预处理与归一化模块（Step 6）。

为什么在切分表格之前，必须先做“预处理归一化”？
真实业务文档（尤其是 PDF / Word / HTML 解析出来的表格）经常有 3 种“坑”：
1. 【多级表头】：表头占了 2~3 行（例如第 1 行写“电气参数”，下面第 2 行分“功率”、“电压”）。
   如果不压平，直接只重复第 1 行，子表里就不知道每列具体是什么指标！
2. 【合并单元格空洞】：横向合并或纵向合并会导致某些格子变成空字符串 ""。
   如果不填充，一旦表格按行切到不同 Chunk，后半张表就会丢失分组名称！
3. 【列数不齐 / 含特殊符号】：某行缺列，或者单元格里自带竖线 `|`、换行符 `\n`，
   直接拼 Markdown 表格会把列错位撑坏。

这个模块把任意原始表格统一清洗成干净的 `NormalizedTable(headers, rows)`，
让下游的 `TableChunker` 可以 100% 稳定地执行“小表整留 / 大表多行打包重复表头 / 超宽行转 KV”！
"""

from pydantic import BaseModel, Field


class NormalizedTable(BaseModel):
    """归一化后的标准二维表格（保证单行表头 + 每行列数完全对齐）。"""

    headers: list[str] = Field(default_factory=list, description="压平后的单行表头列名")
    rows: list[list[str]] = Field(default_factory=list, description="列数对齐后的全部数据行")

    @property
    def num_rows(self) -> int:
        return len(self.rows)

    @property
    def num_cols(self) -> int:
        return len(self.headers) if self.headers else (len(self.rows[0]) if self.rows else 0)

    def to_markdown(self, row_slice: list[list[str]] | None = None) -> str:
        """将当前表格（或指定的若干数据行）渲染成标准 Markdown 表格字符串。"""
        target_rows = self.rows if row_slice is None else row_slice
        return render_markdown_table(self.headers, target_rows)


class TableNormalizer:
    """表格预处理归一化器（零外部依赖，纯 Python 实现）。"""

    def normalize(
        self,
        headers: list[str] | None = None,
        rows: list[list[str]] | None = None,
        header_rows: list[list[str]] | None = None,
        raw_markdown: str = "",
        forward_fill_cols: list[int] | None = None,
    ) -> NormalizedTable:
        """统一入口：支持单行表头、多级表头、或纯 Markdown 字符串兜底。

        参数说明：
            headers: 单行表头列表，例如 ["型号", "功率", "防护"]
            rows: 数据行二维列表，例如 [["A100", "10 W", "IP54"], ...]
            header_rows: 多级表头二维列表（用于 PDF/Word 复杂表头），例如：
                [
                    ["型号", "电气参数", ""],
                    ["型号", "功率",     "电压"],
                ]
            raw_markdown: 当 headers 和 rows 都没提供时，自动从 Markdown 文本中兜底解析
            forward_fill_cols: 需要“纵向向下填充合并空洞”的数据列索引，例如 [0] 表示填充第 0 列分组名
        """
        # 1) 如果没有结构化数据，尝试从原始 Markdown 表格文本兜底反解析
        if not headers and not header_rows and not rows and raw_markdown.strip():
            parsed_headers, parsed_rows = parse_markdown_table(raw_markdown)
            headers = parsed_headers
            rows = parsed_rows

        raw_rows = [list(r) for r in (rows or [])]

        # 2) 处理表头：如果是多级表头（header_rows），先横向填合并空洞，再纵向压平成单行！
        if header_rows:
            flat_headers = self.flatten_multi_level_headers(header_rows)
        else:
            flat_headers = [self._clean_cell(h) for h in (headers or [])]

        # 3) 计算全表最大列数，把表头和每一行都补齐到相同列数
        max_cols = max(
            [len(flat_headers)] + [len(r) for r in raw_rows],
            default=0,
        )
        if max_cols == 0:
            return NormalizedTable(headers=[], rows=[])

        # 表头补齐（缺列名时自动补 "列1"、"列2"... 避免空列名）
        aligned_headers = list(flat_headers)
        while len(aligned_headers) < max_cols:
            aligned_headers.append(f"列{len(aligned_headers) + 1}")
        aligned_headers = [
            h if h else f"列{idx + 1}" for idx, h in enumerate(aligned_headers)
        ]

        # 数据行清洗并补齐列数
        aligned_rows: list[list[str]] = []
        for r in raw_rows:
            cleaned = [self._clean_cell(cell) for cell in r]
            while len(cleaned) < max_cols:
                cleaned.append("")
            # 跳过整行全空的无效行
            if any(cleaned):
                aligned_rows.append(cleaned)

        # 4) 按需做“纵向合并单元格向下填充”（例如第 0 列大类分组名留空时继承上一行）
        if forward_fill_cols and aligned_rows:
            aligned_rows = self.forward_fill_columns(aligned_rows, forward_fill_cols)

        return NormalizedTable(headers=aligned_headers, rows=aligned_rows)

    def flatten_multi_level_headers(self, header_rows: list[list[str]]) -> list[str]:
        """将多级表头压平为单行表头。

        演示例子：
            输入 header_rows:
                Row 0: ["型号", "电气参数", ""]       <-- 第 2 列为空，表示“电气参数”横向合并了两列
                Row 1: ["型号", "功率",     "电压"]
            步骤 1（每行横向向右填充空洞）：
                Row 0 -> ["型号", "电气参数", "电气参数"]
                Row 1 -> ["型号", "功率",     "电压"]
            步骤 2（按列纵向拼接并相邻去重）：
                Col 0: ["型号", "型号"]       -> 去重 -> "型号"
                Col 1: ["电气参数", "功率"]   -> 拼接 -> "电气参数-功率"
                Col 2: ["电气参数", "电压"]   -> 拼接 -> "电气参数-电压"
        """
        if not header_rows:
            return []

        max_cols = max(len(r) for r in header_rows)
        filled_rows: list[list[str]] = []

        for r in header_rows:
            row_clean = [self._clean_cell(c) for c in r]
            while len(row_clean) < max_cols:
                row_clean.append("")

            # 横向填充（colspan 展开）：遇到空单元格时，继承左侧最近的非空表头名
            filled: list[str] = []
            last_non_empty = ""
            for cell in row_clean:
                if cell:
                    last_non_empty = cell
                    filled.append(cell)
                else:
                    filled.append(last_non_empty)
            filled_rows.append(filled)

        # 按列纵向合并，用 "-" 连接，并去掉相邻重复词（如 "型号-型号" -> "型号"）
        flat_headers: list[str] = []
        for col_idx in range(max_cols):
            col_parts: list[str] = []
            for r in filled_rows:
                val = r[col_idx]
                if val and (not col_parts or col_parts[-1] != val):
                    col_parts.append(val)
            flat_headers.append("-".join(col_parts) if col_parts else f"列{col_idx + 1}")
        return flat_headers

    @staticmethod
    def forward_fill_columns(rows: list[list[str]], col_indices: list[int]) -> list[list[str]]:
        """对指定数据列做纵向向下填充（rowspan 合并单元格展开）。

        例如：
            ["室外款", "A200", "20W"]
            ["",       "A300", "30W"]   --> 填充后变成 ["室外款", "A300", "30W"]
        """
        result = [list(r) for r in rows]
        for col_idx in col_indices:
            last_val = ""
            for r in result:
                if col_idx < len(r):
                    if r[col_idx]:
                        last_val = r[col_idx]
                    elif last_val:
                        r[col_idx] = last_val
        return result

    @staticmethod
    def _clean_cell(value: object) -> str:
        """清洗单个单元格文本：去首尾空白、把内部换行压成空格、避免破坏 Markdown 行结构。"""
        text = str(value or "").strip()
        # 单元格内部的换行统一转成空格，防止拼回 Markdown 表格时被拆成两行
        text = " ".join(line.strip() for line in text.splitlines() if line.strip())
        return text


def render_markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    """将标准表头与数据行渲染为工整的 Markdown 表格字符串。"""
    if not headers and not rows:
        return ""

    def escape_pipe(cell: str) -> str:
        # 单元格内容里如果本来就有竖线 `|`，转义为 `\|`，避免被当成额外分列符
        return cell.replace("|", "\\|")

    lines: list[str] = []
    if headers:
        lines.append("| " + " | ".join(escape_pipe(h) for h in headers) + " |")
        lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
    for row in rows:
        lines.append("| " + " | ".join(escape_pipe(c) for c in row) + " |")
    return "\n".join(lines)


def parse_markdown_table(markdown_text: str) -> tuple[list[str], list[list[str]]]:
    """轻量兜底：从纯 Markdown 表格字符串中解析出 (headers, rows)。"""
    raw_lines = [ln.strip() for ln in markdown_text.strip().splitlines() if ln.strip()]
    table_lines = [ln for ln in raw_lines if "|" in ln]
    if not table_lines:
        return [], []

    def split_row(line: str) -> list[str]:
        trimmed = line.strip()
        if trimmed.startswith("|"):
            trimmed = trimmed[1:]
        if trimmed.endswith("|"):
            trimmed = trimmed[:-1]
        return [cell.strip() for cell in trimmed.split("|")]

    def is_separator_row(cells: list[str]) -> bool:
        return bool(cells) and all(
            c.replace("-", "").replace(":", "").strip() == "" and "-" in c
            for c in cells
        )

    parsed = [split_row(ln) for ln in table_lines]
    if len(parsed) >= 2 and is_separator_row(parsed[1]):
        return parsed[0], parsed[2:]
    return parsed[0], parsed[1:]
