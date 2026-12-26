"""第 2 优先级核心检索增强：免费本地 BM25 + 向量 RRF 混合融合 + 可插拔 Rerank 重排。

为什么加上 BM25 混合检索后，技术文档/协议文档的准确率会暴涨？
- 【向量检索】擅长理解语义（“宝宝几岁几个月怎么查” <-> “获取宝宝月龄”）；
- 【BM25 关键词检索】擅长精确锁死专有名词、接口路径、参数名、型号（如 `tools/babyFeed/getBabyMonth`、`to_native`、`A200`）；
- 【RRF 倒数排名融合】把两路召回结果无痛融合：双路都排在前面的结果会被稳稳顶到 Top 1！
- 【可插拔 Reranker】可选接入硅基流动免费 `BAAI/bge-reranker-v2-m3` 或阿里云百炼 Rerank，进一步精排！
"""

from abc import ABC, abstractmethod
from collections import Counter
import json
import math
import os
import re
from typing import Any
from urllib import request as url_request

from dotenv import load_dotenv

# 匹配英文标识符/路径（含斜杠、点号、下划线、连字符）或连续中文片段
_ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9_./:-]+")
_CJK_SPAN_RE = re.compile(r"[\u4e00-\u9fff]+")
_CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")

# 极轻量中英文疑问/虚词停用词表（过滤长问句中的无意义高频词，减少 BM25 字面噪声）
BM25_STOPWORDS: frozenset[str] = frozenset(
    {
        # 中文单字虚词与疑问词
        "的", "了", "吗", "呢", "啊", "吧", "呀", "着", "过",
        "是", "在", "有", "和", "与", "或", "及", "把", "被",
        "给", "向", "从", "到", "为", "对", "这", "那", "哪",
        "些", "个", "么", "什", "怎", "如", "何", "请", "问",
        # 中文高频双字疑问/连接词（2-gram）
        "怎么", "如何", "什么", "哪些", "哪个", "哪几", "是否",
        "可以", "需要", "请问", "一下", "进行", "使用", "以及",
        "或者", "关于", "多少", "有没有",
        # 英文高频功能词
        "the", "is", "are", "was", "were", "a", "an", "to", "of",
        "in", "on", "for", "and", "or", "how", "what", "when",
        "where", "why", "can", "do", "does", "with", "this",
        "that", "it", "be", "by", "as", "at", "from",
    }
)


def tokenize_for_bm25(text: str, remove_stopwords: bool = True) -> list[str]:
    """专为中英文技术文档 / URI 协议 / 代码设计的零依赖混合分词器。

    核心技巧：
    1. 英文路径与驼峰词（如 `tools/babyFeed/getBabyMonth`）：
       - 既保留完整小写串 `tools/babyfeed/getbabymonth`（精确路径直接满分！）
       - 又按 `/` `.` `_` `-` `:` 拆分出 `tools`、`babyfeed`、`getbabymonth`
       - 还把驼峰 `getBabyMonth` 拆成 `get`、`baby`、`month`，搜单词也能命中！
    2. 中文片段（如 `获取宝宝月龄`）：
       - 提取单字 + 相邻双字 2-gram（`获取`, `取宝`, `宝宝`, `宝月`, `月龄`），
         无需安装重型分词词典，精准覆盖中文短语与专业术语！
    3. 轻量停用词过滤（`remove_stopwords=True`）：
       - 过滤“怎么/什么/需要/的/the/how”等高频虚词，避免长问句噪声稀释核心术语权重；
       - 若极端情况下全部词元都是停用词，自动回退保留原词元防止结果为空。
    """
    if not text:
        return []

    raw_tokens: list[str] = []

    # 1) 提取英文 / 数字 / 协议路径 / 代码标识符
    for match in _ASCII_TOKEN_RE.finditer(text):
        raw = match.group(0).strip("./:-_")
        if not raw:
            continue
        low = raw.lower()
        raw_tokens.append(low)

        # 按分隔符拆出子词（如 tools/babyFeed/getBabyMonth -> tools, babyFeed, getBabyMonth）
        parts = [p for p in re.split(r"[/.:_-]+", raw) if p]
        if len(parts) > 1:
            for p in parts:
                raw_tokens.append(p.lower())
        # 对驼峰词进一步拆分（如 getBabyMonth -> get, baby, month）
        for p in parts:
            camel_parts = [cp.lower() for cp in _CAMEL_SPLIT_RE.split(p) if len(cp) >= 2]
            if len(camel_parts) > 1:
                raw_tokens.extend(camel_parts)

    # 2) 提取中文单字 + 2-gram 双字词
    for match in _CJK_SPAN_RE.finditer(text):
        span = match.group(0)
        for ch in span:
            raw_tokens.append(ch)
        for i in range(len(span) - 1):
            raw_tokens.append(span[i : i + 2])

    if not remove_stopwords:
        return raw_tokens

    filtered = [tok for tok in raw_tokens if tok not in BM25_STOPWORDS]
    # 极端兜底：如果整句全由停用词组成（如 "是什么"），回退保留原词元
    return filtered if filtered else raw_tokens


