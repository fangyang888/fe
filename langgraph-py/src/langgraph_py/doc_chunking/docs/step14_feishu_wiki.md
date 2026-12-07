# Step 14：飞书知识库接入（原生 Docx 解析 + 上传文件增量同步）

> 本步骤把飞书知识库直接变成咱们 `doc_chunking` 的**免费在线文档管理后台**：以后你在飞书网页/手机里新建文档、修改内容或拖入 PDF/Word/Markdown，运行一次同步就能自动增量切块入库！

---

## 1. 新增了哪两个核心模块？

| 文件 | 作用 |
| :--- | :--- |
| [feishu_parser.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/doc_chunking/parsers/feishu_parser.py) | 1. **`FeishuClient`**：纯 `httpx` 轻量封装飞书 Open API（自动缓存刷新 `tenant_access_token`、自动翻页、权限错误友好提示）<br>2. **`FeishuDocParser`**：直接把飞书新版文档的 `blocks` JSON 无损映射为标准 `TreeNode`（含 H1~H6 标题树、代码块语言、图片、合并单元格表格） |
| [feishu_sync.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/doc_chunking/feishu_sync.py) | **`FeishuWikiSyncer`**：遍历飞书知识空间的所有目录与子节点，支持 **原生 `docx` + 上传的 `file`（PDF/Word/MD/图片）** 双轨同步，并基于 `obj_edit_time` 实现 **0 费用增量跳过** |

---

## 2. 飞书后台一次性配置检查清单

1. **`.env` 凭证**：
   ```env
   FEISHU_APP_ID=你的新团队应用AppID
   FEISHU_APP_SECRET=你的新团队应用AppSecret
   # 可选：指定默认知识空间 ID（不填时若应用只可见 1 个空间会自动选中）
   # FEISHU_SPACE_ID=7xxxxxxxxxx
   ```
2. **权限管理 → 应用身份权限**（最小只读 3 项，安全防误删）：
   - `wiki:wiki:readonly`（查看知识库）
   - `docx:document:readonly`（查看新版文档）
   - `drive:drive:readonly`（查看/下载云空间上传的文件）
3. **版本管理与发布**：开通权限后，创建新版本并发布（否则依然会报 `99991672`）。
4. **知识库门禁**：进入目标飞书知识库 → **知识库设置 → 成员设置 → 添加成员** → 把自建应用（或包含它的机器人群）加为 **「可阅读」**。

---

## 3. 三行代码同步并问答

```python
from langgraph_py.doc_chunking import FeishuWikiSyncer, KnowledgeBaseManager

with KnowledgeBaseManager(storage_dir="./my_kb_data") as kb:
    with FeishuWikiSyncer(kb=kb) as syncer:
        # 可以直接粘贴知识库任意一页的网址，或者什么都不传自动选唯一可见空间
        report = syncer.sync_space(
            kb_id="feishu_kb",
            # wiki_url_or_token="https://xxx.feishu.cn/wiki/你的节点token",
            delete_removed=True,  # 飞书里删掉的文档，本地向量库也同步删掉
        )
        print(report.summary())

    qa = kb.ask(kb_id="feishu_kb", question="根据知识库文档回答你的问题")
    qa.show()
```

---

## 4. 为什么这样做既准又省钱？

1. **原生飞书文档零失真**：不绕弯转纯文本，直接吃飞书 `blocks` JSON，合并单元格自动前向/向下填充，代码块带准确语言标签交给 `CodeChunker` 语法树切分。
2. **上传文件复用你的解析器工厂**：你在飞书里拖进去的 PDF/Word/Markdown，下载后直接交给当前 `kb` 的解析器（默认免费 `DoclingParser`，随时可 `kb.switch_parser("aliyun")`）。
3. **双重省钱**：
   - 没改过的飞书页面看一眼 `obj_edit_time` 指纹直接跳过，连 blocks 都不拉、文件都不下载；
   - 改了其中几段话的长文档，底层 `SQLiteEmbeddingCache` 依然命中未改动的切片向量，**只为改动的那几块付费**。
