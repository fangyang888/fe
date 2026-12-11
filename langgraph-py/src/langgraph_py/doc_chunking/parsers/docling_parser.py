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
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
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
        device: str | None = None,
        isolate_subprocess: bool | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir else Path(__file__).parent.parent / ".docling_cache"
        self.enable_ocr = enable_ocr
        self.enable_table_structure = enable_table_structure
        self.device = device or os.getenv("DOCLING_DEVICE") or self._default_safe_device()
        # macOS 上与 Milvus Lite (gRPC) 同进程运行 PyTorch/docling-parse 易触发 SIGSEGV，
        # 默认用独立短生命周期子进程完成 PDF 转换（完成后自动释放全部 PyTorch 内存）。
        if isolate_subprocess is None:
            self.isolate_subprocess = platform.system() == "Darwin"
        else:
            self.isolate_subprocess = isolate_subprocess

        self._md_parser = MarkdownParser()
        self._converter: Any = None  # 懒加载：只有处理非 .md/.txt 文档时才初始化 Docling

    @staticmethod
    def _default_safe_device() -> str:
        """在 macOS < 15 上默认使用 CPU，规避 PyTorch MPS 调用 MPSNDArray 新接口导致崩溃。"""
        if platform.system() == "Darwin":
            ver = platform.mac_ver()[0]
            try:
                major = int(ver.split(".")[0]) if ver else 0
                if 0 < major < 15:
                    return "cpu"
            except ValueError:
                return "cpu"
        return "auto"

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
        markdown_text = self._normalize_flat_textbook_headings(markdown_text)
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

        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        pdf_options = PdfPipelineOptions()
        pdf_options.do_ocr = self.enable_ocr
        pdf_options.do_table_structure = self.enable_table_structure
        device_map = {
            "cpu": AcceleratorDevice.CPU,
            "mps": AcceleratorDevice.MPS,
            "cuda": AcceleratorDevice.CUDA,
            "auto": AcceleratorDevice.AUTO,
        }
        resolved_device = device_map.get(self.device.strip().lower(), AcceleratorDevice.AUTO)
        pdf_options.accelerator_options = AcceleratorOptions(device=resolved_device)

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

        if self.isolate_subprocess:
            self._run_isolated_convert(file_path=file_path, cache_file=cache_file)
            return cache_file.read_text(encoding="utf-8")

        converter = self._get_converter()
        conv_res = converter.convert(str(file_path))
        md_text = conv_res.document.export_to_markdown()
        md_text = self._sanitize_markdown(md_text)

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(md_text, encoding="utf-8")
        return md_text

    def _run_isolated_convert(self, file_path: Path, cache_file: Path) -> None:
        """在干净的子进程中执行 Docling 转换并写入缓存文件，彻底避免与 Milvus Lite gRPC 线程冲突。"""
        script = (
            "from pathlib import Path; "
            "import sys; "
            "from langgraph_py.doc_chunking.parsers.docling_parser import DoclingParser; "
            "p = DoclingParser("
            "cache_dir=sys.argv[1], "
            "enable_ocr=(sys.argv[2] == '1'), "
            "enable_table_structure=(sys.argv[3] == '1'), "
            "device=sys.argv[4], "
            "isolate_subprocess=False"
            "); "
            "p.convert_to_markdown(Path(sys.argv[5]))"
        )
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(self.cache_dir),
                "1" if self.enable_ocr else "0",
                "1" if self.enable_table_structure else "0",
                self.device,
                str(file_path.resolve()),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0 or not cache_file.exists():
            err_tail = (proc.stderr or proc.stdout or "").strip()[-800:]
            raise RuntimeError(f"Docling 子进程解析失败 (exit={proc.returncode}): {err_tail}")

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
    def _normalize_flat_textbook_headings(md_text: str) -> str:
        """修复 Docling 对 PDF 教材导出的“全篇平级 ## 标题”问题，还原 H1(单元) -> H2(小节/练习) -> H3(微活动) 层级。

        安全保护：仅当全文存在 >= 8 个标题且所有标题全为同一层级时触发，
        绝不改动原本已经具备多级标题结构的文档。
        """
        lines = md_text.splitlines()
        heading_re = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
        heading_levels: set[int] = set()
        heading_count = 0
        for ln in lines:
            m = heading_re.match(ln)
            if m:
                heading_levels.add(len(m.group(1)))
                heading_count += 1

        if heading_count < 8 or len(heading_levels) != 1:
            return md_text

        explicit_h1_re = re.compile(
            r"^(?:第[一二三四五六七八九十百\d]+[单元章课讲编部篇]|Unit\s+\d+|Recycle\s+\d+|"
            r"目\s*录|总复习|附\s*页|编者的话|后\s*记|语文园地|快乐读书吧|口语交际|习作)"
        )
        numbered_unit_re = re.compile(r"^(?P<num>[1-9]\d?)\s+(?P<rest>[\u4e00-\u9fff].{1,24})$")
        unit_blacklist_re = re.compile(
            r"^(?:(?:秒|分米|厘米|毫米|千米|米|吨|千克|克|元|角|分|分钟|小时|个|人|只|本|页|条|块)(?:$|\s|[=＝是占有多长重])"
            r"|连一连|口算|算一算|填一填|画一画|比一比|选一选)"
        )
        h3_activity_re = re.compile(
            r"^(?:做一做|阅读与理解|分析与解答|回顾与反思|试一试|想一想|议一议|练一练|"
            r"[（(]\d+[）)]|连一连|口算|比一比|算一算|填一填|画一画)"
        )

        # 第一遍：识别真实按顺序递增的单元编号（如 1 时、分、秒 -> 2 万以内的加法... -> 10 总复习）
        last_unit_num = 0
        in_unit = False
        has_h2_in_unit = False
        rebuilt: list[str] = []

        for ln in lines:
            m = heading_re.match(ln)
            if not m:
                rebuilt.append(ln)
                continue

            title = m.group(2).strip()
            is_h1 = False

            if explicit_h1_re.match(title):
                is_h1 = True
            else:
                nm = numbered_unit_re.match(title)
                if nm and "=" not in title and not title.endswith(("。", "？", "！", "?", "!")):
                    num = int(nm.group("num"))
                    rest = nm.group("rest").strip()
                    if not unit_blacklist_re.match(rest):
                        if (last_unit_num == 0 and num == 1) or (last_unit_num < num <= last_unit_num + 2):
                            is_h1 = True
                            last_unit_num = num

            if is_h1:
                rebuilt.append(f"# {title}")
                in_unit = True
                has_h2_in_unit = False
            elif in_unit and has_h2_in_unit and h3_activity_re.match(title):
                rebuilt.append(f"### {title}")
            else:
                rebuilt.append(f"## {title}")
                if in_unit:
                    has_h2_in_unit = True

        return "\n".join(rebuilt) + ("\n" if md_text.endswith("\n") else "")

    @staticmethod
    def _parse_plain_text(text: str, source_id: str, page_title: str) -> TreeNode:
        """将纯文本 `.txt` 解析为标准结构树，自动识别“首行短标题 + 正文行”小节结构。"""
        page = TreeNode(
            node_id="node_001",
            node_type=NodeType.PAGE,
            title=page_title,
            level=0,
            raw_meta={"source_id": source_id, "parser": "plain_text"},
        )
        blocks = [b.strip() for b in re.split(r"\n\s*\n+", text) if b.strip()]
        if not blocks:
            return page

        seq = 1

        def next_id() -> str:
            nonlocal seq
            seq += 1
            return f"node_{seq:03d}"

        def _is_short_heading_line(line: str) -> bool:
            s = line.strip()
            if not (1 <= len(s) <= 20):
                return False
            if re.search(r"[。！？；，,：:.=+\-×÷/()（）]", s):
                return False
            if s.isdigit():
                return False
            return True

        start_idx = 0
        # 若首段是单行文档标题（如“近似数与估算”），直接更新页面标题避免重复当成正文段落
        first_lines = [ln.strip() for ln in blocks[0].splitlines() if ln.strip()]
        if len(blocks) >= 2 and len(first_lines) == 1 and _is_short_heading_line(first_lines[0]):
            page.title = first_lines[0]
            start_idx = 1

        for block in blocks[start_idx:]:
            lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
            if len(lines) >= 2 and _is_short_heading_line(lines[0]):
                heading_node = TreeNode(
                    node_id=next_id(),
                    node_type=NodeType.HEADING,
                    title=lines[0],
                    level=2,
                )
                for body_line in lines[1:]:
                    heading_node.children.append(
                        TreeNode(
                            node_id=next_id(),
                            node_type=NodeType.PARAGRAPH,
                            text=body_line,
                        )
                    )
                page.children.append(heading_node)
            else:
                page.children.append(
                    TreeNode(
                        node_id=next_id(),
                        node_type=NodeType.PARAGRAPH,
                        text="\n".join(lines),
                    )
                )
        return page