class BM25Retriever:
    """标准 Okapi BM25 本地免费关键词检索器（毫秒级，零外部依赖）。"""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b

    def search(
        self,
        query: str,
        candidates: list[dict[str, Any]],
        top_k: int = 10,
    ) -> list[tuple[dict[str, Any], float]]:
        """对候选切片列表计算 Okapi BM25 得分，返回得分最高的 Top-K `(chunk_dict, score)`。"""
        query_terms = tokenize_for_bm25(query)
        if not query_terms or not candidates:
            return []

        query_term_set = set(query_terms)
        num_docs = len(candidates)

        # 统计每篇文档的词频与文档长度，同时统计每个查询词出现在多少篇文档中（DF）
        doc_tfs: list[Counter[str]] = []
        doc_lens: list[int] = []
        df: Counter[str] = Counter()

        for cand in candidates:
            doc_tokens = tokenize_for_bm25(cand.get("index_text") or cand.get("content") or "")
            tf = Counter(doc_tokens)
            doc_tfs.append(tf)
            doc_lens.append(len(doc_tokens))
            for qt in query_term_set:
                if qt in tf:
                    df[qt] += 1

        avgdl = (sum(doc_lens) / num_docs) if num_docs else 1.0
        if avgdl <= 0:
            avgdl = 1.0

        scored: list[tuple[dict[str, Any], float]] = []
        for idx, cand in enumerate(candidates):
            tf = doc_tfs[idx]
            dl = doc_lens[idx]
            score = 0.0
            for qt in query_terms:
                freq = tf.get(qt, 0)
                if freq == 0:
                    continue
                doc_freq = df[qt]
                # 标准 Lucene/Okapi IDF 平滑公式，确保恒为正数
                idf = math.log(1.0 + (num_docs - doc_freq + 0.5) / (doc_freq + 0.5))
                denom = freq + self.k1 * (1.0 - self.b + self.b * (dl / avgdl))
                score += idf * (freq * (self.k1 + 1.0) / denom)

            if score > 0:
                scored.append((cand, round(score, 4)))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]


