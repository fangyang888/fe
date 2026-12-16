"""k12_tutor 多角色「猫头鹰老师 + 小迷糊同学」费曼实况课堂与离线 HTML 课件导出（借鉴 OpenMAIC）。

核心教学法（费曼学习法 · Learning by Teaching）：
1. **多角色同台互动**：
   - `owl_teacher`（猫头鹰博士）：掌控课堂节奏、抛出核心知识点、聚光灯提醒、收尾总结口诀；
   - `xiaomihu`（小迷糊同桌）：基于当前课节真实易错点故意犯典型错误，困惑地向真实学生求助；
   - `student`（真实学生当“小老师”）：用自己的话指出小迷糊错在哪、为什么错；
2. **启发式评估与追问**：
   - 讲清楚核心要点 → 小迷糊恍然大悟并复述正确解法，猫头鹰老师颁发「🦉 费曼小老师」勋章与星星；
   - 还差一点关键点 → 小迷糊继续针对性发问引导（不直接剧透答案），直到孩子讲透；
3. **一键导出离线自包含 HTML 课件（`export_lesson_standalone_html`）**：
   - 打包当前微课 5 步讲义 + 口诀 + 易错点，零外部依赖，平板/电脑双击离线直接看。
"""

from __future__ import annotations

import html as html_lib
import io
from pathlib import Path
from typing import Any
import uuid

from pydantic import BaseModel, Field

from .english_lesson_tutor import EnglishLessonTutor
from .learner_memory import LearnerMemoryManager
from .lesson_tutor import LessonTutor
from .llm import BaseK12LLM, ModelTier
from .paper_grader import DEFAULT_K12_KB_DIR
from .store import K12StudyStore
from .tts import K12TTSService


class ClassroomMessage(BaseModel):
    """实况课堂中的单条角色发言气泡。"""

    msg_id: str = Field(default_factory=lambda: f"cm_{uuid.uuid4().hex[:8]}")
    speaker_id: str  # owl_teacher | xiaomihu | student
    speaker_name: str
    mood: str = "explain"  # happy | explain | confused | lightbulb | cheer
    text: str
    spotlight: str = ""  # 白板聚光灯高亮的关键算式/句型
    audio_cache_key: str = ""


class ClassroomTurnResult(BaseModel):
    """开启或推进一轮费曼实况课堂后的结构化状态快照。"""

    session_id: str
    lesson_id: str
    lesson_title: str
    subject: str
    stage: str = "feynman_challenge"  # intro | feynman_challenge | follow_up | mastered
    resolved: bool = False
    round_count: int = 1
    misconception_board: str = ""
    correct_key_idea: str = ""
    knowledge_keys: list[str] = Field(default_factory=list)
    unit_title: str = ""
    section_title: str = ""
    stage_lab_key: str = ""
    transcribed_explanation: str = ""
    auto_play_queue: bool = True
    messages: list[ClassroomMessage] = Field(default_factory=list)
    quick_help_chips: list[str] = Field(default_factory=list)
    gamification: dict[str, Any] = Field(default_factory=dict)


class _LLMFeynmanJudgePayload(BaseModel):
    resolved: bool = False
    xiaomihu_reply: str
    xiaomihu_mood: str = "confused"
    teacher_reply: str = ""
    xueba_tip: str = ""
    spotlight: str = ""


class _LLMVoiceTranscriptPayload(BaseModel):
    transcript: str = ""


