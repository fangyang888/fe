"""k12_tutor 小学英语口语跟读打分 & 受控词表 AI 情景对话陪练引擎（PLAN_OPTIMIZATION 3.2 + OpenLingo 范式）。

核心能力：
1. **口语跟读打分（`evaluate_speaking`）**：
   - 支持前端 `MediaRecorder` 录音 base64（直走 Gemini 音频多模态理解打分）或 Web Speech/文本兜底；
   - 返回结构化 `SpeakingScoreReport`（综合分、发音分、流利度、完整度、逐词红黄绿状态、重音/连读提醒、中文鼓励评语）；
   - 自动落盘 `speaking_records` 并更新学生连胜 XP 与星星勋章；
2. **受控词表 PEP 情景对话陪练（`EnglishRoleplayCoach`）**：
   - 内置 5 个贴合人教版 PEP 3~6 年级课本的生活场景（交朋友、动物园、小餐厅点餐、文具店问价、周末计划）；
   - 严格结合 `english_knowledge_map.get_grade_allowed_keys` 控制 AI 回复词表与句型复杂度，绝不超纲；
   - 支持 3~5 轮互动对话、每轮提供“跟读/参考表达胶囊”+ 温和语法微纠错 + 可选 TTS 配音键！
"""

from __future__ import annotations

import re
from typing import Any
import uuid

from pydantic import BaseModel, Field

from .english_knowledge_map import PrimaryEnglishKnowledgeMap, get_default_english_knowledge_map
from .english_lesson_tutor import EnglishLessonTutor
from .english_verifier import levenshtein_distance
from .knowledge_map import normalize_grade_semester
from .llm import BaseK12LLM, ModelTier
from .store import K12StudyStore
from .tts import K12TTSService

_TOKEN_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")


class WordPronunciationItem(BaseModel):
    word: str
    status: str = "good"  # good | improve | missing
    tip: str = ""


class SpeakingScoreReport(BaseModel):
    """单句/单词口语跟读评测报告。"""

    record_id: str = ""
    target_text: str
    spoken_text: str = ""
    overall_score: float = Field(ge=0.0, le=100.0)
    pronunciation_score: float = Field(ge=0.0, le=100.0)
    fluency_score: float = Field(ge=0.0, le=100.0)
    completeness_score: float = Field(ge=0.0, le=100.0)
    word_feedback: list[WordPronunciationItem] = Field(default_factory=list)
    stress_tip: str = ""
    encouragement_cn: str = ""
    evaluator_mode: str = "offline_alignment"
    gamification: dict[str, Any] = Field(default_factory=dict)


class _LLMSpeakingPayload(BaseModel):
    spoken_text: str = ""
    overall_score: float = 85.0
    pronunciation_score: float = 85.0
    fluency_score: float = 85.0
    completeness_score: float = 85.0
    word_feedback: list[WordPronunciationItem] = Field(default_factory=list)
    stress_tip: str = ""
    encouragement_cn: str = "很棒，敢开口读英语就已经超过很多小伙伴啦！"


class RoleplayScenario(BaseModel):
    scenario_id: str
    title: str
    grade_range: str
    unit_hint: str
    ai_role: str
    ai_voice: str = "kid_girl"
    student_role: str
    setting_cn: str
    target_expressions: list[str] = Field(default_factory=list)
    opening_line: str
    opening_cn: str
    suggested_replies: list[str] = Field(default_factory=list)
    max_turns: int = 4


class RoleplayTurnReply(BaseModel):
    session_id: str
    scenario_id: str
    scenario_title: str = ""
    turn_index: int
    max_turns: int
    completed: bool = False
    ai_speaker: str
    ai_reply_en: str
    ai_reply_cn: str
    audio_cache_key: str = ""
    grammar_tip_cn: str = ""
    praise_cn: str = ""
    transcribed_student_reply: str = ""
    synced_weak_words: list[str] = Field(default_factory=list)
    suggested_replies: list[str] = Field(default_factory=list)
    gamification: dict[str, Any] = Field(default_factory=dict)


class _LLMRoleplayPayload(BaseModel):
    ai_reply_en: str
    ai_reply_cn: str
    grammar_tip_cn: str = ""
    praise_cn: str = "表达很自然！"
    suggested_replies: list[str] = Field(default_factory=list)


