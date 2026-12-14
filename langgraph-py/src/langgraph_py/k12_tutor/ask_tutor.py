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

    def _detect_topics(self, text: str, subject: str, page_context: dict[str, Any]) -> list[str]:
        found: list[str] = []
        ctx_keys = page_context.get("knowledge_keys")
        if isinstance(ctx_keys, list):
            for k in ctx_keys:
                ks = str(k).strip()
                if ks and ks not in found:
                    found.append(ks)

        km = self.english_km if ("英语" in subject or "english" in subject.lower()) else self.math_km
        low = f"{text} {page_context.get('lesson_title', '')} {page_context.get('selected_text', '')}".lower()
        for k, meta in km.topics.items():
            if k.lower() in low or meta.title.lower() in low or any(kw.lower() in low for kw in meta.keywords):
                if k not in found:
                    found.append(k)
            if len(found) >= 3:
                break
        return found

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

    def _search_kb_evidence(self, query: str, topics: list[str], subject: str) -> list[dict[str, str]]:
        db_path = self.kb_dir / "kb_meta.db"
        if not db_path.exists():
            return []
        keywords: list[str] = []
        for t in topics[:2]:
            clean = re.sub(r"^(?:\d+|en_\d+)_", "", t)
            if clean:
                keywords.append(clean)
        for token in re.findall(r"[\u4e00-\u9fff]{2,6}|[A-Za-z]{3,16}", query or ""):
            if token not in keywords:
                keywords.append(token)
            if len(keywords) >= 4:
                break
        if not keywords:
            return []

        kb_filter = (
            ("k12_primary_english_pep", "k12_primary_english_concepts")
            if ("英语" in subject or "english" in subject.lower())
            else ("k12_primary_math_concepts", "k12_primary_math_renjiao")
        )
        results: list[dict[str, str]] = []
        try:
            conn = sqlite3.connect(str(db_path), timeout=5.0)
            conn.row_factory = sqlite3.Row
            try:
                for kw in keywords[:3]:
                    rows = conn.execute(
                        """
                        SELECT doc_id, kb_id, breadcrumbs, content
                        FROM kb_documents
                        WHERE kb_id IN (?, ?) AND (breadcrumbs LIKE ? OR content LIKE ?)
                        LIMIT 2
                        """,
                        (kb_filter[0], kb_filter[1], f"%{kw}%", f"%{kw}%"),
                    ).fetchall()
                    for r in rows:
                        did = str(r["doc_id"])
                        if any(x["doc_id"] == did for x in results):
                            continue
                        bc_raw = str(r["breadcrumbs"] or "")
                        snippet = str(r["content"] or "").replace("\n", " ").strip()[:160]
                        results.append(
                            {
                                "doc_id": did,
                                "kb_id": str(r["kb_id"]),
                                "path": bc_raw[:120],
                                "snippet": snippet,
                            }
                        )
                        if len(results) >= 3:
                            return results
            finally:
                conn.close()
        except Exception:
            return results
        return results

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

        # 1) 捕获对话中的长期画像线索 + 读取现有 L2 记忆
        new_facts = self.memory.distill_from_chat_message(student_id, q_clean)
        used_facts = self.memory.list_facts(student_id, limit=6)
        memory_block = self.memory.build_memory_prompt_block(student_id, max_items=6)

        # 2) 确定性工具：知识点定位 + SymPy 验算 + 教材检索
        topics = self._detect_topics(q_clean, subject, ctx)
        verified = self._verify_inline_math(q_clean) if "英语" not in subject else []
        evidence = self._search_kb_evidence(q_clean, topics, subject)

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
            suggested_followups=followups,
            used_facts=used_facts,
            new_facts_captured=new_facts,
        )
