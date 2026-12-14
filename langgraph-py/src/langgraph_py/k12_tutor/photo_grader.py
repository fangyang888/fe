"""k12_tutor 拍照批改纸质试卷 / 作业本引擎（PhotoPaperGrader · PLAN_OPTIMIZATION 3.1）。

核心闭环：
1. 接收作业/试卷照片（base64 Data URL 或原始图片字节）+ 学科/年级上下文；
2. 有视觉 LLM 时调用 `llm.complete_structured`（OpenAI 兼容 `image_url` 内容块，适配免费 Gemini Vision / Qwen-VL）
   拆解出每道题的题干、学生手写答案、题型、知识点与识别置信度；
3. **确定性双重防线**：
   - 所有数学计算题自动调用 `math_verifier.safe_eval_math_expr` 校验标准答案（绝不盲信 VLM 心算）；
   - 任意识别置信度 `< 0.85` 自动标记 `needs_human_review=True`，提示家长/老师确认手写答案后再一键入库；
4. 离线/无 VLM 时支持从 `ocr_hint_text` 确定性解析手写算式（如 `1) 1/8 + 3/8 = 4/16`）或返回可编辑模板，
   保证 0 API 费用离线单测与本地演示丝滑可用；
5. 一键送入 `K12PaperGrader` 完成确定性判分 → 自动入错题本 → 更新 EMA 掌握度 → 提炼 L2 学习画像！
"""

from __future__ import annotations

import base64
import re
from typing import Any
import uuid

from pydantic import BaseModel, Field

from .english_knowledge_map import PrimaryEnglishKnowledgeMap, get_default_english_knowledge_map
from .knowledge_map import PrimaryMathKnowledgeMap, get_default_knowledge_map
from .learner_memory import LearnerMemoryManager
from .llm import BaseK12LLM, ModelTier
from .math_verifier import safe_eval_math_expr
from .paper_grader import K12PaperGrader
from .schemas import ExamGradingReport, ExamPaper, ExamQuestion, K12QuestionType
from .store import K12StudyStore

CONFIDENCE_REVIEW_THRESHOLD = 0.85

_SIMPLE_EQ_LINE_RE = re.compile(
    r"^\s*(?:第?\s*(\d+)\s*[题.、)）:]\s*)?(.+?)\s*=\s*([^\n]+?)\s*$"
)


class RecognizedQuestionItem(BaseModel):
    """VLM/OCR 从纸质作业照片中拆出的单道题目与手写答案。"""

    seq_no: int = Field(ge=1)
    question_type: K12QuestionType = K12QuestionType.CALCULATION
    prompt: str
    student_handwriting: str = ""
    exact_answer: str | None = None
    verify_expr: str | None = None
    require_unit: str | None = None
    knowledge_keys: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    needs_human_review: bool = False
    review_note: str = ""


class _VisionExtractPayload(BaseModel):
    paper_title: str = "拍照作业批改"
    subject: str = "数学"
    questions: list[RecognizedQuestionItem] = Field(default_factory=list)


class PhotoRecognitionResult(BaseModel):
    """拍照拆题结果（可直接给前端预览编辑，也可直接送入 `K12PaperGrader`）。"""

    paper: ExamPaper
    student_answers: dict[str, str] = Field(default_factory=dict)
    items: list[RecognizedQuestionItem] = Field(default_factory=list)
    needs_human_review: bool = False
    recognition_source: str = "vision_llm"
    recognition_provider: str = ""
    recognition_model: str = ""
    verification_notes: list[str] = Field(default_factory=list)


class PhotoGradeOutcome(BaseModel):
    """拍照识别 + 自动批改完整结果包。"""

    recognition: PhotoRecognitionResult
    report: ExamGradingReport
    new_facts_count: int = 0


def normalize_image_data_url(image_data: str | bytes, mime_type: str = "image/jpeg") -> str:
    """将 base64 字符串 / Data URL / 原始图片字节统一转为标准 `data:image/...;base64,...`。"""
    if isinstance(image_data, bytes):
        b64 = base64.b64encode(image_data).decode("ascii")
        return f"data:{mime_type};base64,{b64}"
    raw = (image_data or "").strip()
    if not raw:
        return ""
    if raw.startswith("data:image/"):
        return raw
    return f"data:{mime_type};base64,{raw}"