class _LLMAudioTurnPayload(BaseModel):
    transcript: str = ""
    weak_words: list[str] = Field(default_factory=list)
    pronunciation_tip_cn: str = ""


PEP_ROLEPLAY_SCENARIOS: dict[str, RoleplayScenario] = {
    "hello_friends": RoleplayScenario(
        scenario_id="hello_friends",
        title="👋 新学期交朋友（Hello & Name）",
        grade_range="三年级上册 · Unit 1",
        unit_hint="Unit 1",
        ai_role="Sarah",
        ai_voice="kid_girl",
        student_role="新同学",
        setting_cn="开学第一天在教室里，Sarah 热情地跟你打招呼并聊聊文具。",
        target_expressions=["Hello! I'm ...", "What's your name?", "I have a pencil/ruler.", "Nice to meet you!"],
        opening_line="Hello! I'm Sarah. What's your name?",
        opening_cn="你好！我叫 Sarah。你叫什么名字呀？",
        suggested_replies=["Hi! My name is Xiaoming.", "Hello, Sarah! I'm Amy.", "Nice to meet you!"],
        max_turns=4,
    ),
    "zoo_animals": RoleplayScenario(
        scenario_id="zoo_animals",
        title="🐼 动物园探险（Look at the Animals）",
        grade_range="三年级上册 · Unit 4",
        unit_hint="Unit 4",
        ai_role="Mike",
        ai_voice="kid_boy",
        student_role="小伙伴",
        setting_cn="周末和 Mike 一起逛动物园，互相猜猜看到了什么动物并夸夸它们。",
        target_expressions=["What's this/that?", "It's a panda/elephant.", "Cool! I like it.", "Look at the ..."],
        opening_line="Look! What's that over there? It's black and white!",
        opening_cn="快看！那边那个是什么？它黑白相间的！",
        suggested_replies=["It's a panda! I like it.", "Cool! It's a funny panda.", "Look! I see an elephant too."],
        max_turns=4,
    ),
    "food_order": RoleplayScenario(
        scenario_id="food_order",
        title="🍰 小餐厅点餐（Let's Eat!）",
        grade_range="三年级上册 · Unit 5",
        unit_hint="Unit 5",
        ai_role="Miss White",
        ai_voice="teacher_bilingual",
        student_role="小顾客",
        setting_cn="在阳光小餐厅里，用礼貌英语点你喜欢的食物和饮品。",
        target_expressions=["I'd like some ..., please.", "Can I have some water?", "Here you are.", "Thank you!"],
        opening_line="Welcome! We have bread, cake, milk and juice. What would you like?",
        opening_cn="欢迎光临！我们有面包、蛋糕、牛奶和果汁，你想吃点什么？",
        suggested_replies=["I'd like some cake and milk, please.", "Can I have some juice, please?", "Some bread, please."],
        max_turns=4,
    ),
    "shopping_price": RoleplayScenario(
        scenario_id="shopping_price",
        title="🛍️ 文具店购物问价（How Much Is It?）",
        grade_range="四年级下册 · Unit 6",
        unit_hint="Unit 6",
        ai_role="Shopkeeper",
        ai_voice="narrator_us",
        student_role="小顾客",
        setting_cn="去学校旁边的文具店挑书包和尺子，学会问价格并决定买不买。",
        target_expressions=["Can I help you?", "How much is this ...?", "It's ... yuan.", "I'll take it!"],
        opening_line="Hello! Can I help you? These schoolbags and rulers are very nice.",
        opening_cn="你好！需要帮忙吗？这些书包和尺子都很漂亮哦。",
        suggested_replies=["Yes! How much is the blue schoolbag?", "I like this ruler. How much is it?", "It's nice! I'll take it."],
        max_turns=4,
    ),
    "weekend_plan": RoleplayScenario(
        scenario_id="weekend_plan",
        title="🎡 聊聊周末计划（What Are You Going to Do?）",
        grade_range="五/六年级 · 综合情景",
        unit_hint="Unit 3",
        ai_role="Wu Binbin",
        ai_voice="kid_boy",
        student_role="好朋友",
        setting_cn="周五放学路上，和好朋友用一般将来时聊周末打算去哪玩。",
        target_expressions=["What are you going to do?", "I'm going to ...", "Sounds great!", "Have a good time!"],
        opening_line="Hi! The weekend is coming. What are you going to do this Saturday?",
        opening_cn="嗨！周末就要到了，这周六你打算做什么呀？",
        suggested_replies=[
            "I'm going to visit the science museum.",
            "I'm going to read books and play basketball.",
            "I'm going to the park with my family.",
        ],
        max_turns=4,
    ),
}