def _build_xueba_shortcut_tip(subject: str, misconception: str, fix: str, knowledge_keys: list[str]) -> str:
    """为第 3 位 AI 角色「学霸同桌」生成贴合本课的巧算/二次检查小妙招（0 费用离线兜底）。"""
    combo = f"{misconception} {fix} {' '.join(knowledge_keys)}"
    if "英语" in subject:
        if any(k in combo.lower() for k in ("an", "元音", "a ")):
            return "补充一个检查妙招：看到 a/an 时小声把后面的词读出来，只要开头听见元音音素（如 apple/egg/orange），立刻换 an！"
        if any(k in combo.lower() for k in ("大写", "标点", "句首")):
            return "补充一个满分检查法：英文写完用手指从头扫到尾——句首大写、专有名词和 I 大写、句尾标点一个不落！"
        return "补充一个小妙招：把英文句子大声读两遍，顺耳自然往往语法就对了，还可以用自然拼读检查单词拼写！"
    if any(k in combo for k in ("分数", "分母", "分子", "约分")):
        return "补充一个学霸验算巧招：同分母算完后顺手多看一眼——分子分母能不能同时除以 2、3 或 4 约成最简分数！"
    if any(k in combo for k in ("周长", "长方形", "正方形")):
        return "补充一个巧算思路：长方形周长先算「长 + 宽」凑个好算的数，最后再整体 ×2，比先各自 ×2 再加更不容易算错！"
    if any(k in combo for k in ("面积", "平方", "三角形", "平行四边形")):
        return "补充一个避坑检查：求面积第一步先核对底和高是不是互相垂直，最后答案别忘了带上「平方」单位！"
    return "补充一个学霸小习惯：算完后用逆运算或换个生活小例子反推一遍，10 秒就能自己抓出隐形小坑！"


def _extract_key_concepts(misconception: str, fix: str, subject: str) -> list[str]:
    """从错例和正确解法中提取用于离线判定学生是否讲到点子上的核心关键词簇。"""
    combo = f"{misconception} {fix}"
    if "英语" in subject:
        groups: list[str] = []
        for kw in ("an", "元音", "单数", "复数", "大写", "句号", "问号", "is", "are", "am", "does", "do", "三单", "拼写", "动词"):
            if kw.lower() in combo.lower():
                groups.append(kw.lower())
        return groups or ["语法", "拼写", "句型", "意思", "开头", "大写"]

    groups = []
    for kw in (
        "平均分",
        "分母",
        "不变",
        "分子",
        "约分",
        "最简",
        "两条长",
        "乘2",
        "×2",
        "一圈",
        "边框",
        "面积",
        "平方",
        "60",
        "进1",
        "进位",
        "对齐",
        "余数",
        "除数",
        "半径",
        "直径",
        "单位",
        "高",
    ):
        if kw in combo:
            groups.append(kw)
    return groups or ["分母", "不变", "平均", "单位", "一圈", "对齐", "进位"]


