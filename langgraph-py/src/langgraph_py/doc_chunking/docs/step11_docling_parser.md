# Step 11 使用说明书：Docling 本地免费解析 + 随时一键切换阿里云

> **对应代码**：
> - Docling 解析器：[parsers/docling_parser.py](../parsers/docling_parser.py)
> - 统一一键切换工厂：[parsers/factory.py](../parsers/factory.py)
> - 验收与试跑脚本：[tests/test_docling_parser.py](../tests/test_docling_parser.py)

---

## 1. 支持 3 种极简方式，随时在 Docling（免费）与 阿里云（云端）间自由切换

### 方式 1：初始化时传 `parser_provider`（最直观！）
```python
from langgraph_py.doc_chunking import KnowledgeBaseManager

# 默认就是本地免费 Docling（支持 .md / .txt / .pdf / .docx / .pptx / .xlsx / .html / 图片）
with KnowledgeBaseManager(storage_dir="./my_kb_data", parser_provider="docling") as kb:
    kb.add_file("my_kb", "合同.docx")

# 随时切回阿里云文档解析（大模型版），只需改 1 个字符串！
with KnowledgeBaseManager(storage_dir="./my_kb_data", parser_provider="aliyun") as kb:
    kb.add_file("my_kb", "复杂扫描财报.pdf")
```

### 方式 2：在运行过程中直接热切换 `kb.switch_parser(...)`
```python
with KnowledgeBaseManager(storage_dir="./my_kb_data") as kb:
    print("当前解析器:", kb.parser_name)          # DoclingParser（免费本地）
    kb.add_file("my_kb", "普通电子版手册.pdf")

    kb.switch_parser("aliyun")                    # 临时切到阿里云啃超难扫描件！
    print("切换后:", kb.parser_name)              # AliyunDocMindParser
    kb.add_file("my_kb", "手写扫描合同.pdf")

    kb.switch_parser("docling", enable_ocr=False) # 切回 Docling 且关闭 OCR 提速！
```

### 方式 3：通过 `.env` 环境变量全局切换（上线运维最爱，改配置不改代码！）
在项目根目录 `.env` 加上这一行即可：
```env
# 可选值：docling（本地免费，默认） | aliyun（阿里云大模型版） | markdown（仅本地MD）
DOC_PARSER_PROVIDER=docling
```
以后代码里直接写 `KnowledgeBaseManager(storage_dir="./my_kb_data")`，改 `.env` 重启即全局生效！

---

## 2. 实用提速与试跑命令

- **一键拿自己的真实 PDF / Word / PPT / Excel 试跑 Docling**：
  ```bash
  # 如果首次自动下载模型慢，先配一下国内镜像：
  export HF_ENDPOINT=https://hf-mirror.com
  uv run python src/langgraph_py/doc_chunking/tests/test_docling_parser.py /path/to/你的文件.pdf
  ```
- **自带 SHA-256 本地缓存**：同一份文件解析过一次就缓存在 `doc_chunking/.docling_cache/`，下次重复切片 0 秒秒读！