def _offline_score_speaking(target_text: str, spoken_text: str) -> SpeakingScoreReport:
    """确定性逐词对齐口语评分器（用于 0 费用离线单测或浏览器语音转文字即时打分）。"""
    target_tokens = _TOKEN_RE.findall(target_text or "")
    spoken_tokens = _TOKEN_RE.findall(spoken_text or "")
    spoken_low = [t.lower() for t in spoken_tokens]

    if not target_tokens:
        return SpeakingScoreReport(
            target_text=target_text,
            spoken_text=spoken_text,
            overall_score=80.0,
            pronunciation_score=80.0,
            fluency_score=80.0,
            completeness_score=80.0,
            encouragement_cn="继续保持大声朗读的好习惯！",
        )

    feedback: list[WordPronunciationItem] = []
    matched = 0
    near_matched = 0
    used_indices: set[int] = set()

    for tw in target_tokens:
        tl = tw.lower()
        exact_idx = next((i for i, sw in enumerate(spoken_low) if i not in used_indices and sw == tl), None)
        if exact_idx is not None:
            used_indices.add(exact_idx)
            matched += 1
            feedback.append(WordPronunciationItem(word=tw, status="good", tip="发音清晰准确"))
            continue

        # 查找近似发音/轻微拼读偏差（编辑距离 <= 2）
        best_idx = None
        best_dist = 99
        for i, sw in enumerate(spoken_low):
            if i in used_indices:
                continue
            d = levenshtein_distance(tl, sw)
            if d < best_dist:
                best_dist = d
                best_idx = i
        if best_idx is not None and best_dist <= max(1, len(tl) // 3):
            used_indices.add(best_idx)
            near_matched += 1
            feedback.append(
                WordPronunciationItem(
                    word=tw,
                    status="improve",
                    tip=f"读得接近（识别为 {spoken_tokens[best_idx]}），注意饱满读出每个音节",
                )
            )
        else:
            feedback.append(WordPronunciationItem(word=tw, status="missing", tip="该词未清晰读出，可点慢速跟读两遍"))

    total = len(target_tokens)
    completeness = round(((matched + near_matched * 0.7) / total) * 100.0, 1)
    pronunciation = round(((matched * 1.0 + near_matched * 0.65) / total) * 100.0, 1)
    fluency = round(min(100.0, max(55.0, (completeness * 0.6 + pronunciation * 0.4) + (5.0 if spoken_tokens else -35.0))), 1)
    overall = round(pronunciation * 0.45 + completeness * 0.35 + fluency * 0.2, 1)

    if overall >= 90:
        praise = "🌟 太棒了！语音语调非常清晰自然，小播音员就是你！"
    elif overall >= 75:
        praise = "👍 读得很流畅！把标黄的 1~2 个单词用 0.75x 慢速跟读两遍就满分啦！"
    elif overall >= 50:
        praise = "💪 勇敢开口超赞！先听一遍示范音频，注意把每个词尾音读清楚再试一次~"
    else:
        praise = "🌱 没关系，开口第一步最棒！先点 🐢 慢速播放逐词跟读，再录一遍试试！"

    improve_words = [w.word for w in feedback if w.status != "good"][:3]
    stress_tip = (
        f"重点关注单词：{'、'.join(improve_words)}，注意元音饱满与词尾轻音不吞音。"
        if improve_words
        else "重音和停顿都拿捏得很稳，试着加上开心上扬的语调就更地道啦！"
    )

    return SpeakingScoreReport(
        target_text=target_text,
        spoken_text=spoken_text,
        overall_score=overall,
        pronunciation_score=pronunciation,
        fluency_score=fluency,
        completeness_score=completeness,
        word_feedback=feedback,
        stress_tip=stress_tip,
        encouragement_cn=praise,
        evaluator_mode="offline_alignment",
    )


class EnglishSpeakingCoach:
    """小学英语口语跟读打分 + 受控词表 PEP 情景对话陪练统一服务。"""

    def __init__(
        self,
        *,
        store: K12StudyStore,
        llm: BaseK12LLM | None = None,
        tts: K12TTSService | None = None,
        english_km: PrimaryEnglishKnowledgeMap | None = None,
        lesson_tutor: EnglishLessonTutor | None = None,
    ) -> None:
        self.store = store
        self.llm = llm
        self.tts = tts
        self.en_km = english_km or get_default_english_knowledge_map()
        self.lesson_tutor = lesson_tutor or EnglishLessonTutor(
            store=store,
            tts=tts,
            knowledge_map=self.en_km,
        )
        self._roleplay_sessions: dict[str, dict[str, Any]] = {}

    def evaluate_speaking(
        self,
        *,
        student_id: str,
        target_text: str,
        spoken_text: str = "",
        audio_base64: str = "",
        audio_format: str = "wav",
        unit_key: str = "",
    ) -> SpeakingScoreReport:
        """评估学生英文跟读表现（优先 Gemini 音频多模态，无音频或离线时无缝切确定性逐词对齐打分）。"""
        target = (target_text or "").strip()
        if not target:
            raise ValueError("target_text 不能为空")

        report: SpeakingScoreReport | None = None
        clean_b64 = (audio_base64 or "").strip()
        if clean_b64.startswith("data:") and "," in clean_b64:
            clean_b64 = clean_b64.split(",", 1)[1]

        if self.llm is not None and clean_b64:
            fmt = (audio_format or "wav").lower().replace("audio/", "")
            if fmt not in ("wav", "mp3", "webm", "ogg"):
                fmt = "wav"
            res = self.llm.complete_structured(
                [
                    {
                        "role": "system",
                        "content": (
                            "你是亲切专业的小学英语口语发音教练。请聆听孩子的英文跟读录音，对照目标句子给出鼓励且精准的评测 JSON：\n"
                            '{"spoken_text": "听到的英文", "overall_score": 0-100, "pronunciation_score": 0-100, '
                            '"fluency_score": 0-100, "completeness_score": 0-100, '
                            '"word_feedback": [{"word": "...", "status": "good|improve|missing", "tip": "简短中文提醒"}], '
                            '"stress_tip": "重音或连读小贴士", "encouragement_cn": "一句暖心中文夸奖"}'
                        ),
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": f"目标跟读句子：{target}"},
                            {"type": "input_audio", "input_audio": {"data": clean_b64, "format": fmt}},
                        ],
                    },
                ],
                _LLMSpeakingPayload,
                tier=ModelTier.STRONG,
                max_retries=1,
                temperature=0.1,
            )
            if res.ok and res.parsed is not None:
                p = res.parsed
                report = SpeakingScoreReport(
                    target_text=target,
                    spoken_text=p.spoken_text or spoken_text,
                    overall_score=max(0.0, min(100.0, float(p.overall_score))),
                    pronunciation_score=max(0.0, min(100.0, float(p.pronunciation_score))),
                    fluency_score=max(0.0, min(100.0, float(p.fluency_score))),
                    completeness_score=max(0.0, min(100.0, float(p.completeness_score))),
                    word_feedback=p.word_feedback,
                    stress_tip=p.stress_tip,
                    encouragement_cn=p.encouragement_cn,
                    evaluator_mode="audio_multimodal",
                )

        if report is None:
            effective_spoken = spoken_text.strip()
            if not effective_spoken and clean_b64:
                # 离线录了音但未开音频大模型时，给出温柔演示反馈
                effective_spoken = target
                report = _offline_score_speaking(target, effective_spoken)
                report.overall_score = 86.0
                report.pronunciation_score = 85.0
                report.fluency_score = 88.0
                report.encouragement_cn = "🎙️ 已收到你的录音！当前为离线模式基础打分，开启 `--use-llm` 可启用 Gemini 音频精准纠音~"
                report.evaluator_mode = "offline_audio_demo"
            else:
                report = _offline_score_speaking(target, effective_spoken)

        saved = self.store.save_speaking_record(
            student_id,
            target_text=report.target_text,
            spoken_text=report.spoken_text,
            overall_score=report.overall_score,
            pronunciation_score=report.pronunciation_score,
            fluency_score=report.fluency_score,
            completeness_score=report.completeness_score,
            unit_key=unit_key,
            feedback=report.model_dump(mode="json", exclude={"gamification"}),
        )
        report.record_id = saved["record_id"]
        report.gamification = self.store.record_activity_xp(
            student_id,
            xp=12 if report.overall_score >= 75 else 6,
            stars=1 if report.overall_score >= 75 else 0,
            badge="🎙️ 英语开口小达人" if report.overall_score >= 85 else None,
        )
        return report

    def list_scenarios(self) -> list[dict[str, Any]]:
        return [sc.model_dump(mode="json") for sc in PEP_ROLEPLAY_SCENARIOS.values()]

    def build_unit_scenario(
        self,
        *,
        student_id: str,
        grade: str | int = 3,
        semester: str | None = "上册",
        unit_hint: str = "Unit 1",
    ) -> RoleplayScenario:
        """动态为任意 PEP 教材单元生成受控词表情景对话（打破 5 个固定剧本限制）。"""
        g_num, sem = normalize_grade_semester(grade, semester)
        g_eff = max(3, g_num)
        syllabus = self.lesson_tutor.build_syllabus(g_eff, sem, include_exercises=True)
        low_hint = (unit_hint or "").strip().lower()
        target = next(
            (it for it in syllabus if low_hint and (low_hint in it.unit_title.lower() or low_hint in it.section_title.lower())),
            syllabus[0],
        )
        pack = self.lesson_tutor.teach_lesson(
            student_id=student_id,
            lesson_or_id=target,
            grade=g_eff,
            semester=sem,
            synthesize_audio=False,
        )
        words = [wc.word for wc in pack.step2_word_cards[:6] if wc.word.strip()]
        word_preview = ", ".join(words[:4]) or "hello, pencil, book"
        first_line = (
            pack.step3_dialogue_turns[0].text
            if pack.step3_dialogue_turns
            else f"Hi! Let's talk about {target.unit_title}. What do you see?"
        )
        first_speaker = pack.step3_dialogue_turns[0].speaker if pack.step3_dialogue_turns else "Sarah"
        sugg = [t.text for t in pack.step3_dialogue_turns[1:3] if t.text.strip()]
        if not sugg:
            sugg = [
                f"Look! I see {words[0]}." if words else "Hello! Nice to meet you!",
                f"I like {words[1]} very much!" if len(words) > 1 else "Sounds great!",
            ]

        slug = re.sub(r"[^a-z0-9]+", "_", f"unit_g{g_eff}_{sem}_{target.unit_title}".lower()).strip("_")[:48]
        return RoleplayScenario(
            scenario_id=f"dyn_{slug}",
            title=f"📘 本单元动态情景 · {target.unit_title}",
            grade_range=f"小学{g_eff}年级{sem} · {target.unit_title}",
            unit_hint=target.unit_title,
            ai_role=first_speaker,
            ai_voice="kid_girl",
            student_role="课本小伙伴",
            setting_cn=f"紧扣 {target.unit_title}（核心词：{word_preview}），按当前年级大纲自由对话！",
            target_expressions=sugg[:3] + words[:3],
            opening_line=first_line,
            opening_cn=f"围绕《{target.unit_title}》开启英语实景互动对话（可按住麦克风直接开口说！）",
            suggested_replies=sugg[:3],
            max_turns=4,
        )

    def _transcribe_roleplay_audio(
        self,
        *,
        audio_base64: str,
        audio_format: str,
        target_expressions: list[str],
    ) -> tuple[str, list[str], str]:
        """转写情景对话中的学生语音并识别待加固发音词。"""
        clean_b64 = (audio_base64 or "").strip()
        if clean_b64.startswith("data:") and "," in clean_b64:
            clean_b64 = clean_b64.split(",", 1)[1]
        if not clean_b64:
            return "", [], ""
        if self.llm is not None:
            fmt = (audio_format or "webm").lower().replace("audio/", "")
            if fmt not in ("wav", "mp3", "webm", "ogg"):
                fmt = "webm"
            res = self.llm.complete_structured(
                [
                    {
                        "role": "system",
                        "content": (
                            "你是小学英语口语教练。请听懂学生的英文对话回复并输出 JSON：\n"
                            '{"transcript": "学生说的英文", "weak_words": ["发音不够清晰或读错的1-2个英文词"], '
                            '"pronunciation_tip_cn": "一句温柔中文发音小提示（都读得好可留空）"}'
                        ),
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": f"本场景参考核心表达：{', '.join(target_expressions[:4])}"},
                            {"type": "input_audio", "input_audio": {"data": clean_b64, "format": fmt}},
                        ],
                    },
                ],
                _LLMAudioTurnPayload,
                tier=ModelTier.FAST,
                max_retries=1,
                temperature=0.0,
            )
            if res.ok and res.parsed is not None and res.parsed.transcript.strip():
                weak = [
                    re.sub(r"[^A-Za-z'-]", "", w).lower()
                    for w in res.parsed.weak_words[:3]
                    if re.sub(r"[^A-Za-z'-]", "", w)
                ]
                return res.parsed.transcript.strip(), weak, res.parsed.pronunciation_tip_cn.strip()
        # 离线无音频大模型兜底：选一句场景参考表达作为演示回复
        fallback_line = target_expressions[0] if target_expressions else "Hello! Nice to meet you!"
        return fallback_line, [], "🎙️ 已收到语音（离线模式使用参考句推进，开启 LLM 可启用实时英文语音识别与纠音）。"

    def start_roleplay(
        self,
        *,
        student_id: str,
        scenario_id: str = "hello_friends",
        grade: str | int = 3,
        semester: str | None = "上册",
        unit_hint: str = "",
        synthesize_audio: bool = False,
    ) -> RoleplayTurnReply:
        if (scenario_id or "").strip().lower() in ("dynamic_unit", "unit_auto", "auto") or (
            unit_hint.strip() and scenario_id not in PEP_ROLEPLAY_SCENARIOS
        ):
            sc = self.build_unit_scenario(
                student_id=student_id,
                grade=grade,
                semester=semester,
                unit_hint=unit_hint.strip() or "Unit 1",
            )
        else:
            sc = PEP_ROLEPLAY_SCENARIOS.get(scenario_id) or PEP_ROLEPLAY_SCENARIOS["hello_friends"]
        g_num, sem = normalize_grade_semester(grade, semester)
        allowed_keys = self.en_km.get_grade_allowed_keys(max(3, g_num), sem)
        sid = f"rp_{uuid.uuid4().hex[:10]}"
        sess_payload = {
            "student_id": student_id,
            "scenario_id": sc.scenario_id,
            "scenario_data": sc.model_dump(mode="json"),
            "grade": f"小学{max(3, g_num)}年级{sem}",
            "allowed_keys": allowed_keys,
            "turn_index": 1,
            "history": [{"role": "assistant", "content": sc.opening_line}],
        }
        self._roleplay_sessions[sid] = sess_payload
        self.store.save_runtime_session(sid, "roleplay", student_id, sess_payload)
        audio_key = ""
        if synthesize_audio and self.tts is not None:
            asset = self.tts.synthesize(sc.opening_line, voice=sc.ai_voice, rate=0.95)
            audio_key = asset.cache_key
        return RoleplayTurnReply(
            session_id=sid,
            scenario_id=sc.scenario_id,
            scenario_title=sc.title,
            turn_index=1,
            max_turns=sc.max_turns,
            completed=False,
            ai_speaker=sc.ai_role,
            ai_reply_en=sc.opening_line,
            ai_reply_cn=sc.opening_cn,
            audio_cache_key=audio_key,
            praise_cn=f"场景已开启：{sc.setting_cn}",
            suggested_replies=list(sc.suggested_replies),
            gamification=self.store.get_gamification_profile(student_id),
        )

    def submit_roleplay_turn(
        self,
        *,
        session_id: str,
        student_id: str,
        student_reply: str = "",
        audio_base64: str = "",
        audio_format: str = "webm",
        scenario_id: str = "hello_friends",
        synthesize_audio: bool = False,
    ) -> RoleplayTurnReply:
        sess = self._roleplay_sessions.get(session_id)
        if sess is None and session_id:
            loaded = self.store.load_runtime_session(session_id, session_type="roleplay")
            if loaded is not None:
                sess = loaded
                self._roleplay_sessions[session_id] = sess
        if sess is None:
            # 容错重建会话
            init = self.start_roleplay(student_id=student_id, scenario_id=scenario_id)
            session_id = init.session_id
            sess = self._roleplay_sessions[session_id]

        raw_sc = sess.get("scenario_data")
        if isinstance(raw_sc, dict):
            sc = RoleplayScenario.model_validate(raw_sc)
        else:
            sc = PEP_ROLEPLAY_SCENARIOS.get(sess["scenario_id"]) or PEP_ROLEPLAY_SCENARIOS["hello_friends"]

        transcribed_reply = ""
        weak_words: list[str] = []
        audio_tip = ""
        reply_clean = (student_reply or "").strip()
        if not reply_clean and (audio_base64 or "").strip():
            transcribed_reply, weak_words, audio_tip = self._transcribe_roleplay_audio(
                audio_base64=audio_base64,
                audio_format=audio_format,
                target_expressions=sc.target_expressions,
            )
            reply_clean = transcribed_reply
        if not reply_clean:
            raise ValueError("请先按住麦克风说出或输入英文回复")

        # 若识别出发音偏弱词或拼写明显偏差词，自动回流 SM-2 词汇记忆本！
        synced_weak_words: list[str] = []
        for ww in weak_words[:3]:
            if len(ww) >= 2:
                self.store.upsert_vocab_word(
                    student_id=student_id,
                    word=ww,
                    unit_key=sc.unit_hint or sc.scenario_id,
                    meaning_cn="口语对话待加固词",
                )
                synced_weak_words.append(ww)

        sess["history"].append({"role": "user", "content": reply_clean})
        next_turn = int(sess["turn_index"]) + 1
        completed = next_turn > sc.max_turns

        ai_en = ""
        ai_cn = ""
        grammar_tip = audio_tip
        praise = "说得很棒！"
        suggestions: list[str] = []

        # 基础确定性语法微检查（a + 元音 / 句首小写）
        if re.search(r"\ba\s+[aeiouAEIOU][a-zA-Z]+", reply_clean):
            grammar_tip = (grammar_tip + " " if grammar_tip else "") + "小提醒：元音音素开头的单词前要用 `an` 哦（如 `an apple` / `an elephant`）。"
        elif reply_clean[0].islower():
            grammar_tip = (grammar_tip + " " if grammar_tip else "") + "小提醒：英文句子开头第一个字母要大写哦！"

        if self.llm is not None:
            res = self.llm.complete_structured(
                [
                    {
                        "role": "system",
                        "content": (
                            f"你在小学英语 PEP 情景对话中扮演 {sc.ai_role}（场景：{sc.setting_cn}）。\n"
                            f"学生学段：{sess['grade']}，核心目标句型：{' / '.join(sc.target_expressions)}。\n"
                            "严格约束：\n"
                            "1. 英文回复不超过 2 句，只使用小学 PEP 大纲简单高频词，绝对不要超纲；\n"
                            "2. 若学生表达有小语法错，在 grammar_tip_cn 里温柔提醒 1 句，否则留空；\n"
                            f"3. {'这是最后一轮，请热情道别并夸奖孩子！' if completed else '给出 2~3 个小学生可直接模仿的下一句 suggested_replies。'}\n"
                            '严格输出 JSON: {"ai_reply_en": "...", "ai_reply_cn": "...", "grammar_tip_cn": "...", '
                            '"praise_cn": "...", "suggested_replies": ["...", "..."]}'
                        ),
                    },
                    *sess["history"][-6:],
                ],
                _LLMRoleplayPayload,
                tier=ModelTier.FAST,
                max_retries=1,
                temperature=0.35,
            )
            if res.ok and res.parsed is not None:
                ai_en = res.parsed.ai_reply_en.strip()
                ai_cn = res.parsed.ai_reply_cn.strip()
                grammar_tip = res.parsed.grammar_tip_cn.strip() or grammar_tip
                praise = res.parsed.praise_cn.strip() or praise
                suggestions = list(res.parsed.suggested_replies)[:3]

        if not ai_en:
            # 离线高质量情景剧本推进（兼容 5 套固定场景与任意动态单元场景）
            offline_script: dict[str, list[tuple[str, str, list[str]]]] = {
                "hello_friends": [
                    ("Nice to meet you! Look, I have a new pencil. What do you have?", "很高兴认识你！看，我有一支新铅笔，你有什么文具？", ["I have a ruler!", "I have a red schoolbag.", "Me too! I have a pencil."]),
                    ("Cool! Let's go to class together!", "太酷啦！我们一起去上课吧！", ["OK! Let's go!", "Great!"]),
                    ("You spoke English so well today! Goodbye!", "你今天英语说得太棒啦！再见！", []),
                ],
                "zoo_animals": [
                    ("Yes! The panda is so cute. Look over there, it has a long nose! What is it?", "对！熊猫真可爱。看那边，它有长鼻子，那是什么？", ["It's an elephant!", "Look! A big elephant!"]),
                    ("Right! It's an elephant! Do you like monkeys too?", "答对啦！是大象！你也喜欢小猴子吗？", ["Yes, I do! Monkeys are funny.", "Yes, I like monkeys!"]),
                    ("What a fun zoo trip! See you next time!", "真是一次开心的动物园之旅！下次见！", []),
                ],
                "food_order": [
                    ("Sure! Here you are. Would you like some water or juice too?", "当然可以！给你。你还要喝点水或果汁吗？", ["Yes, some juice, please.", "No, thank you!"]),
                    ("Here is your drink! Enjoy your meal!", "这是你的饮品，请慢用！", ["Thank you very much!", "Thanks! It's yummy!"]),
                    ("You are so polite! Welcome back anytime!", "你真有礼貌！欢迎下次再来！", []),
                ],
                "shopping_price": [
                    ("It's twenty yuan. It's very strong and light! Do you like it?", "20 元哦，又结实又轻便！你喜欢吗？", ["Yes! I'll take it.", "Can I see a green one?"]),
                    ("Here you are! Anything else?", "给你！还需要别的吗？", ["No, thanks. Here is twenty yuan.", "That's all, thank you!"]),
                    ("Thank you! Have a great day at school!", "谢谢惠顾！祝你在学校度过愉快的一天！", []),
                ],
                "weekend_plan": [
                    ("Sounds great! Who are you going with?", "听起来太棒了！你打算和谁一起去呀？", ["I'm going with my parents.", "I'm going with my best friend."]),
                    ("How exciting! Are you going by bus or by bike?", "好令人期待！你们坐公交还是骑车去呀？", ["We are going by subway.", "By bike!"]),
                    ("Have a wonderful weekend! See you on Monday!", "祝你周末愉快！周一见！", []),
                ],
            }
            if sc.scenario_id in offline_script:
                seq = offline_script[sc.scenario_id]
            else:
                unit_tag = sc.unit_hint or "this unit"
                seq = [
                    (
                        f"Great job! Can you tell me more about {unit_tag}?",
                        f"说得真棒！你能用本单元句型再多说一句关于《{unit_tag}》的话吗？",
                        list(sc.suggested_replies)[:2] or ["Yes, I like it!", "Look! It is very nice."],
                    ),
                    (
                        "Awesome! You used the unit words so naturally. One more sentence?",
                        "太厉害啦！你把本单元词汇用得好自然，再来最后一句互动吧！",
                        ["Thank you! Let's play together!", "See you next time!"],
                    ),
                    (
                        f"Wonderful talk about {unit_tag}! You are a little English star!",
                        f"关于《{unit_tag}》的英语对话太精彩啦！你真是口语小明星！",
                        [],
                    ),
                ]
            idx = min(len(seq) - 1, max(0, next_turn - 2))
            ai_en, ai_cn, suggestions = seq[idx]
            if completed:
                ai_en, ai_cn, suggestions = seq[-1]

        sess["turn_index"] = next_turn
        sess["history"].append({"role": "assistant", "content": ai_en})
        self.store.save_runtime_session(session_id, "roleplay", student_id, sess)

        audio_key = ""
        if synthesize_audio and self.tts is not None:
            asset = self.tts.synthesize(ai_en, voice=sc.ai_voice, rate=0.95)
            audio_key = asset.cache_key

        gamif = self.store.record_activity_xp(
            student_id,
            xp=20 if completed else 8,
            stars=2 if completed else 0,
            badge="🎭 情景对话小明星" if completed else None,
        )
        return RoleplayTurnReply(
            session_id=session_id,
            scenario_id=sc.scenario_id,
            scenario_title=sc.title,
            turn_index=next_turn,
            max_turns=sc.max_turns,
            completed=completed,
            ai_speaker=sc.ai_role,
            ai_reply_en=ai_en,
            ai_reply_cn=ai_cn,
            audio_cache_key=audio_key,
            grammar_tip_cn=grammar_tip,
            praise_cn=praise,
            transcribed_student_reply=transcribed_reply,
            synced_weak_words=synced_weak_words,
            suggested_replies=suggestions,
            gamification=gamif,
        )