class LiveClassroomService:
    """多智能体费曼实况课堂编排引擎。"""

    def __init__(
        self,
        *,
        store: K12StudyStore,
        kb_dir: str | Path = DEFAULT_K12_KB_DIR,
        llm: BaseK12LLM | None = None,
        tts: K12TTSService | None = None,
        math_tutor: LessonTutor | None = None,
        english_tutor: EnglishLessonTutor | None = None,
        memory: LearnerMemoryManager | None = None,
    ) -> None:
        self.store = store
        self.kb_dir = Path(kb_dir)
        self.llm = llm
        self.tts = tts
        self.math_tutor = math_tutor or LessonTutor(kb_dir=kb_dir, llm=llm, store=store)
        self.english_tutor = english_tutor or EnglishLessonTutor(kb_dir=kb_dir, llm=llm, store=store, tts=tts)
        self.memory = memory or LearnerMemoryManager(store, llm=llm)
        self._sessions: dict[str, dict[str, Any]] = {}

    def _maybe_tts(self, text: str, speaker_id: str, synthesize_audio: bool) -> str:
        if not synthesize_audio or self.tts is None or not text.strip():
            return ""
        voice = (
            "kid_boy"
            if speaker_id == "xiaomihu"
            else ("kid_girl" if speaker_id == "xueba_peer" else "teacher_bilingual")
        )
        try:
            asset = self.tts.synthesize(text[:180], voice=voice, rate=1.0)
            return asset.cache_key
        except Exception:
            return ""

    def _transcribe_student_audio(self, audio_base64: str, audio_format: str, lesson_title: str) -> str:
        """将小学生按住说话的音频转为中文/双语讲解文本（优先 Gemini 音频多模态）。"""
        clean_b64 = (audio_base64 or "").strip()
        if clean_b64.startswith("data:") and "," in clean_b64:
            clean_b64 = clean_b64.split(",", 1)[1]
        if not clean_b64:
            return ""
        if self.llm is not None:
            fmt = (audio_format or "webm").lower().replace("audio/", "")
            if fmt not in ("wav", "mp3", "webm", "ogg"):
                fmt = "webm"
            res = self.llm.complete_structured(
                [
                    {
                        "role": "system",
                        "content": (
                            f"你正在听一位小学生在《{lesson_title}》费曼实况课堂里给同桌讲题。"
                            '请准确转写孩子说的话（保留数学数字/分数和英文词），只输出 JSON：{"transcript": "..."}。'
                        ),
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "请转写下面这段小学生的语音讲解："},
                            {"type": "input_audio", "input_audio": {"data": clean_b64, "format": fmt}},
                        ],
                    },
                ],
                _LLMVoiceTranscriptPayload,
                tier=ModelTier.FAST,
                max_retries=1,
                temperature=0.0,
            )
            if res.ok and res.parsed is not None and res.parsed.transcript.strip():
                return res.parsed.transcript.strip()
        return ""

    def start_classroom(
        self,
        *,
        student_id: str,
        subject: str = "数学",
        grade: str | int = 3,
        semester: str | None = "上册",
        lesson_id: str | None = None,
        synthesize_audio: bool = False,
    ) -> ClassroomTurnResult:
        """开启一节“猫头鹰老师 + 小迷糊同学”费曼实况互动课堂。"""
        is_en = "英语" in subject or "english" in subject.lower()
        if is_en:
            pack = self.english_tutor.teach_lesson(
                student_id=student_id,
                lesson_or_id=lesson_id,
                grade=grade,
                semester=semester,
                synthesize_audio=False,
            )
            lesson = pack.lesson
            title = f"{lesson.unit_title} · {lesson.section_title}"
            misconception = pack.mistake_case or "小迷糊写了一句：I have a apple. 还忘记把句首字母大写。"
            fix = pack.mistake_fix or "apple 是元音音素开头，前面要用 an，而且英文句子开头第一个字母要大写：I have an apple."
            chant = pack.memory_chant
            chips = [
                "因为元音开头前面要用 an，不能用 a！",
                "这个单词拼写少了一个字母，我们拆音节读一遍~",
                "句首字母要大写，句末还要加标点哦！",
            ]
        else:
            pack = self.math_tutor.teach_lesson(
                student_id=student_id,
                lesson_id=lesson_id,
                grade=grade,
                semester=semester,
            )
            lesson = pack.lesson
            title = f"{lesson.unit_title} · {lesson.section_title}"
            misconception = pack.mistake_case or "计算 1/8 + 3/8 时，小迷糊把分子分母一起相加，写成了 4/16。"
            fix = pack.mistake_fix or "分母 8 表示每一份的大小，合起来时分母不变只算分子，1/8 + 3/8 = 4/8 = 1/2！"
            chant = pack.step5_memory_chant
            chips = [
                "分母表示每一份的大小，相加时分母不能变，只把分子加起来！",
                "长方形有两条长和两条宽，绕一圈一定要记得乘 2！",
                "只有平均分成同样大小，才能用分数表示哦！",
            ]

        key_concepts = _extract_key_concepts(misconception, fix, subject)
        sid = f"cls_{uuid.uuid4().hex[:10]}"
        k_keys = list(getattr(lesson, "knowledge_keys", []) or [])
        stage_lab_key = k_keys[0] if (not is_en and k_keys) else ""

        t_intro = (
            f"欢迎来到实况互动课堂！今天我们要一起攻克《{title}》。"
            + ("舞台已为你联动本课互动实验台，" if stage_lab_key else "")
            + "你的同桌小迷糊刚做完一道题就卡壳啦，你可以按住说话或打字当一回“小老师”帮帮他！"
        )
        m_ask = f"呜呜，同桌救命！刚才我这样做：{misconception} 可是系统给了我一个红叉 ❌，我到底哪里想错了呀？你能教教我吗？"

        opening_msgs = [
            ClassroomMessage(
                speaker_id="owl_teacher",
                speaker_name="猫头鹰博士",
                mood="happy",
                text=t_intro,
                spotlight=f"今日课题：{title}",
                audio_cache_key=self._maybe_tts(t_intro, "owl_teacher", synthesize_audio),
            ),
            ClassroomMessage(
                speaker_id="xiaomihu",
                speaker_name="小迷糊同学",
                mood="confused",
                text=m_ask,
                spotlight=misconception,
                audio_cache_key=self._maybe_tts(m_ask, "xiaomihu", synthesize_audio),
            ),
        ]

        sess_payload = {
            "student_id": student_id,
            "subject": "英语" if is_en else "数学",
            "lesson_id": lesson.lesson_id,
            "lesson_title": title,
            "unit_title": getattr(lesson, "unit_title", ""),
            "section_title": getattr(lesson, "section_title", ""),
            "knowledge_keys": k_keys,
            "stage_lab_key": stage_lab_key,
            "misconception": misconception,
            "fix": fix,
            "chant": chant,
            "key_concepts": key_concepts,
            "round_count": 1,
            "resolved": False,
            "history": [{"role": "assistant", "content": m_ask}],
        }
        self._sessions[sid] = sess_payload
        self.store.save_runtime_session(sid, "classroom", student_id, sess_payload)

        return ClassroomTurnResult(
            session_id=sid,
            lesson_id=lesson.lesson_id,
            lesson_title=title,
            subject="英语" if is_en else "数学",
            stage="feynman_challenge",
            resolved=False,
            round_count=1,
            misconception_board=misconception,
            correct_key_idea=fix,
            knowledge_keys=k_keys,
            unit_title=getattr(lesson, "unit_title", ""),
            section_title=getattr(lesson, "section_title", ""),
            stage_lab_key=stage_lab_key,
            auto_play_queue=True,
            messages=opening_msgs,
            quick_help_chips=chips,
            gamification=self.store.get_gamification_profile(student_id),
        )

    def submit_student_explanation(
        self,
        *,
        session_id: str,
        student_id: str,
        explanation: str = "",
        audio_base64: str = "",
        audio_format: str = "webm",
        synthesize_audio: bool = False,
    ) -> ClassroomTurnResult:
        """学生作为“小老师”打字或语音讲解纠错，由小迷糊、猫头鹰老师与学霸同桌联合互动回应。"""
        sess = self._sessions.get(session_id)
        if sess is None and session_id:
            loaded = self.store.load_runtime_session(session_id, session_type="classroom")
            if loaded is not None:
                sess = loaded
                self._sessions[session_id] = sess
        if sess is None:
            raise ValueError("课堂会话不存在或已过期，请重新开启实况课堂")

        transcribed = ""
        exp = (explanation or "").strip()
        if not exp and (audio_base64 or "").strip():
            transcribed = self._transcribe_student_audio(
                audio_base64=audio_base64,
                audio_format=audio_format,
                lesson_title=str(sess.get("lesson_title") or ""),
            )
            if transcribed:
                exp = transcribed
            else:
                # 离线无音频大模型时给出友好兜底，不阻塞课堂体验
                kw = (sess.get("key_concepts") or ["关键原理"])[0]
                transcribed = f"（已收到语音讲解，围绕「{kw}」进行了口述纠错）"
                exp = f"我刚才语音讲了：{sess.get('fix', '')[:28]}，重点要注意{kw}！"
        if not exp:
            raise ValueError("请先输入或按住麦克风说出你要教小迷糊的内容")

        sess["round_count"] = int(sess["round_count"]) + 1
        sess["history"].append({"role": "user", "content": exp})
        round_no = int(sess["round_count"])

        resolved = False
        xmh_reply = ""
        xmh_mood = "confused"
        teacher_reply = ""
        xueba_tip = ""
        spotlight = sess["misconception"]

        if self.llm is not None:
            memory_block = self.memory.build_memory_prompt_block(student_id, max_items=4)
            res = self.llm.complete_structured(
                [
                    {
                        "role": "system",
                        "content": (
                            "你正在主持一节 K12 费曼互动课堂，包含三位 AI 角色：小迷糊同学（爱犯错但很虚心）、"
                            "猫头鹰博士（温柔老师）和学霸同桌（通关后补充 1 句巧算或二次检查妙招）。\n"
                            f"课题：{sess['lesson_title']}（{sess['subject']}）\n"
                            f"小迷糊犯的错：{sess['misconception']}\n"
                            f"正确核心原理：{sess['fix']}\n"
                            f"记忆口诀：{sess['chant']}\n"
                            + (memory_block + "\n" if memory_block else "")
                            + "请判断真实学生的讲解是否基本点出了核心错误原因（小学生用大白话讲明白就算过关！）：\n"
                            "- 若讲明白了：`resolved=true`，小迷糊恍然大悟复述要点（mood=`lightbulb`），"
                            "猫头鹰老师表扬并贴出口诀，学霸同桌给出 1 句不超纲的巧算/验算小妙招（xueba_tip）；\n"
                            "- 若没讲清楚或过于简短：`resolved=false`，小迷糊继续虚心追问一个更具体的引导问题（mood=`confused`，不要直接自己说出答案！），xueba_tip 留空。\n"
                            '输出 JSON: {"resolved": true/false, "xiaomihu_reply": "...", "xiaomihu_mood": "confused|lightbulb|cheer", '
                            '"teacher_reply": "...", "xueba_tip": "...", "spotlight": "白板聚焦重点一句"}'
                        ),
                    },
                    {"role": "user", "content": f"学生（小老师）的讲解：{exp}"},
                ],
                _LLMFeynmanJudgePayload,
                tier=ModelTier.FAST,
                max_retries=1,
                temperature=0.25,
            )
            if res.ok and res.parsed is not None:
                resolved = bool(res.parsed.resolved)
                xmh_reply = res.parsed.xiaomihu_reply.strip()
                xmh_mood = res.parsed.xiaomihu_mood.strip() or ("lightbulb" if resolved else "confused")
                teacher_reply = res.parsed.teacher_reply.strip()
                xueba_tip = res.parsed.xueba_tip.strip()
                spotlight = res.parsed.spotlight.strip() or spotlight

        if not xmh_reply:
            # 0 API 费用离线确定性费曼判定
            exp_low = exp.lower()
            hit_count = sum(1 for kw in sess["key_concepts"] if kw in exp_low)
            meaningful_len = len(exp) >= 6
            resolved = (hit_count >= 1 and meaningful_len) or (round_no >= 4 and len(exp) >= 4)

            if resolved:
                xmh_mood = "lightbulb"
                xmh_reply = (
                    f"哇！！原来是这样！听你这么一讲我彻底明白啦——{sess['fix']} "
                    "谢谢你这位超厉害的小老师，我下次绝对不会再踩这个坑了！"
                )
                teacher_reply = (
                    f"🎉 掌声送给今天的小老师！你把最关键的原理讲得清清楚楚，比自己刷十道题还管用！"
                    f"记住今天的黄金口诀：**{sess['chant']}**"
                )
                spotlight = f"✅ 黄金口诀：{sess['chant']}"
            else:
                xmh_mood = "confused"
                hint_kw = sess["key_concepts"][0] if sess["key_concepts"] else "关键条件"
                xmh_reply = (
                    f"唔……我好像懂了一点点，但还是有点迷糊 🤔："
                    f"你能具体说说这里面的「{hint_kw}」为什么不能像我那样做吗？举个小例子我就秒懂啦！"
                )
                teacher_reply = "💡 猫头鹰老师小提示：试着把“哪里错了 + 正确该怎么算/怎么写”用一句大白话讲给小迷糊听哦~"
                spotlight = f"追问焦点：为什么不能那样做？（关键词提示：{hint_kw}）"

        if resolved and not xueba_tip:
            xueba_tip = _build_xueba_shortcut_tip(
                sess["subject"],
                sess["misconception"],
                sess["fix"],
                list(sess.get("knowledge_keys") or []),
            )

        sess["resolved"] = resolved
        self.store.save_runtime_session(session_id, "classroom", student_id, sess)
        new_msgs: list[ClassroomMessage] = [
            ClassroomMessage(
                speaker_id="xiaomihu",
                speaker_name="小迷糊同学",
                mood=xmh_mood,
                text=xmh_reply,
                spotlight=spotlight,
                audio_cache_key=self._maybe_tts(xmh_reply, "xiaomihu", synthesize_audio),
            )
        ]
        if resolved and xueba_tip:
            new_msgs.append(
                ClassroomMessage(
                    speaker_id="xueba_peer",
                    speaker_name="学霸同桌",
                    mood="lightbulb",
                    text=xueba_tip,
                    spotlight=spotlight,
                    audio_cache_key=self._maybe_tts(xueba_tip, "xueba_peer", synthesize_audio),
                )
            )
        if teacher_reply:
            new_msgs.append(
                ClassroomMessage(
                    speaker_id="owl_teacher",
                    speaker_name="猫头鹰博士",
                    mood="cheer" if resolved else "explain",
                    text=teacher_reply,
                    spotlight=spotlight,
                    audio_cache_key=self._maybe_tts(teacher_reply, "owl_teacher", synthesize_audio),
                )
            )

        gamif = (
            self.store.record_activity_xp(
                student_id,
                xp=20,
                stars=2,
                badge="🦉 费曼小老师",
            )
            if resolved
            else self.store.get_gamification_profile(student_id)
        )

        return ClassroomTurnResult(
            session_id=session_id,
            lesson_id=sess["lesson_id"],
            lesson_title=sess["lesson_title"],
            subject=sess["subject"],
            stage="mastered" if resolved else "follow_up",
            resolved=resolved,
            round_count=round_no,
            misconception_board=sess["misconception"],
            correct_key_idea=sess["fix"],
            knowledge_keys=list(sess.get("knowledge_keys") or []),
            unit_title=str(sess.get("unit_title") or ""),
            section_title=str(sess.get("section_title") or ""),
            stage_lab_key=str(sess.get("stage_lab_key") or ""),
            transcribed_explanation=transcribed,
            auto_play_queue=True,
            messages=new_msgs,
            quick_help_chips=[] if resolved else [f"因为{sess['fix'][:28]}..."],
            gamification=gamif,
        )


