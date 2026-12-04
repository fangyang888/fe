# Step 9 使用说明书：阿里云文档解析（大模型版 / DocMind）通吃全格式文件

> **对应代码**：[parsers/aliyun_docmind_parser.py](../parsers/aliyun_docmind_parser.py)  
> **测试与试跑脚本**：[tests/test_step9_aliyun_docmind.py](../tests/test_step9_aliyun_docmind.py)

---

## 1. 支持的文件格式（一个入口全包！）

- **本地 0 费用秒解**：`.md`、`.markdown`、`.txt`
- **阿里云大模型版高精度解析**：`.pdf`、`.doc`、`.docx`、`.ppt`、`.pptx`、`.jpg`、`.png`、`.html`、`.epub`

> **内置省钱缓存**：每个文件解析前会先算 SHA-256 哈希，结果自动缓存在 `doc_chunking/.docmind_cache/`。同一份 PDF 反复调切片阈值或重跑 Milvus，**以后全是 0 费用、0 等待**！

---

## 2. 配置阿里云凭证（只需 2 行）

1. 在阿里云控制台开通 **文档智能（DocMind）— 文档解析（大模型版）**；
2. 打开项目根目录的 `.env`，加上下面两行：
   ```env
   ALIBABA_CLOUD_ACCESS_KEY_ID=你的AccessKeyId
   ALIBABA_CLOUD_ACCESS_KEY_SECRET=你的AccessKeySecret
   ```
   *(可选：如果你的服务不在杭州，可以再加 `ALIYUN_DOCMIND_ENDPOINT=docmind-api.cn-beijing.aliyuncs.com`)*

---

## 3. 最简 3 行代码用法（全格式统一！）

```python
from langgraph_py.doc_chunking import AliyunDocMindParser, DocumentChunkingPipeline

pipeline = DocumentChunkingPipeline(parser=AliyunDocMindParser())
result = pipeline.process_file("你的文件.pdf")   # 换成 .docx / .pptx / .png / .md 都一样！
result.save_json("./output")
```

如果你要把文件直接从阿里云 OSS URL 提交（不下载到本地）：
```python
parser = AliyunDocMindParser()
tree = parser.parse_url(file_url="https://你的bucket.oss-cn-hangzhou.aliyuncs.com/a.pdf", file_name="a.pdf")
result = DocumentChunkingPipeline().process_tree(tree, source_id="a.pdf")
```

---

## 4. 怎么直接拿你自己的 PDF / Word / PPT 试跑？

配好 `.env` 里的两行 AK/SK 后，在终端运行这一行命令就行：
```bash
uv run python src/langgraph_py/doc_chunking/tests/test_step9_aliyun_docmind.py /path/to/你的文档.pdf
```
跑完后直接打开 `src/langgraph_py/doc_chunking/tests/output/docmind_demo/` 下的 `documents.json` 和 `chunks.json` 看效果！