def rrf_fuse_ranked_lists(
    vector_hits: list[Any],
    bm25_hits: list[Any],
    top_k: int,
    k: int = 60,
    vector_weight: float = 1.0,
    bm25_weight: float = 1.0,
) -> list[Any]:
    """RRF（Reciprocal Rank Fusion，倒数排名融合）合并向量检索与 BM25 检索结果。

    公式：
        fused_score(chunk) = vector_weight / (k + rank_vec) + bm25_weight / (k + rank_bm25)

    为什么 RRF 是工业界最稳的混合检索融合算法？
    因为向量相似度（0~1）和 BM25 分数（0~30+）量纲完全不同，不能直接相加；
    RRF 只看各自的【排名】，天生免调参、极稳健，且双路同时命中的切片得分翻倍直冲 Top 1！
    """
    scores: dict[str, float] = {}
    hit_map: dict[str, Any] = {}
    sources_map: dict[str, list[str]] = {}

    for rank, hit in enumerate(vector_hits, start=1):
        cid = hit.chunk_id
        scores[cid] = scores.get(cid, 0.0) + vector_weight / (k + rank)
        hit_map[cid] = hit
        sources_map.setdefault(cid, []).append(f"vector#{rank}")

    for rank, hit in enumerate(bm25_hits, start=1):
        cid = hit.chunk_id
        scores[cid] = scores.get(cid, 0.0) + bm25_weight / (k + rank)
        if cid not in hit_map:
            hit_map[cid] = hit
        sources_map.setdefault(cid, []).append(f"bm25#{rank}")

    ranked_ids = sorted(scores.keys(), key=lambda cid: scores[cid], reverse=True)[:top_k]
    fused: list[Any] = []
    for cid in ranked_ids:
        base_hit = hit_map[cid]
        # 保留融合分数（乘以 100 缩放到更直观的小数区间，同时记录来源通道）
        fused_hit = base_hit.model_copy(
            update={
                "score": round(scores[cid], 4),
                "retrieval_channel": "+".join(sources_map[cid]),
            }
        )
        fused.append(fused_hit)
    return fused


class BaseReranker(ABC):
    """可插拔 Rerank 重排器抽象基类。"""

    @abstractmethod
    def rerank(self, query: str, hits: list[Any], top_k: int) -> list[Any]:
        """对初筛召回的候选 hits 重新精排，返回最相关的 Top-K。"""
        raise NotImplementedError


class HTTPReranker(BaseReranker):
    """通用 HTTP `/rerank` 重排客户端（兼容硅基流动免费 bge-reranker-v2-m3、Jina、Cohere 等）。

    配置方式（写入 .env 即可一键启用）：
        RERANK_API_URL=https://api.siliconflow.cn/v1/rerank
        RERANK_API_KEY=你的Key
        RERANK_MODEL=BAAI/bge-reranker-v2-m3
    """

    def __init__(
        self,
        api_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 15.0,
        min_score: float | None = None,
    ) -> None:
        load_dotenv()
        self.api_url = api_url or os.getenv("RERANK_API_URL") or ""
        self.api_key = api_key or os.getenv("RERANK_API_KEY") or ""
        self.model = model or os.getenv("RERANK_MODEL") or "BAAI/bge-reranker-v2-m3"
        self.timeout = timeout
        if min_score is not None:
            self.min_score: float | None = float(min_score)
        else:
            raw_min = (os.getenv("RERANK_MIN_SCORE") or "").strip()
            self.min_score = float(raw_min) if raw_min else None

        if not self.api_url or not self.api_key:
            raise ValueError("启用 HTTPReranker 需要配置 RERANK_API_URL 和 RERANK_API_KEY")

    def rerank(self, query: str, hits: list[Any], top_k: int) -> list[Any]:
        if not hits:
            return []

        docs = [
            f"{' / '.join(h.breadcrumbs)}\n{h.content}" if h.breadcrumbs else h.content
            for h in hits
        ]
        payload = json.dumps(
            {
                "model": self.model,
                "query": query,
                "documents": docs,
                "top_n": min(top_k, len(hits)),
            }
        ).encode("utf-8")

        req = url_request.Request(
            self.api_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with url_request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        results = data.get("results") or []
        reranked: list[Any] = []
        for item in results[:top_k]:
            idx = int(item["index"])
            rel_score = round(float(item.get("relevance_score", 0.0)), 4)
            hit = hits[idx]
            reranked.append(
                hit.model_copy(
                    update={
                        "score": rel_score,
                        "retrieval_channel": f"{hit.retrieval_channel}->rerank",
                    }
                )
            )
        return reranked
