"""k12_tutor 全局共享上下文「随时问老师」（AskTutorService · 借鉴 DeepTutor 统一伴学工作台）。

核心设计：
1. **共享页面上下文**：自动接收用户当前所在的页面（课节讲义、正在做的题目、错题本或课本划词文本），
   不用重复交代背景；
2. **两层工具增强（Deterministic Tools + LLM）**：
   - 自动抽取提问中的数学算式并用 `math_verifier.safe_eval_math_expr` 确定性验算，杜绝答疑算错数；
   - 自动检索 `data/k12_kb_data/kb_meta.db` 返回可点击回溯的教材/概念卡出处；
   - 自动注入学生 L2 长期画像（`learner_facts`），并在对话中自动沉淀新发现的偏好与薄弱点；
3. **支持随手拍题**：可附带单题图片 `image_data`，走多模态视觉理解直接答疑；
4. **持久会话**：所有问答自动落盘 `tutor_chat_history`，刷新页面不丢失。
"""

from __future__ import annotations

from pathlib import Path
import re
import sqlite3
from typing import Any

from pydantic import BaseModel, Field

from .english_knowledge_map import PrimaryEnglishKnowledgeMap, get_default_english_knowledge_map
from .knowledge_map import PrimaryMathKnowledgeMap, get_default_knowledge_map
from .learner_memory import LearnerFact, LearnerMemoryManager
from .llm import BaseK12LLM, ModelTier
from .math_verifier import safe_eval_math_expr
from .paper_grader import DEFAULT_K12_KB_DIR
from .photo_grader import normalize_image_data_url
from .store import K12StudyStore

_MATH_EXPR_CANDIDATE_RE = re.compile(
    r"(?<![A-Za-z0-9_])((?:\(?\s*\d+(?:\.\d+)?(?:\s*/\s*\d+)?\s*\)?)(?:\s*[+\-*/×÷＋－]\s*\(?\s*\d+(?:\.\d+)?(?:\s*/\s*\d+)?\s*\)?)+)"
)

# 小学生日常口语问法 -> 标准知识图谱 key 语义映射（解决纯 SQLite LIKE 盲查漏召回）
_COLLOQUIAL_MATH_ALIASES: tuple[tuple[tuple[str, ...], str, tuple[str, ...]], ...] = (
    (("篱笆", "围栏", "围一圈", "绕一圈", "边框", "花边", "栅栏"), "18_平面图形与周长", ("周长", "长方形", "正方形")),
    (("一样大", "占地", "铺砖", "铺地砖", "多大", "大小一样", "菜地"), "19_平面图形面积", ("面积", "长方形", "平方")),
    (("切蛋糕", "分西瓜", "越切越小", "越分越小", "平均分", "几分之几"), "07_分数的意义与大小", ("分数", "平均分", "几分之一")),
    (("分母相加", "分母不变", "分数相加", "分数相减", "化简", "约分"), "08_分数加减法", ("分数", "同分母", "约分")),
    (("小数点", "元角分", "小数对齐"), "10_小数的意义与运算", ("小数", "小数点")),
    (("鸡兔", "抬脚", "头和脚", "相遇", "追及", "路程", "速度"), "26_应用题常见数量关系", ("速度", "路程", "鸡兔同笼")),
    (("植树", "棵数", "间隔", "敲钟", "锯木头", "爬楼梯"), "27_搭配与间隔问题", ("植树问题", "间隔")),
    (("钟表", "时针", "分针", "经过多久", "几时几分"), "16_时间与时刻", ("时", "分", "经过时间")),
    (("量角器", "钝角", "锐角", "直角", "垂线", "平行线"), "17_角与线的位置关系", ("角", "垂直", "平行")),
    (("圆周率", "半径", "直径", "圆片", "化圆为方"), "20_圆的周长与面积", ("圆", "半径", "直径")),
    (("展开图", "相对面", "贴包装纸", "刷油漆", "鱼缸"), "21_立体图形与表面积", ("表面积", "展开图", "正方体", "长方体")),
    (("倒水", "装多少水", "排水", "占空间", "圆锥"), "22_体积与容积", ("体积", "容积", "圆柱", "圆锥")),
    (("余数", "除不尽", "平均分给"), "03_乘法和除法", ("除法", "余数")),
    (("括号", "先算乘除", "简便计算", "分配律"), "04_四则运算顺序与运算律", ("四则运算", "运算律")),
    (("未知数", "天平", "解方程"), "13_用字母表示数与方程", ("方程", "未知数")),
)