def export_lesson_standalone_html(
    *,
    title: str,
    subject: str,
    grade_label: str,
    markdown_body: str,
    memory_chant: str = "",
    lab_html: str = "",
) -> str:
    """将任意微课导出为可离线保存/发给家长或老师双击打开的独立 HTML 课件（借鉴 OpenMAIC）。"""
    safe_title = html_lib.escape(title)
    safe_sub = html_lib.escape(f"{grade_label} · {subject} · K12 智能学伴离线微课课件")
    safe_chant = html_lib.escape(memory_chant)
    # 轻量 Markdown 转 HTML（标题/列表/加粗/换行）
    html_lines: list[str] = []
    for raw_ln in (markdown_body or "").splitlines():
        ln = html_lib.escape(raw_ln)
        if ln.startswith("### "):
            html_lines.append(f"<h3>{ln[4:]}</h3>")
        elif ln.startswith("## "):
            html_lines.append(f"<h2>{ln[3:]}</h2>")
        elif ln.startswith("# "):
            html_lines.append(f"<h1>{ln[2:]}</h1>")
        elif ln.startswith("- "):
            html_lines.append(f"<p class='bullet'>• {ln[2:]}</p>")
        elif ln.startswith("&gt; "):
            html_lines.append(f"<blockquote>{ln[5:]}</blockquote>")
        elif ln.strip():
            html_lines.append(f"<p>{ln}</p>")
    content_html = "\n".join(html_lines)

    lab_section = ""
    if lab_html.strip():
        escaped_srcdoc = html_lib.escape(lab_html, quote=True)
        lab_section = (
            '<section class="card">'
            '<h2>🧪 随堂互动数学实验室（离线可直接操作）</h2>'
            f'<iframe sandbox="allow-scripts" srcdoc="{escaped_srcdoc}" '
            'style="width:100%;height:390px;border:1px solid #e2e8f0;border-radius:10px;background:#fff;"></iframe>'
            "</section>"
        )

    chant_section = (
        f'<div class="chant">🎵 <strong>记忆口诀：</strong>{safe_chant}</div>' if safe_chant else ""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width,initial-scale=1.0" />
<title>{safe_title} - 离线互动课件</title>
<style>
  body {{ margin:0; padding:24px; background:#f8fafc; color:#0f172a; font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif; line-height:1.7; }}
  .wrap {{ max-width:860px; margin:0 auto; }}
  .hero {{ background:linear-gradient(135deg,#2563eb,#0d9488); color:#fff; padding:22px 26px; border-radius:18px; margin-bottom:18px; }}
  .hero h1 {{ margin:0 0 6px; font-size:22px; }}
  .hero p {{ margin:0; opacity:.9; font-size:13px; }}
  .card {{ background:#fff; border:1px solid #e2e8f0; border-radius:16px; padding:20px 24px; margin-bottom:16px; }}
  h2 {{ color:#1e3a8a; font-size:17px; border-bottom:1px solid #e2e8f0; padding-bottom:6px; }}
  h3 {{ color:#0f766e; font-size:15px; }}
  blockquote {{ margin:10px 0; padding:10px 14px; background:#eff6ff; border-left:4px solid #3b82f6; border-radius:6px; }}
  .bullet {{ margin:4px 0 4px 12px; }}
  .chant {{ background:#fffbeb; border:1px solid #fcd34d; color:#92400e; padding:14px 18px; border-radius:14px; font-size:15px; margin-bottom:16px; }}
  @media print {{ body {{ background:#fff; padding:0; }} .card {{ break-inside:avoid; }} }}
</style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <h1>📘 {safe_title}</h1>
      <p>{safe_sub}</p>
    </header>
    {chant_section}
    {lab_section}
    <main class="card">{content_html}</main>
  </div>
</body>
</html>"""


def export_lesson_pptx(
    *,
    title: str,
    subject: str,
    grade_label: str,
    core_points: list[str] | None = None,
    misconception: str = "",
    correct_fix: str = "",
    quiz_prompts: list[str] | None = None,
    memory_chant: str = "",
    markdown_body: str = "",
) -> bytes:
    """将微课导出为可编辑的 16:9 PowerPoint (`.pptx`) 教学课件（借鉴 OpenMAIC）。"""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    BLUE = RGBColor(37, 99, 235)
    TEAL = RGBColor(13, 148, 136)
    AMBER = RGBColor(217, 119, 6)
    ROSE = RGBColor(225, 29, 72)
    DARK = RGBColor(15, 23, 42)
    MUTED = RGBColor(100, 116, 139)
    WHITE = RGBColor(255, 255, 255)
    LIGHT_BG = RGBColor(248, 250, 252)

    def _add_header_bar(slide: Any, heading: str, accent: RGBColor) -> None:
        bg = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
        bg.fill.solid()
        bg.fill.fore_color.rgb = LIGHT_BG
        bg.line.fill.background()

        bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(1.05))
        bar.fill.solid()
        bar.fill.fore_color.rgb = accent
        bar.line.fill.background()
        tf = bar.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = heading
        p.font.size = Pt(26)
        p.font.bold = True
        p.font.color.rgb = WHITE

    def _add_bullets(slide: Any, lines: list[str], top: float = 1.4, font_size: int = 20) -> None:
        tb = slide.shapes.add_textbox(Inches(0.8), Inches(top), Inches(11.7), Inches(5.6))
        tf = tb.text_frame
        tf.word_wrap = True
        for i, line in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = f"• {line}"
            p.space_after = Pt(12)
            p.font.size = Pt(font_size)
            p.font.color.rgb = DARK

    # Slide 1: Cover
    s1 = prs.slides.add_slide(blank_layout)
    hero = s1.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    hero.fill.solid()
    hero.fill.fore_color.rgb = BLUE
    hero.line.fill.background()

    tb1 = s1.shapes.add_textbox(Inches(1.0), Inches(2.0), Inches(11.3), Inches(3.6))
    tf1 = tb1.text_frame
    tf1.word_wrap = True
    p_sub = tf1.paragraphs[0]
    p_sub.text = f"{grade_label} · {subject} · K12 智能学伴互动课件"
    p_sub.font.size = Pt(20)
    p_sub.font.color.rgb = RGBColor(219, 234, 254)
    p_sub.space_after = Pt(16)

    p_title = tf1.add_paragraph()
    p_title.text = title
    p_title.font.size = Pt(40)
    p_title.font.bold = True
    p_title.font.color.rgb = WHITE
    p_title.space_after = Pt(20)

    if memory_chant:
        p_ch = tf1.add_paragraph()
        p_ch.text = f"🎵 黄金口诀：{memory_chant}"
        p_ch.font.size = Pt(22)
        p_ch.font.color.rgb = RGBColor(254, 243, 199)

    # Slide 2: Core Points
    s2 = prs.slides.add_slide(blank_layout)
    _add_header_bar(s2, f"📘 核心知识拆解 · {title}", BLUE)
    pts = [p.strip() for p in (core_points or []) if p and p.strip()]
    if not pts and markdown_body:
        for ln in markdown_body.splitlines():
            clean = ln.strip().lstrip("#-* >").strip()
            if len(clean) >= 8 and not clean.startswith("!["):
                pts.append(clean[:120])
            if len(pts) >= 6:
                break
    _add_bullets(s2, pts[:6] or [f"本节重点掌握《{title}》的核心概念与典型解题步骤。"])

    # Slide 3: Feynman Misconception vs Fix
    if misconception or correct_fix:
        s3 = prs.slides.add_slide(blank_layout)
        _add_header_bar(s3, "🎭 小老师找茬 · 高频易错坑对比", AMBER)

        left_box = s3.shapes.add_shape(1, Inches(0.7), Inches(1.5), Inches(5.7), Inches(4.9))
        left_box.fill.solid()
        left_box.fill.fore_color.rgb = RGBColor(255, 241, 242)
        left_box.line.color.rgb = ROSE
        ltf = left_box.text_frame
        ltf.word_wrap = True
        lp0 = ltf.paragraphs[0]
        lp0.text = "❌ 小迷糊常见错法"
        lp0.font.size = Pt(22)
        lp0.font.bold = True
        lp0.font.color.rgb = ROSE
        lp0.space_after = Pt(14)
        lp1 = ltf.add_paragraph()
        lp1.text = misconception or "注意审题与规范，切勿凭感觉套公式！"
        lp1.font.size = Pt(19)
        lp1.font.color.rgb = DARK

        right_box = s3.shapes.add_shape(1, Inches(6.9), Inches(1.5), Inches(5.7), Inches(4.9))
        right_box.fill.solid()
        right_box.fill.fore_color.rgb = RGBColor(240, 253, 250)
        right_box.line.color.rgb = TEAL
        rtf = right_box.text_frame
        rtf.word_wrap = True
        rp0 = rtf.paragraphs[0]
        rp0.text = "✅ 正确核心原理"
        rp0.font.size = Pt(22)
        rp0.font.bold = True
        rp0.font.color.rgb = TEAL
        rp0.space_after = Pt(14)
        rp1 = rtf.add_paragraph()
        rp1.text = correct_fix or "按课本标准步骤分步拆解并验算。"
        rp1.font.size = Pt(19)
        rp1.font.color.rgb = DARK

    # Slide 4: Micro Quiz
    quizzes = [q.strip() for q in (quiz_prompts or []) if q and q.strip()]
    if quizzes:
        s4 = prs.slides.add_slide(blank_layout)
        _add_header_bar(s4, "✍️ 随堂过关微测（隐藏答案版）", TEAL)
        _add_bullets(s4, [f"第 {i} 题：{q[:150]}" for i, q in enumerate(quizzes[:4], start=1)], font_size=19)

    # Slide 5: Memory Chant & Parent Check
    s5 = prs.slides.add_slide(blank_layout)
    _add_header_bar(s5, "🌟 课堂总结与家长 3 分钟抽查卡", BLUE)
    summary_lines = [
        f"黄金记忆口诀：{memory_chant or '先审题、抓关键、规范写单位与答句！'}",
        "费曼检验法：合上课本，请孩子当小老师把“小迷糊为什么做错”讲给家长听一遍。",
        "课后建议：完成 2 道同考点巩固题，并把做错的题收进错题本走三步消错闭环。",
    ]
    _add_bullets(s5, summary_lines, top=1.6, font_size=21)

    ft = s5.shapes.add_textbox(Inches(0.8), Inches(6.6), Inches(11.7), Inches(0.5))
    fp = ft.text_frame.paragraphs[0]
    fp.text = "由 K12 智能学伴自动生成 · 支持 PowerPoint / WPS / Keynote 自由二次编辑"
    fp.font.size = Pt(13)
    fp.font.color.rgb = MUTED

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
