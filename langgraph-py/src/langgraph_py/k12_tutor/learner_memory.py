"""k12_tutor L2 长期学习画像记忆引擎（借鉴 DeepTutor 多层记忆架构）。

核心职责：
1. L1 交互轨迹（成绩单、错题本、对话）→ L2 长期认知画像事实（`learner_facts`）：
   - `error_pattern`：高频习惯漏洞（如“常忘约分”“易漏写单位”“分数相加误把分母相加”“读题漏关键词”）
   - `preference`：生活类比兴趣偏好（如“喜欢用乐高/恐龙/篮球/烘焙举例”）
   - `weakness` / `strength`：跨天稳定的薄弱/优势主题
   - `hint_style`：孩子最容易听懂的引导方式（画图优先 / 举生活例子 / 分步拆解）
2. 零 API 费用离线确定性提炼 + 可选 `ModelTier.FAST` LLM 润色；
3. 提供 `build_memory_prompt_block(student_id)`，供讲课、出题、全局答疑与费曼课堂注入个性化上下文。
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
import re
from typing import Any

from pydantic import BaseModel, Field

from .llm import BaseK12LLM, ModelTier
from .schemas import ExamGradingReport, K12MistakeType
from .store import K12StudyStore


CATEGORY_LABELS: dict[str, str] = {
    "error_pattern": "高频易错习惯",
    "preference": "兴趣与类比偏好",
    "weakness": "重点补弱主题",
    "strength": "已掌握优势项",
    "hint_style": "有效提示风格",
}

_MISTAKE_PATTERN_TEXT: dict[K12MistakeType, tuple[str, str]] = {
    K12MistakeType.FORMAT_INCOMPLETE: (
        "format_unit_simplify",
        "答题规范容易扣分（常见：分数未约分、漏写单位、漏写答句或英语漏大小写标点），交卷前需强制检查最后一步",
    ),
    K12MistakeType.CONCEPT_GAP: (
        "concept_foundation",
        "部分核心概念原理尚未彻底吃透（易出现公式混用或分母相加等原理误区），讲解时宜先用生活图示建立直觉",
    ),
    K12MistakeType.CARELESS_CALCULATION: (
        "computation_careless",
        "计算步骤偶发进退位或口算粗心，适合练习“草稿纸对齐验算 + 逆运算反查”习惯",
    ),
    K12MistakeType.MISREAD_CONDITION: (
        "misread_keywords",
        "审题容易漏掉关键限定词（如“一共/还剩/平均分/半径与直径”），建议做题前先圈出条件与单位",
    ),
    K12MistakeType.PREREQUISITE_WEAK: (
        "prereq_foundation",
        "前置基础环节还不够扎实，攻克当前专题前宜先花 3 分钟巩固前置小测",
    ),
    K12MistakeType.STRATEGY_STUCK: (
        "confidence_scaffolding",
        "遇到陌生多步题容易思路卡壳，适合用线段图/分步小问先搭脚手架再独立作答",
    ),
}

_INTEREST_KEYWORDS: dict[str, str] = {
    "乐高": "喜欢乐高积木，讲分数、几何拼接与倍比时可优先用积木块类比",
    "积木": "喜欢积木拼搭，空间几何与等分问题可用积木类比",
    "恐龙": "喜欢恐龙，应用题与英语情景可优先融入恐龙探险主题",
    "篮球": "喜欢篮球运动，时间计算、比分统计和路程问题可用篮球赛类比",
    "足球": "喜欢足球运动，周长面积与分数统计可用足球场类比",
    "烘焙": "喜欢蛋糕/烘焙，分数切分与重量单位换算可用分蛋糕、称面粉类比",
    "蛋糕": "喜欢蛋糕美食，分数与平均分可用切蛋糕场景类比",
    "西瓜": "对分西瓜生活场景接受度高，适合用来解释同分母分数加减",
    "奥特曼": "喜欢奥特曼/英雄打怪故事，可用闯关打怪形式激励解题",
    "太空": "喜欢宇宙太空，大数认识与速度时间可用星球航行类比",
    "画画": "偏视觉学习，优先展示动态图解和涂色实验而非长段文字",
    "小动物": "喜欢小动物，可用动物园/宠物喂养场景编排例题与英语对话",
}


class LearnerFact(BaseModel):
    """单条 L2 学生认知画像记忆。"""

    fact_id: str = ""
    student_id: str
    category: str = "preference"
    fact_key: str
    fact_value: str
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    source: str = "auto"
    updated_at: str = ""


class _ExtractedFactItem(BaseModel):
    category: str
    fact_key: str
    fact_value: str
    confidence: float = 0.85


class _ExtractedFactsPayload(BaseModel):
    facts: list[_ExtractedFactItem] = Field(default_factory=list)


ACTIVE_MEMORY_MIN_CONFIDENCE: float = 0.45

_FACT_CHECKLIST_TIPS: dict[str, str] = {
    "fraction_simplify_check": "算完分数立刻检查：分子分母能不能继续约分成最简分数",
    "fraction_denom_trap": "同分母分数加减牢记：分母（每份大小）绝对不变，只算分子",
    "unit_reminder": "应用题与图形题写完数字，立刻补上长度/面积/重量等单位和答句",
    "perimeter_half_loop": "求长方形周长先算长+宽再整体 ×2，千万别只算半圈",
    "triangle_div2": "三角形和梯形面积算完底×高，最后一步一定记得 ÷ 2",
    "english_article_an": "名词前填 a/an 先小声读一遍，元音音素开头必须用 an",
    "english_capital_punct": "英文写完三查：句首大写、专有名词和 I 大写、句尾标点不漏",
    "format_unit_simplify": "交卷前 10 秒三查：约分、单位、完整答句（英语查大小写与标点）",
    "misread_keywords": "动笔前先圈出题目里的“一共/还剩/平均分/半径与直径”等关键词",
    "computation_careless": "草稿纸对齐数位，算完用逆运算反查一次消灭粗心丢分",
}


class LearnerMemoryManager:
    """L2 学习者长期画像管理器（支持确定性离线提炼 + 正向练习衰减消退 + 可选 LLM 精细归纳）。"""

    def __init__(
        self,
        store: K12StudyStore,
        *,
        llm: BaseK12LLM | None = None,
    ) -> None:
        self.store = store
        self.llm = llm

    @staticmethod
    def _to_fact(raw: dict[str, Any]) -> LearnerFact:
        return LearnerFact(
            fact_id=str(raw.get("fact_id", "")),
            student_id=str(raw.get("student_id", "")),
            category=str(raw.get("category", "preference")),
            fact_key=str(raw.get("fact_key", "")),
            fact_value=str(raw.get("fact_value", "")),
            confidence=float(raw.get("confidence", 0.85)),
            source=str(raw.get("source", "auto")),
            updated_at=str(raw.get("updated_at", "")),
        )

    def list_facts(
        self,
        student_id: str,
        *,
        category: str | None = None,
        limit: int = 20,
        active_only: bool = False,
        min_confidence: float = ACTIVE_MEMORY_MIN_CONFIDENCE,
    ) -> list[LearnerFact]:
        rows = self.store.list_learner_facts(student_id, category=category, limit=max(limit, 40) if active_only else limit)
        facts = [self._to_fact(r) for r in rows]
        if active_only:
            facts = [f for f in facts if f.confidence >= min_confidence][:limit]
        return facts

    def decay_error_fact(
        self,
        student_id: str,
        fact_key: str,
        *,
        delta: float = 0.24,
        retire_below: float = 0.35,
        now: datetime | None = None,
    ) -> LearnerFact | None:
        """正向做对后降低对应 `error_pattern` 的置信度；低于阈值即自动归档消退（不再反复唠叨）。"""
        facts = self.list_facts(student_id, category="error_pattern", limit=40)
        target = next((f for f in facts if f.fact_key == fact_key), None)
        if target is None:
            return None
        new_conf = round(max(0.0, target.confidence - abs(delta)), 3)
        if new_conf < retire_below:
            self.store.delete_learner_fact(student_id, target.fact_id)
            return target.model_copy(update={"confidence": new_conf, "source": "retired_mastered"})
        return self.upsert_fact(
            student_id,
            category="error_pattern",
            fact_key=target.fact_key,
            fact_value=target.fact_value,
            confidence=new_conf,
            source="decay_positive",
            now=now,
        )

    def record_positive_practice(
        self,
        student_id: str,
        *,
        knowledge_key: str = "",
        mistake_type: K12MistakeType | None = None,
        had_unit: bool = False,
        simplified_ok: bool = False,
        now: datetime | None = None,
    ) -> list[LearnerFact]:
        """学生在某考点/题型独立做对或变式通关后，自动衰减对应易错习惯（L1→L2 演化闭环）。"""
        keys_to_decay: list[str] = []
        if mistake_type is not None and mistake_type in _MISTAKE_PATTERN_TEXT:
            keys_to_decay.append(_MISTAKE_PATTERN_TEXT[mistake_type][0])
        if simplified_ok or "08_分数" in knowledge_key or "07_分数" in knowledge_key:
            keys_to_decay.extend(["fraction_simplify_check", "fraction_denom_trap"])
        if had_unit or "18_平面图形与周长" in knowledge_key or "19_平面图形面积" in knowledge_key:
            keys_to_decay.append("unit_reminder")
        if "18_平面图形与周长" in knowledge_key:
            keys_to_decay.append("perimeter_half_loop")
        if "19_平面图形面积" in knowledge_key:
            keys_to_decay.append("triangle_div2")
        if knowledge_key.startswith("en_"):
            keys_to_decay.extend(["english_article_an", "english_capital_punct"])

        updated: list[LearnerFact] = []
        for fkey in dict.fromkeys(keys_to_decay):
            res = self.decay_error_fact(student_id, fkey, now=now)
            if res is not None:
                updated.append(res)
        return updated

    def get_personalization_hints(self, student_id: str) -> dict[str, Any]:
        """提炼结构化个性化参数，供离线/在线出题、错题引导与学习规划直接消费。"""
        active = self.list_facts(student_id, limit=20, active_only=True)
        interests: list[str] = []
        active_traps: list[str] = []
        checklist: list[str] = []
        hint_styles: list[str] = []

        for f in active:
            if f.category == "preference":
                kw = f.fact_key.replace("interest_", "") if f.fact_key.startswith("interest_") else f.fact_value[:16]
                if kw and kw not in interests:
                    interests.append(kw)
            elif f.category == "error_pattern":
                active_traps.append(f.fact_key)
                tip = _FACT_CHECKLIST_TIPS.get(f.fact_key) or f.fact_value[:60]
                if tip not in checklist:
                    checklist.append(tip)
            elif f.category == "hint_style":
                hint_styles.append(f.fact_value)

        return {
            "interests": interests[:4],
            "active_traps": active_traps[:5],
            "pre_submit_checklist": checklist[:4],
            "hint_styles": hint_styles[:3],
            "active_facts": active[:8],
        }

    def upsert_fact(
        self,
        student_id: str,
        *,
        category: str,
        fact_key: str,
        fact_value: str,
        confidence: float = 0.9,
        source: str = "manual",
        now: datetime | None = None,
    ) -> LearnerFact:
        raw = self.store.upsert_learner_fact(
            student_id,
            category=category,
            fact_key=fact_key,
            fact_value=fact_value,
            confidence=confidence,
            source=source,
            now=now,
        )
        return self._to_fact(raw)

    def delete_fact(self, student_id: str, fact_id: str) -> bool:
        return self.store.delete_learner_fact(student_id, fact_id)

    def distill_from_grading_report(
        self,
        report: ExamGradingReport,
        *,
        now: datetime | None = None,
    ) -> list[LearnerFact]:
        """从一份已批改试卷报告中确定性提炼 L2 认知画像事实（0 API 费用），自动写入 `learner_facts`。"""
        student_id = report.student_id
        written: list[LearnerFact] = []

        # 1) 错因习惯归纳
        mistake_counter: Counter[K12MistakeType] = Counter()
        specific_signals: list[str] = []
        for qr in report.question_results:
            for mt in qr.mistake_types:
                mistake_counter[mt] += 1
            step_txt = " ".join(s.comment for s in qr.step_evaluations)
            fb = f"{qr.kid_friendly_feedback} {qr.rewrite_demo} {step_txt}"
            if "未约分" in fb or "最简分数" in fb:
                specific_signals.append("unsimplified_fraction")
            if "漏写单位" in fb or "忘记写单位" in fb or ("单位" in fb and not qr.is_full_score):
                specific_signals.append("missing_unit")
            if any(k in fb for k in ("分母相加", "分母也相加", "把分母也加起来", "分母加起来")):
                specific_signals.append("denominator_addition")
            if any(k in fb for k in ("忘乘2", "忘记乘2", "只算了半圈", "只算半圈")) and not qr.is_full_score:
                specific_signals.append("perimeter_half_loop")
            if any(k in fb for k in ("忘除以2", "忘记除以2", "漏除以2")) and not qr.is_full_score:
                specific_signals.append("triangle_div2")
            if ("元音" in fb or "用 an" in fb or "`an`" in fb) and not qr.is_full_score:
                specific_signals.append("english_article_an")
            if ("大写" in fb or "标点" in fb) and not qr.is_full_score and ("英语" in report.subject or "english" in report.subject.lower()):
                specific_signals.append("english_capital_punct")
            if qr.is_full_score:
                for kk in qr.knowledge_keys[:2]:
                    self.record_positive_practice(
                        student_id,
                        knowledge_key=kk,
                        had_unit=any(u in (qr.student_answer or "") for u in ("厘米", "米", "分米", "平方", "克", "千克")),
                        simplified_ok="/" in (qr.student_answer or ""),
                        now=now,
                    )

        for mt, cnt in mistake_counter.most_common(2):
            if mt in _MISTAKE_PATTERN_TEXT:
                fkey, fval = _MISTAKE_PATTERN_TEXT[mt]
                conf = min(0.98, 0.72 + 0.1 * cnt)
                written.append(
                    self.upsert_fact(
                        student_id,
                        category="error_pattern",
                        fact_key=fkey,
                        fact_value=fval,
                        confidence=conf,
                        source="grading_auto",
                        now=now,
                    )
                )

        if "unsimplified_fraction" in specific_signals:
            written.append(
                self.upsert_fact(
                    student_id,
                    category="error_pattern",
                    fact_key="fraction_simplify_check",
                    fact_value="分数计算结果常忘记约分成最简分数（如把 1/2 写成 4/8），讲解与提示末尾需提醒“再看能不能约分”",
                    confidence=0.92,
                    source="grading_auto",
                    now=now,
                )
            )
        if "denominator_addition" in specific_signals:
            written.append(
                self.upsert_fact(
                    student_id,
                    category="error_pattern",
                    fact_key="fraction_denom_trap",
                    fact_value="同分母分数加减易把分子分母一起相加（如 1/8+3/8=4/16），需反复用切西瓜图示强调“分母不变”",
                    confidence=0.95,
                    source="grading_auto",
                    now=now,
                )
            )
        if "missing_unit" in specific_signals:
            written.append(
                self.upsert_fact(
                    student_id,
                    category="error_pattern",
                    fact_key="unit_reminder",
                    fact_value="周长/面积/应用题结尾常漏写单位名称，批改与提示时重点强调“数字后面跟单位”",
                    confidence=0.9,
                    source="grading_auto",
                    now=now,
                )
            )
        if "perimeter_half_loop" in specific_signals:
            written.append(
                self.upsert_fact(
                    student_id,
                    category="error_pattern",
                    fact_key="perimeter_half_loop",
                    fact_value="求长方形周长容易只加一条长和宽忘记乘 2，讲解与出题时重点提醒绕满一整圈",
                    confidence=0.9,
                    source="grading_auto",
                    now=now,
                )
            )
        if "triangle_div2" in specific_signals:
            written.append(
                self.upsert_fact(
                    student_id,
                    category="error_pattern",
                    fact_key="triangle_div2",
                    fact_value="求三角形/梯形面积容易忘记最后除以 2，宜用双拼转化图示强化记忆",
                    confidence=0.9,
                    source="grading_auto",
                    now=now,
                )
            )
        if "english_article_an" in specific_signals:
            written.append(
                self.upsert_fact(
                    student_id,
                    category="error_pattern",
                    fact_key="english_article_an",
                    fact_value="元音音素开头单词前易误用 a 而不是 an（如 an apple/egg），出题与提示宜针对性强化",
                    confidence=0.88,
                    source="grading_auto",
                    now=now,
                )
            )
        if "english_capital_punct" in specific_signals:
            written.append(
                self.upsert_fact(
                    student_id,
                    category="error_pattern",
                    fact_key="english_capital_punct",
                    fact_value="英文造句与连词成句易漏句首大写或句尾标点，交卷前需提醒规范三查",
                    confidence=0.88,
                    source="grading_auto",
                    now=now,
                )
            )

        # 2) 从最新掌握度提炼优势与薄弱主题
        mastery_list = self.store.get_student_mastery(student_id)
        weak = [m for m in mastery_list if m.mastery_score < 0.7][:3]
        strong = [m for m in reversed(mastery_list) if m.mastery_score >= 0.85][:3]
        if weak:
            weak_desc = "、".join(f"{m.knowledge_key}({round(m.mastery_score * 100)}%)" for m in weak)
            written.append(
                self.upsert_fact(
                    student_id,
                    category="weakness",
                    fact_key="top_weak_topics",
                    fact_value=f"当前最需要优先巩固的薄弱点：{weak_desc}",
                    confidence=0.9,
                    source="mastery_auto",
                    now=now,
                )
            )
        if strong:
            strong_desc = "、".join(f"{m.knowledge_key}({round(m.mastery_score * 100)}%)" for m in strong)
            written.append(
                self.upsert_fact(
                    student_id,
                    category="strength",
                    fact_key="top_strong_topics",
                    fact_value=f"已熟练掌握的优势主题：{strong_desc}（可用于新知识类比迁移）",
                    confidence=0.88,
                    source="mastery_auto",
                    now=now,
                )
            )

        return written

    def distill_from_chat_message(
        self,
        student_id: str,
        user_text: str,
        *,
        now: datetime | None = None,
    ) -> list[LearnerFact]:
        """从学生/家长自由提问中自动捕捉兴趣偏好或学习习惯（如“我喜欢乐高”“画图我更容易懂”）。"""
        text = (user_text or "").strip()
        if not text:
            return []
        written: list[LearnerFact] = []

        # 1) 确定性兴趣/风格关键词捕获
        for kw, desc in _INTEREST_KEYWORDS.items():
            if kw in text:
                written.append(
                    self.upsert_fact(
                        student_id,
                        category="preference",
                        fact_key=f"interest_{kw}",
                        fact_value=desc,
                        confidence=0.9,
                        source="chat_auto",
                        now=now,
                    )
                )

        if any(k in text for k in ("画图", "图示", "动画", "可视化", "看不懂文字")):
            written.append(
                self.upsert_fact(
                    student_id,
                    category="hint_style",
                    fact_key="prefer_visual",
                    fact_value="学生偏爱视觉图示与动手实验讲解，解释抽象概念时优先给图解或生活画面",
                    confidence=0.88,
                    source="chat_auto",
                    now=now,
                )
            )
        if re.search(r"(?:一步一步|慢一点|别太快|拆开讲)", text):
            written.append(
                self.upsert_fact(
                    student_id,
                    category="hint_style",
                    fact_key="prefer_step_by_step",
                    fact_value="希望放慢节奏、每步只讲 1 个小点并用简单生活例子过渡",
                    confidence=0.88,
                    source="chat_auto",
                    now=now,
                )
            )

        # 2) 可选 LLM 精细捕捉显式偏好表达
        if self.llm is not None and not written and any(
            k in text for k in ("我喜欢", "孩子喜欢", "平时容易", "总是忘", "最怕", "比较擅长")
        ):
            res = self.llm.complete_structured(
                [
                    {
                        "role": "system",
                        "content": (
                            "从下面这条 K12 学生或家长的话中提取最多 2 条可长期复用的学习者画像事实，"
                            "输出 JSON `{\"facts\": [{\"category\": \"preference|error_pattern|hint_style|strength|weakness\", "
                            "\"fact_key\": \"英文简短key\", \"fact_value\": \"中文简明描述\", \"confidence\": 0.85}]}`。"
                            "若没有明显长期画像信息，返回空列表。"
                        ),
                    },
                    {"role": "user", "content": text},
                ],
                _ExtractedFactsPayload,
                tier=ModelTier.FAST,
                max_retries=1,
                temperature=0.0,
            )
            if res.ok and res.parsed is not None:
                for item in res.parsed.facts[:2]:
                    if item.fact_key.strip() and item.fact_value.strip():
                        written.append(
                            self.upsert_fact(
                                student_id,
                                category=item.category if item.category in CATEGORY_LABELS else "preference",
                                fact_key=item.fact_key.strip()[:48],
                                fact_value=item.fact_value.strip()[:200],
                                confidence=item.confidence,
                                source="chat_llm",
                                now=now,
                            )
                        )
        return written

    def build_memory_prompt_block(self, student_id: str, *, max_items: int = 6) -> str:
        """生成可直接拼接进 System Prompt 的简洁 L2 学习者画像块（自动过滤已克服消退的低置信度旧习惯）。"""
        facts = self.list_facts(student_id, limit=max_items, active_only=True)
        if not facts:
            return ""
        lines = ["【该学生的长期学习画像（L2 Memory，请在讲解、出题与提示中自然贴合）】"]
        for f in facts:
            cat_cn = CATEGORY_LABELS.get(f.category, f.category)
            lines.append(f"- [{cat_cn}] {f.fact_value}")
        return "\n".join(lines)