_COLLOQUIAL_EN_ALIASES: tuple[tuple[tuple[str, ...], str, tuple[str, ...]], ...] = (
    (("什么时候用an", "用a还是an", "元音开头", "冠词"), "en_04_articles_a_an", ("a", "an", "元音")),
    (("加s", "加es", "复数", "不可数"), "en_07_plurals_uncountable", ("复数", "不可数")),
    (("am", "is", "are", "be动词"), "en_06_be_verbs_am_is_are", ("am", "is", "are")),
    (("三单", "第三人称单数", "does", "doesn't"), "en_18_present_simple_3sg", ("三单", "does")),
    (("正在", "ing", "现在进行时"), "en_19_present_continuous", ("ing", "正在")),
    (("打算", "going to", "将来时"), "en_20_future_be_going_to", ("going to", "将来")),
    (("比较级", "er", "than", "更高", "更大"), "en_23_comparatives", ("比较级", "than")),
    (("昨天", "过去式", "ed", "did", "上周末"), "en_24_past_simple", ("过去式", "did")),
    (("有", "there is", "there are"), "en_16_there_be_sentence", ("there is", "there are")),
)


class VerifiedCalculation(BaseModel):
    expr: str
    exact_str: str


class AskTutorReply(BaseModel):
    """全局「随时问老师」结构化回复。"""

    reply_md: str
    session_id: str = "default"
    detected_knowledge_keys: list[str] = Field(default_factory=list)
    verified_calculations: list[VerifiedCalculation] = Field(default_factory=list)
    evidence_docs: list[dict[str, str]] = Field(default_factory=list)
    graph_relations: list[str] = Field(default_factory=list)
    retrieval_mode: str = "hybrid_graph"
    suggested_followups: list[str] = Field(default_factory=list)
    used_facts: list[LearnerFact] = Field(default_factory=list)
    new_facts_captured: list[LearnerFact] = Field(default_factory=list)


