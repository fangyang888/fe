"""k12_tutor GitHub 开源高质量题库一键冷启动同步器（0 LLM API 费用）。

支持从公开合规开源仓库自动拉取、清洗 LaTeX/格式、按年级/地区/赛道精准打标并写入 `k12_exemplars.db`：
1. `cmath`（`XiaoMi/cmath`，CC-BY-4.0）：中国小学 1~6 年级数学应用题（自带精确年级标注，校内同步 `school_sync`）；
2. `tal_scq5k`（`math-eval/TAL-SCQ5K`）：好未来开源中小学竞赛/奥数选择题（筛选小学 1~6 年级真题，自动提取希望杯/创新杯/迎春杯等来源与省市地区，打标 `olympiad_math`）；
3. `olympiad_md`（`vastxie/Elementary-Mathematical-Olympiad`）：1~6 年级小学奥数分专题例题与习题（过滤缺图题，打标 `olympiad_math`）；
4. `english_ket`（内置零版权风险小学竞赛英语 / 剑桥 KET 精选母题集）：覆盖 3~6 年级高频语法陷阱、交际应答、连词成句与阅读判断（打标 `olympiad_english`）。

命令行用法：
    uv run python -m langgraph_py.k12_tutor.open_exemplar_sync
    uv run python -m langgraph_py.k12_tutor.open_exemplar_sync --sources cmath tal_scq5k
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import time
from typing import Any, Sequence
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from .exemplar_bank import (
    DEFAULT_REGION,
    TRACK_OLYMPIAD_ENGLISH,
    TRACK_OLYMPIAD_MATH,
    TRACK_SCHOOL_SYNC,
    ExamExemplar,
    ExemplarBank,
    infer_region_from_text,
    strip_leading_question_number,
)
from .paper_grader import DEFAULT_K12_KB_DIR
from .schemas import K12QuestionType

CMATH_DEV_URL = "https://raw.githubusercontent.com/XiaoMi/cmath/main/datasets/cmath_dev.jsonl"
TAL_TRAIN_URL = (
    "https://raw.githubusercontent.com/math-eval/TAL-SCQ5K/main/"
    "ch_single_choice_constructed_5K/ch_single_choice_train_3K.jsonl"
)
TAL_TEST_URL = (
    "https://raw.githubusercontent.com/math-eval/TAL-SCQ5K/main/"
    "ch_single_choice_constructed_5K/ch_single_choice_test_2K.jsonl"
)
OLYMPIAD_MD_BASE = "https://raw.githubusercontent.com/vastxie/Elementary-Mathematical-Olympiad/master"
OLYMPIAD_GRADE_FILES: tuple[tuple[int, str], ...] = (
    (1, "01-一年级.md"),
    (2, "02-二年级.md"),
    (3, "03-三年级.md"),
    (4, "04-四年级.md"),
    (5, "05-五年级.md"),
    (6, "06-六年级.md"),
)

ALL_OPEN_SOURCES: tuple[str, ...] = ("cmath", "tal_scq5k", "olympiad_md", "english_ket")

_CN_GRADE_MAP = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}
_HIGH_SCHOOL_EXCLUDE_KWS: tuple[str, ...] = (
    "初一", "初二", "初三", "初中", "七年级", "八年级", "九年级",
    "高一", "高二", "高三", "高中", "中考", "高考",
    "二次函数", "一元二次", "抛物线", "三角函数", "sin", "cos", "tan",
    "导数", "向量", "复数", "椭圆", "双曲线", "对数", "log_", "极限",
    "全等三角形", "相似三角形", "反比例函数", "勾股定理", "根号", "\\sqrt",
)
_PRIMARY_COMPETITION_KWS: tuple[str, ...] = (
    "小学", "一年级", "二年级", "三年级", "四年级", "五年级", "六年级",
    "小高", "小中", "小低", "希望杯", "华杯赛", "迎春杯", "创新杯",
    "走美", "中环杯", "小机灵", "亚太杯", "鹏程杯", "思维100", "袋鼠",
)
_MISSING_IMAGE_KWS: tuple[str, ...] = ("![", "如图所示", "如图", "下图", "右图", "左图", "图中阴影", "见图")


class OpenSourceSyncItemResult(BaseModel):
    source: str
    fetched_count: int = 0
    added_count: int = 0
    skipped_duplicate_count: int = 0
    filtered_out_count: int = 0
    error: str = ""


class OpenSourceSyncSummary(BaseModel):
    kb_dir: str
    sources: list[OpenSourceSyncItemResult] = Field(default_factory=list)
    total_added: int = 0
    total_duplicates: int = 0
    bank_total_after: int = 0


def clean_latex_math_text(raw: str) -> str:
    """将 TAL-SCQ5K 等开源题库中的 LaTeX 数学标记清洗为适合中国小学生阅读的规范文本。"""
    s = (raw or "").strip()
    if not s:
        return ""
    s = s.replace("$$", "").replace("$", "")
    # 替换常见分式 \frac{a}{b} / \dfrac{a}{b} -> a/b
    for _ in range(3):
        new_s = re.sub(r"\\d?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"\1/\2", s)
        if new_s == s:
            break
        s = new_s
    replacements = (
        (r"\times", "×"),
        (r"\div", "÷"),
        (r"\cdot", "·"),
        (r"\pm", "±"),
        (r"\leqslant", "≤"),
        (r"\leq", "≤"),
        (r"\geqslant", "≥"),
        (r"\geq", "≥"),
        (r"\neq", "≠"),
        (r"\approx", "≈"),
        (r"\pi", "π"),
        (r"\cdots", "……"),
        (r"\dots", "……"),
        (r"\ldots", "……"),
        (r"^{\circ}", "°"),
        (r"\circ", "°"),
        (r"\triangle", "△"),
        (r"\angle", "∠"),
        (r"\parallel", "∥"),
        (r"\perp", "⊥"),
        (r"\%", "%"),
        (r"\left", ""),
        (r"\right", ""),
        (r"\,", " "),
        (r"\;", " "),
        (r"\!", ""),
        ("``", "“"),
        ("''", "”"),
    )
    for old, new in replacements:
        s = s.replace(old, new)
    s = re.sub(r"\\text\s*\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\mathrm\s*\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _infer_tal_grade(source_text: str, problem_text: str) -> int | None:
    combined = f"{source_text} {problem_text}"
    m_cn = re.search(r"([一二三四五六])年级", combined)
    if m_cn:
        return _CN_GRADE_MAP[m_cn.group(1)]
    m_num = re.search(r"(?:^|[^0-9])([1-6])年级", combined)
    if m_num:
        return int(m_num.group(1))
    if "小低" in combined or "小学低年级" in combined:
        return 2
    if "小中" in combined or "小学中年级" in combined:
        return 4
    if "小高" in combined or "小学高年级" in combined or "小升初" in combined:
        return 6
    return None


def parse_cmath_jsonl_lines(lines: Sequence[str], *, max_items: int = 800) -> tuple[list[ExamExemplar], int]:
    """解析 `XiaoMi/cmath` 的 JSONL 行列表为校内同步母题。"""
    exemplars: list[ExamExemplar] = []
    filtered = 0
    for idx, line in enumerate(lines, start=1):
        s = (line or "").strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except Exception:
            filtered += 1
            continue
        prompt = strip_leading_question_number(str(obj.get("input") or "").strip())
        if len(prompt) < 8:
            filtered += 1
            continue
        raw_grade = obj.get("grade")
        try:
            g_num = max(1, min(6, int(raw_grade)))
        except Exception:
            g_num = 3
        golden = str(obj.get("golden") or "").strip() or None
        steps = int(obj.get("reasoning_step") or 1)
        diff = "easy" if steps <= 1 else ("standard" if steps == 2 else "challenge")
        exemplars.append(
            ExamExemplar(
                subject="数学",
                grade_num=g_num,
                semester="全一册",
                unit_hint=f"小学{g_num}年级应用题",
                region=DEFAULT_REGION,
                track=TRACK_SCHOOL_SYNC,
                question_type=K12QuestionType.WORD_PROBLEM,
                prompt=prompt,
                exact_answer=golden,
                difficulty=diff,
                trap_type=f"{steps}步数量关系建模（CMATH 小学{g_num}年级基准题）",
                source_file="github:XiaoMi/cmath",
                source_page=idx,
                source_kind="jsonl",
                quality_score=0.92,
            )
        )
        if len(exemplars) >= max_items:
            break
    return exemplars, filtered


def parse_tal_scq5k_jsonl_lines(
    lines: Sequence[str],
    *,
    source_label: str = "github:math-eval/TAL-SCQ5K",
    max_items: int = 1200,
) -> tuple[list[ExamExemplar], int]:
    """解析好未来 `TAL-SCQ5K-CN` JSONL，精准筛选小学 1~6 年级无缺图奥数竞赛真题并提取地区与考点。"""
    exemplars: list[ExamExemplar] = []
    filtered = 0
    diff_map = {"0": "easy", "1": "standard", "2": "challenge"}

    for idx, line in enumerate(lines, start=1):
        s = (line or "").strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except Exception:
            filtered += 1
            continue

        src_list = [str(x).strip() for x in (obj.get("competition_source_list") or []) if str(x).strip()]
        src_joined = "；".join(src_list)
        raw_problem = str(obj.get("problem") or "").strip()
        combined_raw = f"{src_joined}\n{raw_problem}"

        # 排除初高中题与依赖外部图片的题
        if any(kw in combined_raw for kw in _HIGH_SCHOOL_EXCLUDE_KWS):
            filtered += 1
            continue
        if any(kw in raw_problem for kw in _MISSING_IMAGE_KWS):
            filtered += 1
            continue

        grade_num = _infer_tal_grade(src_joined, raw_problem)
        if grade_num is None:
            # 若未写明确年级但属于小学杯赛，归到五年级奥数；否则过滤掉无法确认学段的题
            if any(kw in combined_raw for kw in _PRIMARY_COMPETITION_KWS):
                grade_num = 5
            else:
                filtered += 1
                continue

        # 清洗题干与选项
        stem = clean_latex_math_text(raw_problem)
        # 去掉开头原卷出处方括号或题号（如 `【2020五年级卷第33题】`）
        stem = re.sub(r"^【[^】]{2,30}】\s*", "", stem).strip()
        stem = strip_leading_question_number(stem)
        if len(stem) < 10 or len(stem) > 480:
            filtered += 1
            continue

        raw_opts = obj.get("answer_option_list") or []
        opt_parts: list[str] = []
        for group in raw_opts:
            items = group if isinstance(group, list) else [group]
            for it in items:
                if isinstance(it, dict):
                    val = str(it.get("aoVal") or "").strip().upper()
                    content = clean_latex_math_text(str(it.get("content") or ""))
                    if val and content:
                        opt_parts.append(f"{val}. {content}")
        if len(opt_parts) < 2:
            filtered += 1
            continue

        full_prompt = f"{stem}\n{'  '.join(opt_parts)}"
        ans = str(obj.get("answer_value") or "").strip().upper()
        if not ans or not re.fullmatch(r"[A-F]", ans):
            filtered += 1
            continue

        analysis_list = [clean_latex_math_text(str(x)) for x in (obj.get("answer_analysis") or []) if str(x).strip()]
        ref_sol = "\n".join(analysis_list)[:600]
        routes = [str(r).strip() for r in (obj.get("knowledge_point_routes") or []) if str(r).strip()]
        route_tail = routes[0].split("->")[-1].strip() if routes else ""
        region = infer_region_from_text(src_joined or stem)
        unit_hint = src_list[0][:36] if src_list else (route_tail or "小学奥数竞赛")
        trap = f"奥数专题：{route_tail}" if route_tail else f"竞赛真题（{unit_hint}）"
        diff = diff_map.get(str(obj.get("difficulty") or "1").strip(), "standard")

        exemplars.append(
            ExamExemplar(
                subject="数学",
                grade_num=grade_num,
                semester="全一册",
                unit_hint=unit_hint,
                region=region,
                track=TRACK_OLYMPIAD_MATH,
                question_type=K12QuestionType.CHOICE,
                prompt=full_prompt,
                exact_answer=ans,
                reference_solution=ref_sol,
                difficulty=diff,
                trap_type=trap[:100],
                source_file=source_label,
                source_page=idx,
                source_kind="jsonl",
                quality_score=0.95,
            )
        )
        if len(exemplars) >= max_items:
            break

    return exemplars, filtered


def parse_olympiad_markdown(
    markdown_text: str,
    *,
    grade_num: int,
    source_file: str,
    max_items: int = 80,
) -> tuple[list[ExamExemplar], int]:
    """解析 `vastxie/Elementary-Mathematical-Olympiad` 单年级 Markdown 为奥数母题。"""
    exemplars: list[ExamExemplar] = []
    filtered = 0
    current_chapter = f"{grade_num}年级奥数"

    # 先按 `## ` 章节切分，再按 `### ` 切出例题/练习
    sections = re.split(r"(?m)^##\s+", markdown_text or "")
    for sec in sections:
        sec_clean = sec.strip()
        if not sec_clean or sec_clean.startswith("---"):
            continue
        lines = sec_clean.splitlines()
        chapter_title = re.sub(r"^\d+(?:\.\d+)*[.、\s]*", "", lines[0]).strip()
        if chapter_title:
            current_chapter = chapter_title[:36]
        body = "\n".join(lines[1:])
        blocks = re.split(r"(?m)^###\s+", body)
        for idx_b, blk in enumerate(blocks[1:], start=1):
            b_lines = [ln.strip() for ln in blk.strip().splitlines() if ln.strip()]
            if len(b_lines) < 2:
                filtered += 1
                continue
            heading = b_lines[0]
            content = "\n".join(b_lines[1:]).strip()
            # 跳过依赖外链图床的图形题与过短/过长段落
            if any(kw in content for kw in _MISSING_IMAGE_KWS) or len(content) < 12 or len(content) > 420:
                filtered += 1
                continue
            if not any(tag in heading for tag in ("例题", "练习", "拓展", "巩固")):
                filtered += 1
                continue

            qtype = (
                K12QuestionType.FILL_BLANK
                if ("（）" in content or "（  ）" in content or "___" in content)
                else K12QuestionType.WORD_PROBLEM
            )
            exemplars.append(
                ExamExemplar(
                    subject="数学",
                    grade_num=grade_num,
                    semester="全一册",
                    unit_hint=current_chapter,
                    region=DEFAULT_REGION,
                    track=TRACK_OLYMPIAD_MATH,
                    question_type=qtype,
                    prompt=content,
                    difficulty="challenge" if "拓展" in heading else "standard",
                    trap_type=f"奥数专题：{current_chapter}（{heading[:24]}）",
                    source_file=source_file,
                    source_page=idx_b,
                    source_kind="markdown",
                    quality_score=0.88,
                )
            )
            if len(exemplars) >= max_items:
                return exemplars, filtered

    return exemplars, filtered


def build_builtin_english_olympiad_exemplars() -> list[ExamExemplar]:
    """内置小学竞赛英语 / 剑桥 KET 精选母题集（3~6 年级，零版权风险，覆盖高频语法与交际陷阱）。"""
    rows: list[dict[str, Any]] = [
        # 三年级 KET / 奥英基础
        {
            "grade_num": 3,
            "semester": "上册",
            "unit_hint": "KET Starter · Articles & Nouns",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "Look! I have ____ eraser and ____ blue ruler in my pencil box.\nA. a; an  B. an; a  C. an; an",
            "exact_answer": "B",
            "knowledge_keys": ["en_06_articles_a_an_the"],
            "difficulty": "standard",
            "trap_type": "eraser 以元音音素开头用 an，blue 以辅音开头用 a",
            "reference_solution": "eraser 开头为元音音素 /ɪ/ 用 an；blue 开头为辅音 /b/ 用 a，选 B。",
        },
        {
            "grade_num": 3,
            "semester": "上册",
            "unit_hint": "KET Starter · Greetings & Functional Dialogue",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "— Nice to meet you, Oliver!\n— ____\nA. I'm fine, thank you.  B. Nice to meet you, too.  C. My name is Oliver.",
            "exact_answer": "B",
            "knowledge_keys": ["en_01_greetings_intro"],
            "difficulty": "easy",
            "trap_type": "把 How are you 与 Nice to meet you 的应答混淆",
            "reference_solution": "Nice to meet you 的固定礼貌应答为 Nice to meet you, too.，选 B。",
        },
        {
            "grade_num": 3,
            "semester": "下册",
            "unit_hint": "KET · Plurals & Like",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "— Do you like ____?\n— Yes, I do. I eat one ____ every morning.\nA. apple; apples  B. apples; apple  C. apples; apples",
            "exact_answer": "B",
            "knowledge_keys": ["en_09_noun_plurals", "en_10_do_like_have"],
            "difficulty": "standard",
            "trap_type": "like 后接可数名词复数表泛指，one 后接单数",
            "reference_solution": "like 后表示一类事物用复数 apples；one 后必须用单数 apple，选 B。",
        },
        {
            "grade_num": 3,
            "semester": "下册",
            "unit_hint": "KET · Sentence Order",
            "question_type": K12QuestionType.SENTENCE_ORDER,
            "prompt": "连词成句：from / are / Where / you (?)",
            "exact_answer": "Where are you from?",
            "knowledge_keys": ["en_05_pronouns_be_verb"],
            "difficulty": "standard",
            "trap_type": "特殊疑问句语序：疑问词 + be 动词 + 主语 + 介词",
            "reference_solution": "Where are you from?",
        },
        # 四年级 KET / 奥林匹克英语
        {
            "grade_num": 4,
            "semester": "上册",
            "unit_hint": "KET · Prepositions & Classroom",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "— Where is my English book?\n— Look! It's ____ the teacher's desk, ____ the pencil box.\nA. in; on  B. on; near  C. under; in",
            "exact_answer": "B",
            "knowledge_keys": ["en_08_prepositions_place"],
            "difficulty": "standard",
            "trap_type": "方位介词 on/in/under/near 语境搭配辨析",
            "reference_solution": "书在讲桌上(on the desk)、铅笔盒旁边(near the pencil box)最符合常理，选 B。",
        },
        {
            "grade_num": 4,
            "semester": "下册",
            "unit_hint": "KET · Time & Weather",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "It's 7:30 a.m. It's time ____ school, and it's time ____ have breakfast.\nA. for; to  B. to; for  C. for; for",
            "exact_answer": "A",
            "knowledge_keys": ["en_12_time_weather_daily"],
            "difficulty": "challenge",
            "trap_type": "高频竞赛考点：It's time for + 名词 vs It's time to + 动词原形",
            "reference_solution": "school 是名词前用 for；have 是动词原形前用 to，选 A。",
        },
        {
            "grade_num": 4,
            "semester": "下册",
            "unit_hint": "KET · Shopping & Possessives",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "— ____ are these sunglasses?\n— They are 85 yuan. And ____ are they?\n— They're my sister's.\nA. How many; who  B. How much; whose  C. How much; who's",
            "exact_answer": "B",
            "knowledge_keys": ["en_13_possessives_whose", "en_14_shopping_how_much"],
            "difficulty": "challenge",
            "trap_type": "问价格用 How much（非 How many），问所属用 whose（非同音词 who's）",
            "reference_solution": "问价格用 How much；答句是名词所有格 my sister's，故用 whose，选 B。",
        },
        {
            "grade_num": 4,
            "semester": "下册",
            "unit_hint": "KET · Listening Functional Dialogue",
            "question_type": K12QuestionType.LISTENING_CHOICE,
            "prompt": "听录音，选出最恰当的答语：\nA. It's sunny and warm.  B. It's 98 yuan.  C. Yes, you can.",
            "exact_answer": "A",
            "audio_script": "What's the weather like in Hangzhou today?",
            "knowledge_keys": ["en_12_time_weather_daily"],
            "difficulty": "standard",
            "trap_type": "区分问天气 What's the weather like 与问价格/许可",
            "reference_solution": "录音问今天杭州天气如何，回答天气状况选 A。",
        },
        # 五年级 KET / 奥英核心
        {
            "grade_num": 5,
            "semester": "上册",
            "unit_hint": "KET · There be Proximity Rule",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "Look at my study! ____ a big clock and two green plants near the window.\nA. There have  B. There are  C. There is",
            "exact_answer": "C",
            "knowledge_keys": ["en_16_there_be_sentence"],
            "difficulty": "challenge",
            "trap_type": "中式英语 There have 与 There be 就近原则（近处是单数 a big clock）",
            "reference_solution": "There be 句型遵循就近原则，紧挨 be 动词的是单数 a big clock，故用 There is，选 C。",
        },
        {
            "grade_num": 5,
            "semester": "上册",
            "unit_hint": "KET · Modal Verb Can",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "Amy can ____ the pipa well, but she can't ____ football.\nA. plays; play  B. play; play  C. play; plays",
            "exact_answer": "B",
            "knowledge_keys": ["en_15_modal_can_would"],
            "difficulty": "standard",
            "trap_type": "情态动词 can / can't 后动词误加第三人称单数 -s",
            "reference_solution": "情态动词 can / can't 后一律接动词原形，选 B。",
        },
        {
            "grade_num": 5,
            "semester": "下册",
            "unit_hint": "KET · Present Continuous",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "Listen! The children ____ an English song in the music room now.\nA. sing  B. are singing  C. is singing",
            "exact_answer": "B",
            "knowledge_keys": ["en_18_present_continuous"],
            "difficulty": "standard",
            "trap_type": "时间标志词 Listen! / now 触发现在进行时，且不规则复数 children 配 are",
            "reference_solution": "Listen! 和 now 提示现在进行时，children 是复数主语，用 are singing，选 B。",
        },
        {
            "grade_num": 5,
            "semester": "下册",
            "unit_hint": "KET · Ordinal Numbers & Prepositions of Time",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "China's National Day is ____ October 1st, and our school trip is ____ autumn.\nA. on; in  B. in; on  C. at; in",
            "exact_answer": "A",
            "knowledge_keys": ["en_17_seasons_months_ordinals"],
            "difficulty": "challenge",
            "trap_type": "具体日期用 on，季节/月份用 in，时刻用 at",
            "reference_solution": "具体某一天(October 1st)用 on；季节(autumn)用 in，选 A。",
        },
        {
            "grade_num": 5,
            "semester": "下册",
            "unit_hint": "KET · Sentence Order",
            "question_type": K12QuestionType.SENTENCE_ORDER,
            "prompt": "连词成句：is / drinking / elephant / The / water (.)",
            "exact_answer": "The elephant is drinking water.",
            "knowledge_keys": ["en_18_present_continuous"],
            "difficulty": "standard",
            "trap_type": "现在进行时陈述句语序：主语 + be + V-ing + 宾语",
            "reference_solution": "The elephant is drinking water.",
        },
        # 六年级 KET / PET 拔高
        {
            "grade_num": 6,
            "semester": "上册",
            "unit_hint": "KET · Third Person Singular & Does",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "— ____ your pen pal ____ in Sydney?\n— No, he lives in Canberra.\nA. Do; lives  B. Does; lives  C. Does; live",
            "exact_answer": "C",
            "knowledge_keys": ["en_21_third_person_singular"],
            "difficulty": "challenge",
            "trap_type": "助动词 Does 提前后，后面实义动词 live 必须打回原形",
            "reference_solution": "主语 your pen pal 为第三人称单数用 Does 提问，助动词后实义动词还原为 live，选 C。",
        },
        {
            "grade_num": 6,
            "semester": "上册",
            "unit_hint": "KET · Future be going to",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "My family ____ going to visit the science museum tomorrow afternoon.\nA. am  B. is  C. are",
            "exact_answer": "C",
            "knowledge_keys": ["en_20_future_be_going_to"],
            "difficulty": "standard",
            "trap_type": "将来时标志词 tomorrow 与集合名词 family 指家庭成员时的主谓一致",
            "reference_solution": "My family 在此处指全家成员，搭配 are going to，选 C。",
        },
        {
            "grade_num": 6,
            "semester": "下册",
            "unit_hint": "KET · Comparatives",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "An elephant is much ____ and ____ than a rabbit.\nA. big; heavy  B. bigger; heavier  C. biger; heavyer",
            "exact_answer": "B",
            "knowledge_keys": ["en_23_comparatives"],
            "difficulty": "challenge",
            "trap_type": "重读闭音节双写 big->bigger，辅音+y 变 i 加 er heavy->heavier",
            "reference_solution": "than 提示比较级：big 双写 g 得 bigger，heavy 变 y 为 i 加 er 得 heavier，选 B。",
        },
        {
            "grade_num": 6,
            "semester": "下册",
            "unit_hint": "KET · Past Simple & Did",
            "question_type": K12QuestionType.CHOICE,
            "prompt": "— Did you ____ to the bookstore yesterday?\n— Yes, I ____ two comic books there.\nA. go; bought  B. went; bought  C. go; buy",
            "exact_answer": "A",
            "knowledge_keys": ["en_24_past_simple"],
            "difficulty": "challenge",
            "trap_type": "Did 疑问句动词回原形 go，肯定陈述句用不规则过去式 bought",
            "reference_solution": "Did 后接动词原形 go；答句描述昨天动作，buy 的过去式为 bought，选 A。",
        },
        {
            "grade_num": 6,
            "semester": "下册",
            "unit_hint": "KET · Short Reading Comprehension",
            "question_type": K12QuestionType.READING_WRITING,
            "prompt": (
                "短文读写（KET 风格）：Last Saturday, Lucy went to a nature park with her cousin. "
                "They rode bikes in the morning and took many pictures near the lake. "
                "请用 1~2 句完整英文回答：1) Where did Lucy go last Saturday? 2) What did they do in the morning?"
            ),
            "exact_answer": "She went to a nature park. They rode bikes in the morning.",
            "knowledge_keys": ["en_24_past_simple"],
            "difficulty": "challenge",
            "trap_type": "过去时阅读作答需保持动词过去式 went / rode，且句首大写、句尾标点规范",
            "reference_solution": "She went to a nature park. They rode bikes in the morning.",
        },
    ]

    result: list[ExamExemplar] = []
    for idx, r in enumerate(rows, start=1):
        result.append(
            ExamExemplar(
                subject="英语",
                grade_num=int(r["grade_num"]),
                semester=str(r["semester"]),
                unit_hint=str(r["unit_hint"]),
                region=DEFAULT_REGION,
                track=TRACK_OLYMPIAD_ENGLISH,
                question_type=r["question_type"],
                prompt=str(r["prompt"]),
                exact_answer=r.get("exact_answer"),
                audio_script=r.get("audio_script"),
                knowledge_keys=list(r["knowledge_keys"]),
                difficulty=str(r["difficulty"]),
                trap_type=str(r["trap_type"]),
                reference_solution=str(r["reference_solution"]),
                source_file="builtin:english_ket_olympiad_pack",
                source_page=idx,
                source_kind="jsonl",
                quality_score=0.95,
            )
        )
    return result


def _fetch_text_with_retry(
    client: httpx.Client,
    url: str,
    *,
    retries: int = 3,
    allow_curl_fallback: bool = True,
) -> str:
    """稳定拉取 GitHub 原始文本文件：自动重试瞬断，并在真网络环境下支持系统 curl 兜底。"""
    last_exc: Exception | None = None
    for attempt in range(max(1, retries)):
        try:
            resp = client.get(url)
            resp.raise_for_status()
            return resp.text
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(0.5 * (attempt + 1))

    if allow_curl_fallback:
        try:
            proc = subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "3",
                    "--retry-delay",
                    "1",
                    "--connect-timeout",
                    "15",
                    "--max-time",
                    "60",
                    url,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout
        except Exception:
            pass

    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"拉取失败: {url}")


def sync_open_exemplars(
    bank: ExemplarBank,
    *,
    sources: Sequence[str] = ALL_OPEN_SOURCES,
    max_per_source: int = 800,
    timeout: float = 90.0,
    transport: httpx.BaseTransport | None = None,
) -> OpenSourceSyncSummary:
    """一键从 GitHub 开源题库与内置 KET 竞赛包同步母题到 `ExemplarBank`（0 LLM API 费用，自动去重）。"""
    wanted = [s.strip().lower() for s in sources if s.strip()]
    results: list[OpenSourceSyncItemResult] = []
    total_added = 0
    total_dups = 0
    allow_curl = transport is None
    retries = 1 if transport is not None else 3

    with httpx.Client(timeout=timeout, follow_redirects=True, transport=transport) as client:
        for src in wanted:
            if src == "cmath":
                try:
                    raw_text = _fetch_text_with_retry(
                        client,
                        CMATH_DEV_URL,
                        retries=retries,
                        allow_curl_fallback=allow_curl,
                    )
                    items, filtered = parse_cmath_jsonl_lines(
                        raw_text.splitlines(),
                        max_items=max_per_source,
                    )
                    added, dups, _ = bank.add_exemplars(items)
                    total_added += added
                    total_dups += dups
                    results.append(
                        OpenSourceSyncItemResult(
                            source="cmath",
                            fetched_count=len(items),
                            added_count=added,
                            skipped_duplicate_count=dups,
                            filtered_out_count=filtered,
                        )
                    )
                except Exception as exc:
                    results.append(OpenSourceSyncItemResult(source="cmath", error=str(exc)))

            elif src == "tal_scq5k":
                try:
                    all_lines: list[str] = []
                    url_errors: list[str] = []
                    for url in (TAL_TRAIN_URL, TAL_TEST_URL):
                        try:
                            raw_text = _fetch_text_with_retry(
                                client,
                                url,
                                retries=retries,
                                allow_curl_fallback=allow_curl,
                            )
                            all_lines.extend(raw_text.splitlines())
                        except Exception as uexc:
                            url_errors.append(str(uexc))
                    if not all_lines:
                        raise RuntimeError("；".join(url_errors) or "无法拉取 TAL-SCQ5K 数据文件")
                    items, filtered = parse_tal_scq5k_jsonl_lines(
                        all_lines,
                        max_items=max_per_source,
                    )
                    added, dups, _ = bank.add_exemplars(items)
                    total_added += added
                    total_dups += dups
                    results.append(
                        OpenSourceSyncItemResult(
                            source="tal_scq5k",
                            fetched_count=len(items),
                            added_count=added,
                            skipped_duplicate_count=dups,
                            filtered_out_count=filtered,
                        )
                    )
                except Exception as exc:
                    results.append(OpenSourceSyncItemResult(source="tal_scq5k", error=str(exc)))

            elif src == "olympiad_md":
                try:
                    collected: list[ExamExemplar] = []
                    filtered_total = 0
                    per_grade_cap = max(20, max_per_source // 6)
                    for g_num, fname in OLYMPIAD_GRADE_FILES:
                        url = f"{OLYMPIAD_MD_BASE}/{quote(fname)}"
                        try:
                            raw_text = _fetch_text_with_retry(
                                client,
                                url,
                                retries=retries,
                                allow_curl_fallback=allow_curl,
                            )
                        except Exception:
                            continue
                        g_items, g_filt = parse_olympiad_markdown(
                            raw_text,
                            grade_num=g_num,
                            source_file=f"github:vastxie/Elementary-Mathematical-Olympiad/{fname}",
                            max_items=per_grade_cap,
                        )
                        collected.extend(g_items)
                        filtered_total += g_filt
                    added, dups, _ = bank.add_exemplars(collected)
                    total_added += added
                    total_dups += dups
                    results.append(
                        OpenSourceSyncItemResult(
                            source="olympiad_md",
                            fetched_count=len(collected),
                            added_count=added,
                            skipped_duplicate_count=dups,
                            filtered_out_count=filtered_total,
                        )
                    )
                except Exception as exc:
                    results.append(OpenSourceSyncItemResult(source="olympiad_md", error=str(exc)))

            elif src == "english_ket":
                items = build_builtin_english_olympiad_exemplars()
                added, dups, _ = bank.add_exemplars(items)
                total_added += added
                total_dups += dups
                results.append(
                    OpenSourceSyncItemResult(
                        source="english_ket",
                        fetched_count=len(items),
                        added_count=added,
                        skipped_duplicate_count=dups,
                    )
                )

    stats = bank.get_stats()
    return OpenSourceSyncSummary(
        kb_dir=str(bank.kb_dir),
        sources=results,
        total_added=total_added,
        total_duplicates=total_dups,
        bank_total_after=int(stats["total_exemplars"]),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="k12_tutor GitHub 开源小学数学/奥数/KET 题库一键冷启动同步器")
    parser.add_argument("--kb-dir", default=str(DEFAULT_K12_KB_DIR), help="知识库目录（默认 data/k12_kb_data）")
    parser.add_argument(
        "--sources",
        nargs="+",
        default=list(ALL_OPEN_SOURCES),
        choices=ALL_OPEN_SOURCES,
        help="要同步的开源题库列表（默认全部 4 路）",
    )
    parser.add_argument("--max-per-source", type=int, default=800, help="每个数据源最多导入题数（默认 800）")
    args = parser.parse_args()

    with ExemplarBank(kb_dir=args.kb_dir) as bank:
        summary = sync_open_exemplars(
            bank,
            sources=args.sources,
            max_per_source=args.max_per_source,
        )
        print(json.dumps(summary.model_dump(mode="json"), ensure_ascii=False, indent=2))
        print("\n=== 当前母题库概览 ===")
        print(json.dumps(bank.get_stats(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
