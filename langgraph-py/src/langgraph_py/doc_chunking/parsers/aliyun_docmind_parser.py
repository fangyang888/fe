"""Step 9：阿里云文档解析（大模型版 / DocMind）万能多格式解析器。

支持一个入口通吃全格式办公文档，并且无缝接入现有 `DocumentChunkingPipeline`：
- `.md` / `.markdown`：自动走本地 `MarkdownParser`（0 延迟、0 费用，不消耗云端额度）
- `.txt`             ：自动本地按段落转 `TreeNode`（0 延迟、0 费用）
- `.pdf` / `.doc` / `.docx` / `.ppt` / `.pptx` / `.jpg` / `.png` / `.html` / `.epub`：
  调用阿里云文档智能（DocMind）大模型版异步解析（提交 -> 轮询状态 -> 分页拉取 `layouts`），
  自动去噪（页眉/页脚/页码）、展开 HTML 合并单元格表格（rowspan/colspan）、保留物理页码 `pageNum`，
  并自带【本地文件 SHA-256 哈希缓存】，解析过一次的文档永远秒读、不重复花钱！

最简 3 行用法：
    from langgraph_py.doc_chunking import AliyunDocMindParser, DocumentChunkingPipeline

    pipeline = DocumentChunkingPipeline(parser=AliyunDocMindParser())
    result = pipeline.process_file("你的文档.pdf")   # 或 .docx / .pptx / .png / .md
"""

import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import time
from typing import Any

from dotenv import load_dotenv

from ..schemas import NodeType, TreeNode
from ..table_normalizer import parse_markdown_table, render_markdown_table
from .base import BaseDocumentParser
from .markdown_parser import MarkdownParser

# 本地零费用直接处理的纯文本格式
LOCAL_MD_EXTENSIONS = {".md", ".markdown"}
LOCAL_TXT_EXTENSIONS = {".txt"}

# 阿里云文档解析（大模型版）支持的主流文档/图片后缀
DOCMIND_SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".ppt",
    ".pptx",
    ".jpg",
    ".jpeg",
    ".png",
    ".bmp",
    ".gif",
    ".tiff",
    ".tif",
    ".html",
    ".htm",
    ".epub",
    ".mobi",
    ".rtf",
}

# 需要过滤的页眉/页脚/页码/水印版面类型（减少 RAG 检索噪声）
NOISE_LAYOUT_TYPES = {
    "head",
    "foot",
    "header",
    "footer",
    "page_num",
    "page_number",
    "pagenum",
    "watermark",
    "header_line",
    "footer_line",
    "aside_text",
}

# 匹配 Markdown 标题开头的 `#` 数量，如 "### 1.2 安装" -> (3, "1.2 安装")
MD_HEADING_PREFIX = re.compile(r"^(#{1,6})\s+(.*)$")
# 匹配 Markdown 图片语法 `![alt](url)`
MD_IMAGE_PATTERN = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"([^\"]*)\")?\)")
# 匹配 Markdown 围栏代码块 ```lang ... ```
MD_FENCE_PATTERN = re.compile(r"^```([A-Za-z0-9_+-]*)\n(.*?)\n```$", re.DOTALL)


