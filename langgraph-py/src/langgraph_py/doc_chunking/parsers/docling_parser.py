"""本地免费开源全格式文档解析器：DoclingParser（基于 IBM 开源 Docling）。

支持 100% 本地免费（0 API 费用、隐私文档不出本机）通吃全格式办公文档：
- `.md` / `.markdown`：直接走本地 `MarkdownParser`（毫秒级、零模型开销）
- `.txt`             ：直接本地按段落转 `TreeNode`（毫秒级）
- `.pdf` / `.docx` / `.pptx` / `.xlsx` / `.html` / `.png` / `.jpg` / `.webp` 等：
  调用 IBM 开源 `Docling (DocumentConverter)` 高精度识别版面、标题层级与表格，
  转为标准 Markdown 并自动修复未闭合代码围栏，再无缝交给 `MarkdownParser -> TreeNode`！

内置 2 大工程优化：
1. 【懒加载】：只有真正解析 PDF/Word/PPT/Excel 时才加载 Docling 模型，平时切 `.md` 秒启动；
2. 【SHA-256 本地缓存】：同一份 PDF 解析过一次就缓存到本地 `.docling_cache/`，以后重复切片 0 秒秒读！

最简用法：
    from langgraph_py.doc_chunking import DoclingParser, KnowledgeBaseManager

    with KnowledgeBaseManager(storage_dir="./my_kb_data", parser=DoclingParser()) as kb:
        kb.add_file("my_kb", "你的讲义.pdf")
        kb.add_file("my_kb", "产品需求.docx")
"""

import hashlib
from pathlib import Path
import re
from typing import Any

from ..schemas import NodeType, TreeNode
from .base import BaseDocumentParser
from .markdown_parser import MarkdownParser

LOCAL_MD_EXTENSIONS = {".md", ".markdown"}
LOCAL_TXT_EXTENSIONS = {".txt"}

# Docling 原生支持的主流办公与图文格式
DOCLING_SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
    ".html",
    ".htm",
    ".xhtml",
    ".asciidoc",
    ".adoc",
    ".png",
    ".jpg",
    ".jpeg",
    ".tiff",
    ".tif",
    ".bmp",
    ".webp",
}


class DoclingParser(BaseDocumentParser):
    """基于 IBM 开源 Docling 的 100% 本地免费多格式文档解析器。"""

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        enable_ocr: bool = True,
        enable_table_structure: bool = True,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir else Path(__file__).parent.parent / ".docling_cache"
        self.enable_ocr = enable_ocr
        self.enable_table_structure = enable_table_structure

        self._md_parser = MarkdownParser()
        self._converter: Any = None  # 懒加载：只有处理非 .md/.txt 文档时才初始化 Docling

    def parse(
        self,
        content: str,
        source_id: str,
        page_title: str | None = None,
    ) -> TreeNode:
        """若传入的是纯字符串，直接复用 MarkdownParser 解析。"""
        return self._md_parser.parse(content=content, source_id=source_id, page_title=page_title)

    def parse_file(
        self,
        file_path: str | Path,
        page_title: str | None = None,
        encoding: str = "utf-8",
    ) -> TreeNode:
        """本地万能文件入口：按后缀名自动路由到 MarkdownParser / 纯文本 / Docling。"""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"找不到待解析文件: {path}")

        ext = path.suffix.lower()
        resolved_title = page_title or path.stem

        # 1) Markdown -> 本地毫秒直通
        if ext in LOCAL_MD_EXTENSIONS:
            return self._md_parser.parse_file(path, page_title=resolved_title, encoding=encoding)

        # 2) 纯文本 .txt -> 本地按段落转 TreeNode
        if ext in LOCAL_TXT_EXTENSIONS:
            text = path.read_text(encoding=encoding)
            return self._parse_plain_text(text=text, source_id=path.name, page_title=resolved_title)

        # 3) PDF / DOCX / PPTX / XLSX / HTML / 图片 -> 走本地开源 Docling（带 SHA-256 缓存）
        if ext not in DOCLING_SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"DoclingParser 暂不支持格式: {ext!r}。支持格式: "
                f"{sorted(LOCAL_MD_EXTENSIONS | LOCAL_TXT_EXTENSIONS | DOCLING_SUPPORTED_EXTENSIONS)}"
            )

        markdown_text = self._convert_or_load_cached_markdown(path)
        tree = self._md_parser.parse(
            content=markdown_text,
            source_id=path.name,
            page_title=resolved_title,
        )
        tree.raw_meta["parser"] = "docling"
        return tree

    def convert_to_markdown(self, file_path: str | Path) -> str:
        """辅助方法：直接获取 Docling 转换后的干净 Markdown（方便调试或人工检查解析质量）。"""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"找不到文件: {path}")
        if path.suffix.lower() in LOCAL_MD_EXTENSIONS:
            return path.read_text(encoding="utf-8")
        return self._convert_or_load_cached_markdown(path)

    def _get_converter(self) -> Any:
        """懒加载 Docling DocumentConverter（按需配置 PDF 的 OCR 与表格结构识别选项）。"""
        if self._converter is not None:
            return self._converter

        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        pdf_options = PdfPipelineOptions()
        pdf_options.do_ocr = self.enable_ocr
        pdf_options.do_table_structure = self.enable_table_structure

        self._converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_options),
            }
        )
        return self._converter

    def _convert_or_load_cached_markdown(self, file_path: Path) -> str:
        """先查本地 SHA-256 缓存，未命中时调用 Docling 转换并落盘缓存。"""
        file_hash = hashlib.sha256(file_path.read_bytes()).hexdigest()[:16]
        mode_tag = f"ocr{int(self.enable_ocr)}_tbl{int(self.enable_table_structure)}"
        cache_file = self.cache_dir / f"{file_path.stem}_{file_hash}_{mode_tag}.md"

        if cache_file.exists():
            return cache_file.read_text(encoding="utf-8")

        converter = self._get_converter()
        conv_res = converter.convert(str(file_path))
        md_text = conv_res.document.export_to_markdown()
        md_text = self._sanitize_markdown(md_text)

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(md_text, encoding="utf-8")
        return md_text

    @staticmethod
    def _sanitize_markdown(md_text: str) -> str:
        """清洗 Docling 导出的 Markdown：
        1. 清理重复的 `<!-- image -->` 占位注释或多余连续空行；
        2. 兜底闭合奇数个代码围栏 ```，防止多米诺骨牌吞掉后续标题。
        """
        cleaned = re.sub(r"\n{3,}", "\n\n", md_text).strip()
        fence_count = sum(1 for ln in cleaned.splitlines() if ln.lstrip().startswith("```"))
        if fence_count % 2 == 1:
            cleaned += "\n```"
        return cleaned + "\n"

    @staticmethod
    def _parse_plain_text(text: str, source_id: str, page_title: str) -> TreeNode:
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