class PhotoPaperGrader:
    """纸质试卷 / 作业本拍照拆题与自动批改器。"""

    def __init__(
        self,
        *,
        grader: K12PaperGrader,
        llm: BaseK12LLM | None = None,
        store: K12StudyStore | None = None,
        memory: LearnerMemoryManager | None = None,
        knowledge_map: PrimaryMathKnowledgeMap | None = None,
        english_knowledge_map: PrimaryEnglishKnowledgeMap | None = None,
    ) -> None:
        self.grader = grader
        self.llm = llm
        self.store = store
        self.memory = memory or (LearnerMemoryManager(store, llm=llm) if store is not None else None)
        self.math_km = knowledge_map or get_default_knowledge_map()
        self.en_km = english_knowledge_map or get_default_english_knowledge_map()

    def _infer_topic_keys(self, text: str, subject: str) -> list[str]:
        low = (text or "").lower()
        if "英语" in subject or "english" in subject.lower():
            for k, meta in self.en_km.topics.items():
                if any(kw.lower() in low for kw in meta.keywords):
                    return [k]
            return ["en_02_letters_phonics"]
        if "/" in text or "分数" in text:
            return ["08_分数加减法"]
        if any(k in text for k in ("周长", "长方形", "正方形")):
            return ["18_平面图形与周长"]
        if any(k in text for k in ("面积", "平方")):
            return ["19_平面图形面积"]
        if any(k in text for k in ("时", "分", "秒", "经过")):
            return ["16_时间与时刻"]
        for k, meta in self.math_km.topics.items():
            if any(kw.lower() in low for kw in meta.keywords):
                return [k]
        return ["02_加法和减法"]

    def _parse_offline_text_lines(
        self,
        ocr_hint_text: str,
        *,
        subject: str,
    ) -> list[RecognizedQuestionItem]:
        """离线确定性解析手写文本/算式行（如 `1) 1/8 + 3/8 = 4/16` 或英语 `1. apple = aple`）。"""
        lines = [ln.strip() for ln in (ocr_hint_text or "").splitlines() if ln.strip()]
        items: list[RecognizedQuestionItem] = []
        is_en = "英语" in subject or "english" in subject.lower()

        for idx, line in enumerate(lines, start=1):
            m = _SIMPLE_EQ_LINE_RE.match(line)
            if m and not is_en:
                seq = int(m.group(1)) if m.group(1) else idx
                lhs = m.group(2).strip()
                rhs = m.group(3).strip()
                expr = lhs.replace("×", "*").replace("÷", "/").replace("＋", "+").replace("－", "-")
                ev = safe_eval_math_expr(expr)
                items.append(
                    RecognizedQuestionItem(
                        seq_no=seq,
                        question_type=K12QuestionType.CALCULATION,
                        prompt=f"计算：{lhs} = （ ）",
                        student_handwriting=rhs,
                        exact_answer=ev.exact_str if ev.ok else None,
                        verify_expr=expr if ev.ok else None,
                        knowledge_keys=self._infer_topic_keys(lhs, subject),
                        confidence=0.95 if ev.ok else 0.72,
                        needs_human_review=not ev.ok,
                        review_note="" if ev.ok else "未能自动求值，请复核标准答案",
                    )
                )
            elif m and is_en:
                seq = int(m.group(1)) if m.group(1) else idx
                lhs = m.group(2).strip()
                rhs = m.group(3).strip()
                items.append(
                    RecognizedQuestionItem(
                        seq_no=seq,
                        question_type=K12QuestionType.DICTATION,
                        prompt=f"拼写/填空：{lhs}",
                        student_handwriting=rhs,
                        exact_answer=lhs.split("(")[0].strip(),
                        knowledge_keys=self._infer_topic_keys(lhs, subject),
                        confidence=0.9,
                        needs_human_review=False,
                    )
                )
            else:
                items.append(
                    RecognizedQuestionItem(
                        seq_no=idx,
                        question_type=K12QuestionType.WORD_PROBLEM if not is_en else K12QuestionType.READING_WRITING,
                        prompt=line,
                        student_handwriting="",
                        knowledge_keys=self._infer_topic_keys(line, subject),
                        confidence=0.7,
                        needs_human_review=True,
                        review_note="未检测到“题干=手写答案”格式，请确认手写内容",
                    )
                )
        return items

    def recognize_photo(
        self,
        *,
        student_id: str = "demo_xiaoming",
        subject: str = "数学",
        grade: str = "小学三年级上册",
        image_data: str | bytes = "",
        mime_type: str = "image/jpeg",
        ocr_hint_text: str = "",
        paper_title: str = "",
        reference_paper: ExamPaper | None = None,
    ) -> PhotoRecognitionResult:
        """识别作业/打印试卷照片中的题目与手写答案，并用 SymPy 确定性核验数学答案。"""
        data_url = normalize_image_data_url(image_data, mime_type=mime_type)
        items: list[RecognizedQuestionItem] = []
        title = (
            paper_title.strip()
            or (reference_paper.title if reference_paper is not None else "")
            or f"{grade}{subject}拍照作业批改"
        )
        source = "offline_parser"
        rec_provider = ""
        rec_model = ""
        notes: list[str] = []

        ref_by_seq: dict[int, ExamQuestion] = {}
        if reference_paper is not None:
            for rq in reference_paper.questions:
                ref_by_seq[rq.seq_no] = rq

        if self.llm is not None and data_url:
            ref_block = ""
            if reference_paper is not None and reference_paper.questions:
                ref_lines = [
                    f"第 {rq.seq_no} 题（{rq.question_type.value}）：{rq.prompt}"
                    for rq in sorted(reference_paper.questions, key=lambda x: x.seq_no)
                ]
                ref_block = (
                    "\n\n【本页对应的打印原卷题单（请严格按题号对齐提取学生手写答案，未作答的题目 student_handwriting 填 \"\"）】：\n"
                    + "\n".join(ref_lines)
                )

            sys_prompt = (
                "你是资深中小学纸质试卷与作业本拍照识题助手。请仔细查看照片（支持打印试卷手写答题及手抄作业本），"
                "按题号顺序完整拆出每一道题的题干与学生手写答案，严格输出纯 JSON：\n"
                "{\n"
                '  "paper_title": "作业或试卷标题",\n'
                f'  "subject": "{subject}",\n'
                '  "questions": [\n'
                "    {\n"
                '      "seq_no": 1,\n'
                '      "question_type": "calculation|fill_blank|choice|word_problem|dictation|sentence_order|reading_writing",\n'
                '      "prompt": "完整题目文本（若为选择题请保留选项）",\n'
                '      "student_handwriting": "学生手写的原始答案（完整保留算式/单位/答句或原始拼写错误，绝不要替学生改正！空白填 \"\"）",\n'
                '      "exact_answer": "标准答案（简答题可为空）",\n'
                '      "verify_expr": "数学可计算表达式如 1/8 + 3/8 或 (6+4)*2（非数学题为空）",\n'
                '      "require_unit": "单位要求如 厘米（没有则 null）",\n'
                '      "knowledge_keys": ["匹配知识点key"],\n'
                '      "confidence": 0.92\n'
                "    }\n"
                "  ]\n"
                "}\n"
                "注意：手写涂改、字迹模糊或难以辨认的题目请诚实给较低 confidence（< 0.85），切勿臆造或替学生纠错。"
            )
            user_blocks: list[dict[str, Any]] = [
                {
                    "type": "text",
                    "text": (
                        f"学科：{subject}；年级：{grade}。"
                        + (f"家长补充文字：{ocr_hint_text}" if ocr_hint_text.strip() else "请识别图片中的全部题目与手写答案。")
                        + ref_block
                    ),
                },
                {"type": "image_url", "image_url": {"url": data_url}},
            ]
            res = self.llm.complete_structured(
                [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_blocks},
                ],
                _VisionExtractPayload,
                tier=ModelTier.STRONG,
                max_retries=1,
                temperature=0.1,
                max_tokens=4096,
            )
            if res.ok and res.parsed is not None and res.parsed.questions:
                source = "vision_llm"
                rec_provider = res.provider
                rec_model = res.model
                title = paper_title.strip() or (reference_paper.title if reference_paper else "") or res.parsed.paper_title or title
                items = list(res.parsed.questions)
            else:
                notes.append(f"视觉模型解析降级：{res.error or '返回空列表'}")
                if ocr_hint_text.strip():
                    items = self._parse_offline_text_lines(ocr_hint_text, subject=subject)
        elif ocr_hint_text.strip():
            items = self._parse_offline_text_lines(ocr_hint_text, subject=subject)

        # 若既无视觉模型也未提供文字提示，返回演示样例便于家长直接编辑体验
        if not items:
            source = "offline_demo_template"
            notes.append("当前为离线引擎模式（未开启视觉 LLM），已载入可编辑手写作业样例，你可以修改题目/手写答案后一键批改。")
            if "英语" in subject or "english" in subject.lower():
                items = [
                    RecognizedQuestionItem(
                        seq_no=1,
                        question_type=K12QuestionType.DICTATION,
                        prompt="看图/听写单词：铅笔",
                        student_handwriting="penci",
                        exact_answer="pencil",
                        knowledge_keys=["en_02_letters_phonics"],
                        confidence=0.92,
                    ),
                    RecognizedQuestionItem(
                        seq_no=2,
                        question_type=K12QuestionType.SENTENCE_ORDER,
                        prompt="连词成句：name / is / My / Sarah (.)",
                        student_handwriting="My name is Sarah.",
                        exact_answer="My name is Sarah.",
                        knowledge_keys=["en_09_be_verb"],
                        confidence=0.96,
                    ),
                ]
            else:
                items = [
                    RecognizedQuestionItem(
                        seq_no=1,
                        question_type=K12QuestionType.CALCULATION,
                        prompt="计算：1/8 + 3/8 = （ ）",
                        student_handwriting="4/16",
                        exact_answer="1/2",
                        verify_expr="1/8 + 3/8",
                        knowledge_keys=["08_分数加减法"],
                        confidence=0.94,
                    ),
                    RecognizedQuestionItem(
                        seq_no=2,
                        question_type=K12QuestionType.CALCULATION,
                        prompt="长 6 厘米、宽 4 厘米的长方形，周长是多少厘米？",
                        student_handwriting="20",
                        exact_answer="20厘米",
                        verify_expr="(6 + 4) * 2",
                        require_unit="厘米",
                        knowledge_keys=["18_平面图形与周长"],
                        confidence=0.81,
                        needs_human_review=True,
                        review_note="手写答案疑似漏写单位，请家长确认是否漏写“厘米”",
                    ),
                ]

        # SymPy 确定性复算校验 + 置信度门槛检查
        questions: list[ExamQuestion] = []
        student_answers: dict[str, str] = {}
        any_review = False

        for idx, it in enumerate(items, start=1):
            ref_q = ref_by_seq.get(it.seq_no) or ref_by_seq.get(idx)
            it.seq_no = idx
            if ref_q is not None:
                it.question_type = ref_q.question_type
                it.prompt = ref_q.prompt
                if ref_q.exact_answer:
                    it.exact_answer = ref_q.exact_answer
                if ref_q.require_unit:
                    it.require_unit = ref_q.require_unit
                if ref_q.knowledge_keys:
                    it.knowledge_keys = list(ref_q.knowledge_keys)
            if not it.knowledge_keys:
                it.knowledge_keys = self._infer_topic_keys(it.prompt, subject)
            if it.confidence < CONFIDENCE_REVIEW_THRESHOLD:
                it.needs_human_review = True
                if not it.review_note:
                    it.review_note = f"手写识别置信度较低 ({it.confidence:.2f} < {CONFIDENCE_REVIEW_THRESHOLD})，请核对"

            if it.verify_expr and "英语" not in subject and ref_q is None:
                ev = safe_eval_math_expr(it.verify_expr)
                if ev.ok and ev.exact_str:
                    expected_str = f"{ev.exact_str}{it.require_unit}" if it.require_unit else ev.exact_str
                    if it.exact_answer and it.exact_answer.strip() != expected_str:
                        notes.append(
                            f"第 {idx} 题 SymPy 自动纠偏标答：`{it.exact_answer}` → `{expected_str}`"
                        )
                    it.exact_answer = expected_str
                else:
                    it.needs_human_review = True
                    notes.append(f"第 {idx} 题表达式 `{it.verify_expr}` 验算失败，标记人工复核")

            if it.needs_human_review:
                any_review = True

            qid = ref_q.question_id if ref_q is not None else f"photo_q{idx}"
            max_sc = (
                ref_q.max_score
                if ref_q is not None
                else (10.0 if it.question_type in (K12QuestionType.WORD_PROBLEM, K12QuestionType.READING_WRITING) else 5.0)
            )
            questions.append(
                ExamQuestion(
                    question_id=qid,
                    seq_no=idx,
                    question_type=it.question_type,
                    prompt=it.prompt,
                    max_score=max_sc,
                    knowledge_keys=it.knowledge_keys,
                    source_doc_ids=list(ref_q.source_doc_ids) if ref_q is not None else [],
                    exact_answer=it.exact_answer,
                    require_simplified=ref_q.require_simplified if ref_q is not None else True,
                    require_unit=it.require_unit,
                    rubric_steps=list(ref_q.rubric_steps) if ref_q is not None else [],
                    reference_solution=ref_q.reference_solution if ref_q is not None else "",
                    accepted_answers=list(ref_q.accepted_answers) if ref_q is not None else [],
                    audio_script=ref_q.audio_script if ref_q is not None else None,
                    visual_diagram=dict(ref_q.visual_diagram) if ref_q is not None else {},
                )
            )
            student_answers[qid] = it.student_handwriting

        paper = ExamPaper(
            paper_id=reference_paper.paper_id if reference_paper is not None else f"photo_{uuid.uuid4().hex[:10]}",
            title=title,
            student_id=student_id,
            grade=grade,
            subject=subject,
            questions=questions,
            student_answers=student_answers,
        )
        return PhotoRecognitionResult(
            paper=paper,
            student_answers=student_answers,
            items=items,
            needs_human_review=any_review,
            recognition_source=source,
            recognition_provider=rec_provider,
            recognition_model=rec_model,
            verification_notes=notes,
        )

    def recognize_and_grade(
        self,
        *,
        student_id: str = "demo_xiaoming",
        subject: str = "数学",
        grade: str = "小学三年级上册",
        image_data: str | bytes = "",
        mime_type: str = "image/jpeg",
        ocr_hint_text: str = "",
        paper_title: str = "",
        reference_paper: ExamPaper | None = None,
        auto_save: bool = True,
    ) -> PhotoGradeOutcome:
        """一步完成：拍照拆题 → SymPy 验算标答 → 全量改卷入错题本 → 提炼 L2 学习画像。"""
        rec = self.recognize_photo(
            student_id=student_id,
            subject=subject,
            grade=grade,
            image_data=image_data,
            mime_type=mime_type,
            ocr_hint_text=ocr_hint_text,
            paper_title=paper_title,
            reference_paper=reference_paper,
        )
        rec.paper.student_answers = dict(rec.student_answers)
        report = self.grader.grade_paper(
            rec.paper,
            auto_save=auto_save,
        )
        new_facts_count = 0
        if auto_save and self.memory is not None:
            new_facts = self.memory.distill_from_grading_report(report)
            new_facts_count = len(new_facts)
        if auto_save and self.store is not None:
            self.store.record_activity_xp(student_id, xp=15, stars=1, badge="📸 拍照批改达人")
        return PhotoGradeOutcome(
            recognition=rec,
            report=report,
            new_facts_count=new_facts_count,
        )