class _HTMLTableExtractor(HTMLParser):
    """零外部依赖的 HTML 表格解析器：自动把 rowspan / colspan 合并单元格展开为规整二维数组！

    阿里云 DocMind 返回复杂表格时，会在 markdownContent / text 里给出带
    `rowspan` / `colspan` 属性的 `<table>...</table>` HTML。
    这里把它展开为 `(header_rows, body_rows)`，直接喂给 Step 6 的 TableNormalizer！
    """

    def __init__(self) -> None:
        super().__init__()
        self._in_thead = False
        self._in_cell = False
        self._current_cell_is_header = False
        self._current_cell_rowspan = 1
        self._current_cell_colspan = 1
        self._cell_text_parts: list[str] = []

        # 记录解析出的原始行：每项为 (is_header_row, [(text, rowspan, colspan), ...])
        self._raw_rows: list[tuple[bool, list[tuple[str, int, int]]]] = []
        self._current_row_cells: list[tuple[str, int, int]] = []
        self._current_row_all_th = True

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag == "thead":
            self._in_thead = True
        elif tag == "tr":
            self._current_row_cells = []
            self._current_row_all_th = True
        elif tag in ("th", "td"):
            self._in_cell = True
            self._current_cell_is_header = tag == "th" or self._in_thead
            if tag == "td" and not self._in_thead:
                self._current_row_all_th = False
            self._current_cell_rowspan = self._safe_span(attr_map.get("rowspan", "1"))
            self._current_cell_colspan = self._safe_span(attr_map.get("colspan", "1"))
            self._cell_text_parts = []
        elif tag == "br" and self._in_cell:
            self._cell_text_parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "thead":
            self._in_thead = False
        elif tag in ("th", "td") and self._in_cell:
            text = " ".join("".join(self._cell_text_parts).split())
            self._current_row_cells.append(
                (text, self._current_cell_rowspan, self._current_cell_colspan)
            )
            self._in_cell = False
        elif tag == "tr" and self._current_row_cells:
            is_header = self._in_thead or self._current_row_all_th
            self._raw_rows.append((is_header, self._current_row_cells))
            self._current_row_cells = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_text_parts.append(data)

    @staticmethod
    def _safe_span(val: str) -> int:
        try:
            return max(1, int(val.strip()))
        except (ValueError, AttributeError):
            return 1

    def extract_grid(self) -> tuple[list[list[str]], list[list[str]]]:
        """展开所有 rowspan 和 colspan，返回 (header_rows, data_rows)。"""
        if not self._raw_rows:
            return [], []

        # 用二维字典 grid[(r, c)] 模拟完整表格网格，支持任意跨行/跨列合并填充
        grid: dict[tuple[int, int], str] = {}
        header_row_flags: list[bool] = []
        max_cols = 0

        for r_idx, (is_header, cells) in enumerate(self._raw_rows):
            header_row_flags.append(is_header)
            c_idx = 0
            for text, rowspan, colspan in cells:
                # 跳过前面行 rowspan 已经占掉的格子
                while (r_idx, c_idx) in grid:
                    c_idx += 1
                # 把当前单元格的值填充到它覆盖的所有 (r, c) 网格中
                for dr in range(rowspan):
                    for dc in range(colspan):
                        grid[(r_idx + dr, c_idx + dc)] = text
                c_idx += colspan
                max_cols = max(max_cols, c_idx)

        total_rows = len(self._raw_rows)
        header_rows: list[list[str]] = []
        data_rows: list[list[str]] = []

        for r_idx in range(total_rows):
            row_vals = [grid.get((r_idx, c), "") for c in range(max_cols)]
            if header_row_flags[r_idx]:
                header_rows.append(row_vals)
            else:
                data_rows.append(row_vals)

        # 如果 HTML 没写 <th>/<thead>，默认第一行作为表头
        if not header_rows and data_rows:
            header_rows = [data_rows[0]]
            data_rows = data_rows[1:]

        return header_rows, data_rows


def parse_html_table(html_text: str) -> tuple[list[list[str]], list[list[str]]]:
    """将含 rowspan/colspan 的 HTML 表格展开为 (header_rows, data_rows)。"""
    extractor = _HTMLTableExtractor()
    extractor.feed(html_text)
    return extractor.extract_grid()