class AskTutorService:
    """共享上下文 + 确定性验算工具 + L2 画像记忆的全局伴学答疑引擎。"""

    def __init__(
        self,
        *,
        store: K12StudyStore,
        kb_dir: str | Path = DEFAULT_K12_KB_DIR,
        llm: BaseK12LLM | None = None,
        memory: LearnerMemoryManager | None = None,
        math_km: PrimaryMathKnowledgeMap | None = None,
        english_km: PrimaryEnglishKnowledgeMap | None = None,
    ) -> None:
        self.store = store
        self.kb_dir = Path(kb_dir)
        self.llm = llm
        self.memory = memory or LearnerMemoryManager(store, llm=llm)
        self.math_km = math_km or get_default_knowledge_map()
        self.english_km = english_km or get_default_english_knowledge_map()

    def _detect_topics(self, text: str, subject: str, page_context: dict[str, Any]) -> tuple[list[str], list[str], list[str]]:
        """语义口语别名 + 标准关键词 + 知识图谱邻接边联合定位（返回 topics, expanded_terms, graph_relations）。"""
        found: list[str] = []
        expanded_terms: list[str] = []
        graph_relations: list[str] = []
        ctx_keys = page_context.get("knowledge_keys")
        if isinstance(ctx_keys, list):
            for k in ctx_keys:
                ks = str(k).strip()
                if ks and ks not in found:
                    found.append(ks)

        is_en = "英语" in subject or "english" in subject.lower()
        km: Any = self.english_km if is_en else self.math_km
        low = f"{text} {page_context.get('lesson_title', '')} {page_context.get('selected_text', '')}".lower()

        # 1) 口语化表达语义映射（覆盖不含标准术语的日常问法）
        aliases = _COLLOQUIAL_EN_ALIASES if is_en else _COLLOQUIAL_MATH_ALIASES
        for triggers, mapped_key, canonical_terms in aliases:
            if any(tr.lower() in low for tr in triggers):
                if mapped_key in km.topics and mapped_key not in found:
                    found.append(mapped_key)
                for ct in canonical_terms:
                    if ct not in expanded_terms:
                        expanded_terms.append(ct)

        # 2) 标准知识点名称与关键词匹配
        for k, meta in km.topics.items():
            if k.lower() in low or meta.title.lower() in low or any(kw.lower() in low for kw in meta.keywords):
                if k not in found:
                    found.append(k)
            if len(found) >= 4:
                break

        # 3) 知识图谱关系边扩展（重点提取 contrast 易混对比与 prereq 前置依赖）
        for tk in list(found[:2]):
            if hasattr(km, "get_contrasts"):
                for ck in km.get_contrasts(tk)[:2]:
                    t_src = km.topics[tk].title if tk in km.topics else tk
                    t_dst = km.topics[ck].title if ck in km.topics else ck
                    rel_txt = f"{t_src} ↔ 易混对比：{t_dst}"
                    if rel_txt not in graph_relations:
                        graph_relations.append(rel_txt)
                    # 若口语中出现对比线索（为什么/区别/不一样/不同），把对比主题也纳入检索
                    if any(w in low for w in ("区别", "不同", "不一样", "为什么", "对比")) and ck not in found and len(found) < 4:
                        found.append(ck)
            if hasattr(km, "get_prerequisites"):
                for pk in km.get_prerequisites(tk)[:1]:
                    t_src = km.topics[tk].title if tk in km.topics else tk
                    t_pre = km.topics[pk].title if pk in km.topics else pk
                    rel_txt = f"{t_src} ← 前置基础：{t_pre}"
                    if rel_txt not in graph_relations:
                        graph_relations.append(rel_txt)

        return found[:4], expanded_terms[:8], graph_relations[:4]

    def _verify_inline_math(self, text: str) -> list[VerifiedCalculation]:
        out: list[VerifiedCalculation] = []
        seen: set[str] = set()
        for m in _MATH_EXPR_CANDIDATE_RE.finditer(text or ""):
            raw_expr = m.group(1).strip()
            norm = raw_expr.replace("×", "*").replace("÷", "/").replace("＋", "+").replace("－", "-")
            if norm in seen:
                continue
            seen.add(norm)
            ev = safe_eval_math_expr(norm)
            if ev.ok and ev.exact_str:
                out.append(VerifiedCalculation(expr=raw_expr, exact_str=ev.exact_str))
            if len(out) >= 4:
                break
        return out

    def _search_kb_evidence(
        self,
        query: str,
        topics: list[str],
        subject: str,
        expanded_terms: list[str] | None = None,
    ) -> list[dict[str, str]]:
        """混合检索：口语语义扩展词 + 知识图谱锚点词 + 概念卡/课本加权重排（替代简单单次 SQLite LIKE）。"""
        db_path = self.kb_dir / "kb_meta.db"
        if not db_path.exists():
            return []

        is_en = "英语" in subject or "english" in subject.lower()
        km: Any = self.english_km if is_en else self.math_km
        weighted_terms: list[tuple[str, float]] = []
        seen_terms: set[str] = set()

        def _add_term(t: str, w: float) -> None:
            clean = (t or "").strip()
            if len(clean) >= 2 and clean.lower() not in seen_terms:
                seen_terms.add(clean.lower())
                weighted_terms.append((clean, w))

        for t in topics[:3]:
            clean = re.sub(r"^(?:\d+|en_\d+)_", "", t)
            _add_term(clean, 3.5)
            meta = km.topics.get(t)
            if meta is not None:
                _add_term(meta.title, 3.2)
                for kw in meta.keywords[:3]:
                    _add_term(kw, 2.0)
        for et in expanded_terms or []:
            _add_term(et, 2.5)
        for token in re.findall(r"[\u4e00-\u9fff]{2,6}|[A-Za-z]{3,16}", query or ""):
            if token not in ("为什么", "怎么算", "告诉我", "老师", "请问", "一下", "什么", "哪里"):
                _add_term(token, 1.4)

        if not weighted_terms:
            return []

        concept_kb = "k12_primary_english_concepts" if is_en else "k12_primary_math_concepts"
        textbook_kb = "k12_primary_english_pep" if is_en else "k12_primary_math_renjiao"

        candidates: dict[str, tuple[float, dict[str, str]]] = {}
        try:
            conn = sqlite3.connect(str(db_path), timeout=5.0)
            conn.row_factory = sqlite3.Row
            try:
                for term, weight in weighted_terms[:8]:
                    rows = conn.execute(
                        """
                        SELECT doc_id, kb_id, breadcrumbs, content
                        FROM kb_documents
                        WHERE kb_id IN (?, ?) AND (breadcrumbs LIKE ? OR content LIKE ?)
                        LIMIT 6
                        """,
                        (concept_kb, textbook_kb, f"%{term}%", f"%{term}%"),
                    ).fetchall()
                    for r in rows:
                        did = str(r["doc_id"])
                        kb_id = str(r["kb_id"])
                        bc = str(r["breadcrumbs"] or "")
                        content = str(r["content"] or "")
                        # 计算加权相关度：标题/路径命中 > 正文命中，概念卡轻微加权防纯习题噪音
                        score = weight * (1.8 if term.lower() in bc.lower() else 1.0)
                        if kb_id == concept_kb:
                            score += 1.2
                        prev = candidates.get(did)
                        if prev is not None:
                            candidates[did] = (prev[0] + score, prev[1])
                        else:
                            snippet = content.replace("\n", " ").strip()[:180]
                            candidates[did] = (
                                score,
                                {
                                    "doc_id": did,
                                    "kb_id": kb_id,
                                    "path": bc[:120],
                                    "snippet": snippet,
                                },
                            )
            finally:
                conn.close()
        except Exception:
            return [v[1] for v in sorted(candidates.values(), key=lambda x: -x[0])[:3]]

        ranked = sorted(candidates.values(), key=lambda x: -x[0])
        return [item[1] for item in ranked[:3]]

    def ask(
        self,
        *,
        student_id: str,
        question: str,
        subject: str = "数学",
        grade: str = "三年级",
        semester: str = "上册",
        session_id: str = "default",
        page_context: dict[str, Any] | None = None,
        image_data: str | bytes = "",
        mime_type: str = "image/jpeg",
    ) -> AskTutorReply:
        """发起一次带共享上下文、L2 记忆、确定性算式核验与教材出处的伴学问答。"""
        ctx = dict(page_context or {})
        q_clean = (question or "").strip()
        if not q_clean and not image_data:
            raise ValueError("请输入你的问题或上传题目图片")

        # 1) 捕获对话中的长期画像线索 + 读取现有活跃 L2 记忆
        new_facts = self.memory.distill_from_chat_message(student_id, q_clean)
        used_facts = self.memory.list_facts(student_id, limit=6, active_only=True)
        memory_block = self.memory.build_memory_prompt_block(student_id, max_items=6)

        # 2) 确定性工具：口语语义知识点定位 + 知识图谱关系边 + SymPy 验算 + 混合重排教材检索
        topics, expanded_terms, graph_relations = self._detect_topics(q_clean, subject, ctx)
        verified = self._verify_inline_math(q_clean) if "英语" not in subject else []
        evidence = self._search_kb_evidence(q_clean, topics, subject, expanded_terms=expanded_terms)

        # 3) 记录用户消息并取最近历史
        history = self.store.list_chat_messages(student_id, session_id=session_id, limit=8)
        self.store.append_chat_message(
            student_id,
            role="user",
            content=q_clean or "（上传了一张题目图片请老师讲解）",
            session_id=session_id,
            page_context=ctx,
        )

        # 4) 生成回复（LLM 优先，离线确定性兜底）
        reply_md = ""
        if self.llm is not None:
            ctx_lines = [
                f"当前学科：{subject}（{grade}{semester}）",
            ]
            if ctx.get("route"):
                ctx_lines.append(f"当前页面：{ctx['route']}")
            if ctx.get("lesson_title"):
                ctx_lines.append(f"当前正在学习的课节：{ctx['lesson_title']}")
            if ctx.get("selected_text"):
                ctx_lines.append(f"学生划选/聚焦的内容：{str(ctx['selected_text'])[:300]}")
            if verified:
                ctx_lines.append(
                    "【Python SymPy 确定性验算结果（必须严格遵守，不可算错）】："
                    + "；".join(f"{v.expr} = {v.exact_str}" for v in verified)
                )
            if evidence:
                ctx_lines.append(
                    "【人教版教材参考片段】：\n"
                    + "\n".join(f"- {e['snippet']}" for e in evidence[:2])
                )
            if graph_relations:
                ctx_lines.append("【知识图谱关联边】：" + "；".join(graph_relations))

            sys_prompt = (
                "你是温柔、善于启发式教学的 K12 智能辅导老师（猫头鹰博士）。\n"
                "回答原则：\n"
                "1. 严格遵守当前年级学段大纲，绝不超纲使用高年级方程或术语；\n"
                "2. 用简明分步 + 生活小类比解释，让小学生 30 秒听懂；\n"
                "3. 若提供 Python SymPy 验算结果，最终数值必须与之一致；\n"
                "4. 结尾留 1 句暖心小追问检查孩子是否真懂。\n\n"
                + (memory_block + "\n\n" if memory_block else "")
                + "\n".join(ctx_lines)
            )
            messages: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}]
            for h in history[-6:]:
                messages.append({"role": h["role"], "content": h["content"]})

            data_url = normalize_image_data_url(image_data, mime_type=mime_type) if image_data else ""
            if data_url:
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": q_clean or "请一步步给我讲讲图片里这道题怎么做。"},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ],
                    }
                )
            else:
                messages.append({"role": "user", "content": q_clean})

            try:
                resp = self.llm.complete(
                    messages,
                    tier=ModelTier.STRONG if data_url else ModelTier.FAST,
                    temperature=0.3,
                    max_tokens=1024,
                )
                reply_md = resp.content.strip()
            except Exception:
                reply_md = ""

        if not reply_md:
            # 0 API 费用离线确定性老师回复
            parts: list[str] = ["🦉 **猫头鹰老师来帮你拆解啦！**"]
            if ctx.get("lesson_title"):
                parts.append(f"> 当前结合课节：**{ctx['lesson_title']}**（{grade}{semester}·{subject}）")
            if verified:
                calc_lines = "\n".join(f"- `{v.expr}` = **`{v.exact_str}`**（Python 精确验算）" for v in verified)
                parts.append(f"### 1. 先核对精确计算结果\n{calc_lines}")
            if topics:
                km = self.english_km if "英语" in subject else self.math_km
                topic_names = [km.topics[t].title for t in topics if t in km.topics]
                if topic_names:
                    parts.append(f"### 2. 锚定核心知识点\n这道问题对应：**{'、'.join(topic_names)}**。")
            if used_facts:
                pref_notes = [f.fact_value for f in used_facts[:2]]
                parts.append(f"### 3. 结合你的学习小档案提醒\n- " + "\n- ".join(pref_notes))
            if evidence:
                parts.append(f"### 4. 课本原话参考\n> {evidence[0]['snippet']}")
            if image_data:
                parts.append("📸 已收到你的题目图片（当前离线模式未调用视觉大模型，开启 `--use-llm` 后可直接识图讲解）。")
            parts.append("💡 **小考官追问**：试着用你自己的话复述一遍第一步应该先找哪两个条件？")
            reply_md = "\n\n".join(parts)

        # 5) 持久化助手回复
        self.store.append_chat_message(
            student_id,
            role="assistant",
            content=reply_md,
            session_id=session_id,
            page_context=ctx,
            evidence=evidence,
        )

        # 6) 生成上下文相关快捷追问建议
        if "英语" in subject:
            followups = [
                "帮我把这句话用自然拼读拆开读",
                "再举一个生活里常用的相似例句",
                "出 1 道极简小练习考考我",
            ]
        else:
            followups = [
                "用画图或生活例子再讲一遍为什么？",
                "这道题最容易踩的坑是什么？",
                "给我出 1 道同类型变式题试手！",
            ]

        return AskTutorReply(
            reply_md=reply_md,
            session_id=session_id,
            detected_knowledge_keys=topics,
            verified_calculations=verified,
            evidence_docs=evidence,
            graph_relations=graph_relations,
            retrieval_mode="hybrid_graph",
            suggested_followups=followups,
            used_facts=used_facts,
            new_facts_captured=new_facts,
        )