class AliyunDocMindParser(BaseDocumentParser):
    """阿里云文档解析（大模型版 / DocMind）万能解析器。

    特点：
    - 遇到 `.md` / `.txt` 自动本地秒级处理（0 费用）；
    - 遇到 `.pdf` / `.docx` / `.pptx` / 图片等，自动调用阿里云 DocMind 大模型版异步解析；
    - 内置本地 SHA-256 哈希缓存（同一文件只调一次云端 API，后续重复跑切片 0 费用）；
    - 将云端返回的 `layouts` 结构化数组直接映射为标准 `TreeNode`（保留页码、去页眉页脚、展开合并表格）。
    """

    def __init__(
        self,
        access_key_id: str | None = None,
        access_key_secret: str | None = None,
        endpoint: str | None = None,
        cache_dir: str | Path | None = None,
        poll_interval: float = 2.0,
        timeout_seconds: float = 300.0,
        layout_step_size: int = 100,
        formula_enhancement: bool = True,
        llm_enhancement: bool = False,
    ) -> None:
        load_dotenv()
        self.access_key_id = access_key_id or os.getenv("ALIBABA_CLOUD_ACCESS_KEY_ID")
        self.access_key_secret = access_key_secret or os.getenv("ALIBABA_CLOUD_ACCESS_KEY_SECRET")
        self.endpoint = endpoint or os.getenv("ALIYUN_DOCMIND_ENDPOINT") or "docmind-api.cn-hangzhou.aliyuncs.com"
        self.cache_dir = Path(cache_dir) if cache_dir else Path(__file__).parent.parent / ".docmind_cache"
        self.poll_interval = poll_interval
        self.timeout_seconds = timeout_seconds
        self.layout_step_size = layout_step_size
        self.formula_enhancement = formula_enhancement
        self.llm_enhancement = llm_enhancement

        self._md_parser = MarkdownParser()
        self._client: Any = None  # 懒加载：只有真的调云端 API 时才初始化，离线测本地 .md/缓存零报错！

    def parse(
        self,
        content: str,
        source_id: str,
        page_title: str | None = None,
    ) -> TreeNode:
        """如果传入的是纯字符串内容，直接复用 MarkdownParser 解析。"""
        return self._md_parser.parse(content=content, source_id=source_id, page_title=page_title)

    def parse_file(
        self,
        file_path: str | Path,
        page_title: str | None = None,
        encoding: str = "utf-8",
    ) -> TreeNode:
        """万能文件入口：按后缀名自动选择本地快速解析或阿里云 DocMind 云端大模型解析。"""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"找不到待解析文件: {path}")

        ext = path.suffix.lower()
        resolved_title = page_title or path.stem

        # 1) Markdown 文件 -> 本地零成本秒解
        if ext in LOCAL_MD_EXTENSIONS:
            return self._md_parser.parse_file(path, page_title=resolved_title, encoding=encoding)

        # 2) 纯文本 .txt -> 本地直接按空行包装成 TreeNode
        if ext in LOCAL_TXT_EXTENSIONS:
            text = path.read_text(encoding=encoding)
            return self._parse_plain_text(text=text, source_id=path.name, page_title=resolved_title)

        # 3) PDF / Word / PPT / 图片等 -> 走阿里云 DocMind（优先读本地哈希缓存！）
        if ext not in DOCMIND_SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"暂不支持的文件格式: {ext!r}。支持格式: "
                f"{sorted(LOCAL_MD_EXTENSIONS | LOCAL_TXT_EXTENSIONS | DOCMIND_SUPPORTED_EXTENSIONS)}"
            )

        layouts = self._fetch_or_load_cached_layouts(path)
        return self.layouts_to_tree(
            layouts=layouts,
            source_id=path.name,
            page_title=resolved_title,
        )

    def parse_url(
        self,
        file_url: str,
        file_name: str,
        page_title: str | None = None,
    ) -> TreeNode:
        """支持直接传公网或阿里云 OSS 文件 URL（无需先下载到本地）提交解析！"""
        from alibabacloud_docmind_api20220711 import models as dm_models

        client = self._get_client()
        ext = Path(file_name).suffix.lstrip(".").lower() or None
        req = dm_models.SubmitDocParserJobRequest(
            file_url=file_url,
            file_name=file_name,
            file_name_extension=ext,
            output_html_table=True,
            need_header_footer=False,
            formula_enhancement=self.formula_enhancement,
            llm_enhancement=self.llm_enhancement,
        )
        resp = client.submit_doc_parser_job(req)
        job_id = self._extract_job_id(resp)
        self._wait_for_job(job_id)
        layouts = self._fetch_all_layouts(job_id)
        return self.layouts_to_tree(
            layouts=layouts,
            source_id=file_name,
            page_title=page_title or Path(file_name).stem,
        )

    # =================================================================
    # 云端 3 步异步调用 + 本地 SHA-256 缓存
    # =================================================================
    def _get_client(self) -> Any:
        """懒加载阿里云 DocMind SDK 客户端。"""
        if self._client is not None:
            return self._client

        if not self.access_key_id or not self.access_key_secret:
            raise ValueError(
                "未配置阿里云凭证！请在项目 .env 中添加：\n"
                "  ALIBABA_CLOUD_ACCESS_KEY_ID=你的AK\n"
                "  ALIBABA_CLOUD_ACCESS_KEY_SECRET=你的SK"
            )

        from alibabacloud_docmind_api20220711.client import Client as DocMindClient
        from alibabacloud_tea_openapi import models as open_api_models

        config = open_api_models.Config(
            access_key_id=self.access_key_id,
            access_key_secret=self.access_key_secret,
            endpoint=self.endpoint,
        )
        self._client = DocMindClient(config)
        return self._client

    def _fetch_or_load_cached_layouts(self, file_path: Path) -> list[dict[str, Any]]:
        """先查本地 SHA-256 缓存，未命中再调用阿里云 DocMind 异步解析并写缓存。"""
        file_hash = hashlib.sha256(file_path.read_bytes()).hexdigest()[:16]
        cache_file = self.cache_dir / f"{file_path.stem}_{file_hash}.json"

        if cache_file.exists():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cached, list):
                return cached

        # 缓存未命中 -> 走云端 3 步：Submit -> Poll -> Paginated GetResult
        job_id = self._submit_local_file(file_path)
        self._wait_for_job(job_id)
        layouts = self._fetch_all_layouts(job_id)

        # 写入本地缓存，下次跑同一个文件 0 费用、秒级返回
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(layouts, ensure_ascii=False, indent=2), encoding="utf-8")
        return layouts

    def _submit_local_file(self, file_path: Path) -> str:
        """云端第 1 步：以本地二进制流方式提交大模型版解析任务，返回 job_id。"""
        from alibabacloud_docmind_api20220711 import models as dm_models
        from alibabacloud_tea_util import models as util_models

        client = self._get_client()
        ext = file_path.suffix.lstrip(".").lower() or None

        with file_path.open("rb") as f:
            req = dm_models.SubmitDocParserJobAdvanceRequest(
                file_url_object=f,
                file_name=file_path.name,
                file_name_extension=ext,
                output_html_table=True,        # 保留完整合并单元格 HTML，交由咱们精准展开！
                need_header_footer=False,      # 服务端自动过滤页眉页脚
                formula_enhancement=self.formula_enhancement,
                llm_enhancement=self.llm_enhancement,
            )
            runtime = util_models.RuntimeOptions()
            resp = client.submit_doc_parser_job_advance(req, runtime)

        return self._extract_job_id(resp)

    def _wait_for_job(self, job_id: str) -> None:
        """云端第 2 步：轮询 QueryDocParserStatus，直到解析成功或超时。"""
        from alibabacloud_docmind_api20220711 import models as dm_models

        client = self._get_client()
        deadline = time.monotonic() + self.timeout_seconds

        while time.monotonic() < deadline:
            req = dm_models.QueryDocParserStatusRequest(id=job_id)
            resp = client.query_doc_parser_status(req)
            body = resp.body
            data = getattr(body, "data", None)
            status = str(getattr(data, "status", "") or "").lower()

            if status == "success":
                return
            if status in ("fail", "failed", "error"):
                msg = getattr(body, "message", None) or getattr(data, "message", None) or "未知错误"
                raise RuntimeError(f"阿里云文档解析失败 (job_id={job_id}): {msg}")

            time.sleep(self.poll_interval)

        raise TimeoutError(f"阿里云文档解析超时 (>{self.timeout_seconds}s, job_id={job_id})")

    def _fetch_all_layouts(self, job_id: str) -> list[dict[str, Any]]:
        """云端第 3 步：分页拉取 GetDocParserResult 全部 layouts 区块（大 PDF 绝不截断！）。"""
        from alibabacloud_docmind_api20220711 import models as dm_models

        client = self._get_client()
        all_layouts: list[dict[str, Any]] = []
        offset = 0

        while True:
            req = dm_models.GetDocParserResultRequest(
                id=job_id,
                layout_num=offset,
                layout_step_size=self.layout_step_size,
            )
            resp = client.get_doc_parser_result(req)
            data = getattr(resp.body, "data", None) or {}
            batch = data.get("layouts", []) if isinstance(data, dict) else []

            if not batch:
                break

            all_layouts.extend(batch)
            if len(batch) < self.layout_step_size:
                break
            offset += len(batch)

        return all_layouts

    @staticmethod
    def _extract_job_id(resp: Any) -> str:
        body = getattr(resp, "body", None)
        data = getattr(body, "data", None)
        job_id = getattr(data, "id", None) if data is not None else None
        if not job_id:
            msg = getattr(body, "message", None) or str(body)
            raise RuntimeError(f"提交阿里云文档解析任务失败，未返回 job_id: {msg}")
        return str(job_id)

    # =================================================================
    # 核心转换器：阿里云 layouts JSON -> 标准结构树 TreeNode
    # =================================================================
    def layouts_to_tree(
        self,
        layouts: list[dict[str, Any]],
        source_id: str,
        page_title: str | None = None,
    ) -> TreeNode:
        """将阿里云 DocMind 返回的 layouts 数组转换为标准结构树 TreeNode。

        单独公开这个方法的好处：
        - 离线测试/调试时，可以直接喂一份本地保存的 layouts JSON 跑通全链路，不花一分钱！
        """
        node_seq = 0

        def next_id() -> str:
            nonlocal node_seq
            node_seq += 1
            return f"node_{node_seq:03d}"

        resolved_title = page_title or Path(source_id).stem or source_id
        page_node = TreeNode(
            node_id=next_id(),
            node_type=NodeType.PAGE,
            title=resolved_title,
            level=0,
            raw_meta={"source_id": source_id, "parser": "aliyun_docmind"},
        )
        heading_stack: list[TreeNode] = [page_node]

        for layout in layouts:
            ltype = str(layout.get("type") or "").strip().lower()
            sub_type = str(layout.get("subType") or "").strip().lower()

            # 1) 过滤页眉、页脚、页码、水印等纯版面噪声
            if ltype in NOISE_LAYOUT_TYPES or sub_type in NOISE_LAYOUT_TYPES:
                continue

            md_text = str(layout.get("markdownContent") or layout.get("text") or "").strip()
            page_nums = layout.get("pageNum") or []
            page_num = page_nums[0] if isinstance(page_nums, list) and page_nums else page_nums
            base_meta: dict[str, Any] = {}
            if page_num not in (None, "", []):
                base_meta["page_num"] = page_num

            # 2) 标题区块（type == "title" 或 markdownContent 以 # 开头）-> 用标题栈挂树！
            heading_match = MD_HEADING_PREFIX.match(md_text)
            if ltype == "title" or heading_match:
                if heading_match:
                    level = len(heading_match.group(1))
                    title_text = heading_match.group(2).strip()
                else:
                    raw_level = layout.get("level") or layout.get("titleLevel") or 1
                    try:
                        level = max(1, min(6, int(raw_level)))
                    except (ValueError, TypeError):
                        level = 1
                    title_text = md_text.lstrip("#").strip()

                if not title_text:
                    continue

                heading_node = TreeNode(
                    node_id=next_id(),
                    node_type=NodeType.HEADING,
                    title=title_text,
                    level=level,
                    raw_meta=base_meta,
                )
                while len(heading_stack) > 1 and heading_stack[-1].level >= level:
                    heading_stack.pop()
                heading_stack[-1].children.append(heading_node)
                heading_stack.append(heading_node)
                continue

            # 3) 表格区块 -> 支持 HTML 合并单元格展开 + 标准 Markdown 表格双兼容！
            if ltype == "table" or "<table" in md_text.lower():
                table_node = self._build_table_node(
                    raw_content=md_text,
                    node_id=next_id(),
                    base_meta=base_meta,
                )
                if table_node is not None:
                    heading_stack[-1].children.append(table_node)
                continue

            # 4) 图片 / 图表区块
            if ltype in ("figure", "image", "picture", "chart", "figure_name") or MD_IMAGE_PATTERN.fullmatch(md_text):
                image_node = self._build_image_node(
                    layout=layout,
                    md_text=md_text,
                    node_id=next_id(),
                    base_meta=base_meta,
                )
                if image_node is not None:
                    heading_stack[-1].children.append(image_node)
                continue

            # 5) 代码块
            fence_match = MD_FENCE_PATTERN.match(md_text)
            if ltype == "code" or fence_match:
                if fence_match:
                    lang = fence_match.group(1).strip()
                    code_body = fence_match.group(2).rstrip("\n")
                else:
                    lang = str(layout.get("language") or "").strip()
                    code_body = md_text
                if code_body.strip():
                    code_meta = {**base_meta, "language": lang}
                    heading_stack[-1].children.append(
                        TreeNode(
                            node_id=next_id(),
                            node_type=NodeType.CODE,
                            text=code_body,
                            raw_meta=code_meta,
                        )
                    )
                continue

            # 6) 其他（正文段落、列表、公式等）-> 归为 PARAGRAPH
            if md_text:
                heading_stack[-1].children.append(
                    TreeNode(
                        node_id=next_id(),
                        node_type=NodeType.PARAGRAPH,
                        text=md_text,
                        raw_meta=base_meta,
                    )
                )

        return page_node

    @staticmethod
    def _build_table_node(
        raw_content: str,
        node_id: str,
        base_meta: dict[str, Any],
    ) -> TreeNode | None:
        """将 DocMind 返回的 HTML 表格或 Markdown 表格转成 TreeNode(TABLE)。"""
        if not raw_content.strip():
            return None

        if "<table" in raw_content.lower():
            header_rows, data_rows = parse_html_table(raw_content)
            if not header_rows and not data_rows:
                return None

            # 如果是多级表头（>=2 行），同时把 header_rows 交给 Step 6 TableNormalizer 压平！
            if len(header_rows) > 1:
                from ..table_normalizer import TableNormalizer

                norm = TableNormalizer().normalize(header_rows=header_rows, rows=data_rows)
                headers = norm.headers
                rows = norm.rows
            else:
                headers = header_rows[0] if header_rows else []
                rows = data_rows

            md_table = render_markdown_table(headers, rows)
            meta = {
                **base_meta,
                "headers": headers,
                "rows": rows,
                "num_rows": len(rows),
                "num_cols": len(headers),
            }
            if len(header_rows) > 1:
                meta["header_rows"] = header_rows
            return TreeNode(node_id=node_id, node_type=NodeType.TABLE, text=md_table, raw_meta=meta)

        # 否则按标准 Markdown 表格解析
        headers, rows = parse_markdown_table(raw_content)
        md_table = render_markdown_table(headers, rows) if headers or rows else raw_content
        meta = {
            **base_meta,
            "headers": headers,
            "rows": rows,
            "num_rows": len(rows),
            "num_cols": len(headers),
        }
        return TreeNode(node_id=node_id, node_type=NodeType.TABLE, text=md_table, raw_meta=meta)

    @staticmethod
    def _build_image_node(
        layout: dict[str, Any],
        md_text: str,
        node_id: str,
        base_meta: dict[str, Any],
    ) -> TreeNode | None:
        """提取 DocMind 图片区块的 URL 与说明文字。"""
        url = ""
        alt = ""
        title = ""

        img_match = MD_IMAGE_PATTERN.search(md_text)
        if img_match:
            alt = img_match.group(1).strip()
            url = img_match.group(2).strip()
            title = (img_match.group(3) or "").strip()

        # 兼容 DocMind 在 layout 里直接给 imageUrl / blocks 的情况
        if not url:
            url = str(layout.get("imageUrl") or layout.get("url") or "").strip()

        desc_parts = [p for p in [alt, title, str(layout.get("text") or "").strip()] if p]
        # 保序去重描述片段
        desc_parts = list(dict.fromkeys(desc_parts))
        desc_text = " - ".join(desc_parts) if desc_parts else (f"图片({url})" if url else "文档插图")

        meta = {**base_meta, "url": url, "alt": alt, "title": title}
        return TreeNode(node_id=node_id, node_type=NodeType.IMAGE, text=desc_text, raw_meta=meta)

    @staticmethod
    def _parse_plain_text(text: str, source_id: str, page_title: str) -> TreeNode:
        """将纯 .txt 文件按空行直接包装成标准 TreeNode（0 费用本地处理）。"""
        page = TreeNode(
            node_id="node_001",
            node_type=NodeType.PAGE,
            title=page_title,
            level=0,
            raw_meta={"source_id": source_id, "parser": "plain_text"},
        )
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]
        for idx, para in enumerate(paragraphs, start=2):
            page.children.append(
                TreeNode(
                    node_id=f"node_{idx:03d}",
                    node_type=NodeType.PARAGRAPH,
                    text=para,
                )
            )
        return page
