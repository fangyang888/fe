"""`k12_tutor` 可打印 A4 考卷 HTML 排版与导出引擎（exam_printer.py）。

设计参考（均 0 费用纯 Python 标准库实现）：
1. 仿真中国中小学 A4 纸质考卷：规范卷头、考生信息栏（姓名/班级/日期/得分框）、试卷锚点 ID（便于做完拍照关联原卷）、
   可选左侧装订密封线；
2. 自动按大题题型分组（一、选择题 / 二、填空题 / 三、计算题 / 四、解决问题 / 五、拓展与说理；英语含听力/听写/连词成句/写话）
   与口算题多列紧凑网格排版（2 列 / 3 列每日口算打印卡）；
3. 内置 9 种无剧透高清矢量 SVG 题目配图，黑白/彩色打印机均清晰锐利；
4. 逼真的手写作答区：选择题自动分栏对齐、计算题演草留白、应用题可调行高作答区 + “答：____”引导行、
   英语经典【四线三格】手写线；
5. 双版本防剧透：学生卷绝不泄露标准答案、参考解析与英语听力原文；教师/家长答案解析卷独立换页，附听力原文与避坑提示；
6. 导出的单文件 HTML 100% 离线自包含（自带打印工具栏，打印时自动隐藏），可直接发微信到打印店双击打印或另存 PDF。
"""

from __future__ import annotations

import html as html_lib
import math
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from .schemas import ExamPaper, ExamQuestion, K12QuestionType

_CN_SECTION_NUMS = ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十")

_SECTION_META_MATH: dict[K12QuestionType, tuple[str, str]] = {
    K12QuestionType.CHOICE: ("选择题", "把正确答案的字母填在括号里"),
    K12QuestionType.FILL_BLANK: ("填空题", "仔细审题，把准确结果填在横线上，注意单位"),
    K12QuestionType.CALCULATION: ("计算题", "写出必要计算步骤，分数结果请化为最简分数"),
    K12QuestionType.WORD_PROBLEM: ("解决问题", "请写出完整算式、计算过程、单位与“答”句"),
    K12QuestionType.READING_WRITING: ("思维拓展与说理题", "动脑想一想，写出清晰理由或举出例子"),
}

_SECTION_META_EN: dict[K12QuestionType, tuple[str, str]] = {
    K12QuestionType.LISTENING_CHOICE: ("听力选择", "听录音，选出正确选项（录音读两遍）"),
    K12QuestionType.DICTATION: ("听音拼写", "听录音，在四线三格上规范写出单词"),
    K12QuestionType.CHOICE: ("单项选择", "选出最符合句意或情景的一项"),
    K12QuestionType.FILL_BLANK: ("词汇填空", "在四线三格上写出正确的英文单词"),
    K12QuestionType.SENTENCE_ORDER: ("连词成句", "注意句首字母大写、词间空格与句尾标点"),
    K12QuestionType.READING_WRITING: ("阅读与写话", "用 1~2 句规范英文作答，注意大小写与标点"),
}

_CHOICE_OPT_RE = re.compile(r"([A-D])[.、]\s*([^\sA-D][^\n]*?)(?=\s+[A-D][.、]|$)")


class ExamPrintOptions(BaseModel):
    """A4 考卷打印排版选项。"""

    include_answer_key: bool = Field(default=False, description="是否在学生卷之后独立换页附带参考答案与解析卷")
    answer_key_only: bool = Field(default=False, description="仅生成教师/家长参考答案与解析卷")
    layout: Literal["standard", "compact", "drill_grid"] = Field(
        default="standard",
        description="standard=护眼标准单栏 | compact=紧凑省纸 | drill_grid=口算多列打印卡",
    )
    workspace_size: Literal["compact", "normal", "spacious"] = Field(
        default="normal",
        description="解答题与计算题手写作答留白高度档位",
    )
    show_binding_line: bool = Field(default=True, description="显示左侧装订密封线")
    show_student_info: bool = Field(default=True, description="显示卷头考生信息栏与得分框")
    show_answer_lines: bool = Field(default=True, description="显示作答辅助线/应用题答句行/英语四线三格")
    show_diagrams: bool = Field(default=True, description="显示无剧透矢量 SVG 题目配图")
    show_knowledge_tags: bool = Field(default=False, description="学生卷是否显示知识点标签（默认关闭防提示）")
    duration_minutes: int | None = Field(default=None, ge=5, le=180, description="建议考试用时（分钟）")
    auto_print: bool = Field(default=False, description="打开页面后是否自动触发浏览器打印对话框")


def _esc(val: Any) -> str:
    return html_lib.escape(str(val if val is not None else ""))


def _is_english_paper(paper: ExamPaper) -> bool:
    s = (paper.subject or "").lower()
    if "英语" in s or "english" in s:
        return True
    return any(
        q.question_type
        in (
            K12QuestionType.LISTENING_CHOICE,
            K12QuestionType.DICTATION,
            K12QuestionType.SENTENCE_ORDER,
        )
        or any(k.startswith("en_") for k in q.knowledge_keys)
        for q in paper.questions
    )


def _split_choice_prompt(prompt: str) -> tuple[str, list[tuple[str, str]]]:
    """将选择题题干与 A/B/C/D 选项拆分开，便于像学校试卷一样整齐分栏排版。"""
    text = (prompt or "").strip()
    matches = list(_CHOICE_OPT_RE.finditer(text))
    if len(matches) < 2:
        return text, []
    stem = text[: matches[0].start()].strip()
    opts = [(m.group(1).upper(), m.group(2).strip()) for m in matches]
    return stem, opts


def render_question_diagram_svg(spec: dict[str, Any]) -> str:
    """将无剧透题目配图规格渲染为打印级高清矢量 SVG（黑白打印同样清晰可读）。"""
    if not isinstance(spec, dict) or not spec.get("kind"):
        return ""
    kind = str(spec.get("kind") or "")

    if kind == "q_fraction_part":
        den = max(2, min(12, int(spec.get("denominator", 4))))
        filled = max(1, min(den - 1, int(spec.get("filled", 1))))
        shape = str(spec.get("shape", "mooncake"))
        if shape == "ribbon":
            w = 224.0
            seg_w = w / den
            rects = "".join(
                f'<rect x="{16 + i * seg_w:.1f}" y="42" width="{max(2.0, seg_w - 2):.1f}" height="32" rx="4" '
                f'fill="{"#94a3b8" if i < filled else "#f8fafc"}" stroke="#334155" stroke-width="1.3"/>'
                for i in range(den)
            )
            return (
                '<svg viewBox="0 0 256 110" class="q-svg" role="img" aria-label="彩带平均分示意图">'
                f'<text x="128" y="24" text-anchor="middle" font-size="12" font-weight="700" fill="#0f172a">平均剪成 {den} 等段</text>'
                f"{rects}"
                f'<text x="128" y="96" text-anchor="middle" font-size="11.5" font-weight="700" fill="#334155">阴影 {filled} 段占整根彩带的 ( ? )</text>'
                "</svg>"
            )
        if shape == "chocolate":
            w = 216.0
            seg_w = w / den
            rects = "".join(
                f'<rect x="{20 + i * seg_w:.1f}" y="40" width="{max(2.0, seg_w - 3):.1f}" height="36" rx="4" '
                f'fill="{"#94a3b8" if i < filled else "#ffffff"}" stroke="#334155" stroke-width="1.4"/>'
                for i in range(den)
            )
            return (
                '<svg viewBox="0 0 256 110" class="q-svg" role="img" aria-label="方格平均分示意图">'
                f'<text x="128" y="24" text-anchor="middle" font-size="12" font-weight="700" fill="#0f172a">平均分成 {den} 小块</text>'
                f"{rects}"
                f'<text x="128" y="96" text-anchor="middle" font-size="11.5" font-weight="700" fill="#334155">阴影 {filled} 块 = 整块的 ( ? )</text>'
                "</svg>"
            )
        cx, cy, r = 74.0, 58.0, 44.0
        slices: list[str] = []
        for i in range(den):
            a0 = math.radians(-90 + (360 * i) / den)
            a1 = math.radians(-90 + (360 * (i + 1)) / den)
            x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
            x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
            large = 1 if (360 / den) > 180 else 0
            fill = "#94a3b8" if i < filled else "#ffffff"
            slices.append(
                f'<path d="M {cx} {cy} L {x0:.1f} {y0:.1f} A {r} {r} 0 {large} 1 {x1:.1f} {y1:.1f} Z" '
                f'fill="{fill}" stroke="#334155" stroke-width="1.6"/>'
            )
        return (
            '<svg viewBox="0 0 256 116" class="q-svg" role="img" aria-label="圆形平均分示意图">'
            f'<circle cx="{cx}" cy="{cy}" r="{r + 3}" fill="none" stroke="#64748b" stroke-width="1.2" stroke-dasharray="4 3"/>'
            f'{"".join(slices)}'
            f'<text x="138" y="42" font-size="12" font-weight="700" fill="#0f172a">平均分成 {den} 份</text>'
            '<rect x="138" y="52" width="102" height="42" rx="8" fill="#f8fafc" stroke="#64748b" stroke-width="1.2"/>'
            f'<text x="189" y="70" text-anchor="middle" font-size="11" fill="#334155">阴影 {filled} 份占</text>'
            '<text x="189" y="87" text-anchor="middle" font-size="13" font-weight="800" fill="#0f172a">几分之几 ( ? )</text>'
            "</svg>"
        )

    if kind == "q_fraction_add":
        den = max(2, min(12, int(spec.get("denominator", 8))))
        a = int(spec.get("part_a", 1))
        b = int(spec.get("part_b", 3))
        bar_w = 224.0
        seg_w = bar_w / den
        sum_w = max(seg_w, (a + b) * seg_w)
        rects = []
        for i in range(den):
            if i < a:
                fill = "#64748b"
            elif i < a + b:
                fill = "#cbd5e1"
            else:
                fill = "#ffffff"
            rects.append(
                f'<rect x="{16 + i * seg_w:.1f}" y="42" width="{max(2.0, seg_w - 2):.1f}" height="30" rx="3" '
                f'fill="{fill}" stroke="#334155" stroke-width="1.2"/>'
            )
        label_a = _esc(spec.get("label_a") or f"{a}/{den}")
        label_b = _esc(spec.get("label_b") or f"{b}/{den}")
        return (
            '<svg viewBox="0 0 256 114" class="q-svg" role="img" aria-label="分数条示意图">'
            f'<text x="16" y="24" font-size="11.5" font-weight="700" fill="#0f172a">分数条（共 {den} 格）</text>'
            f'<rect x="136" y="14" width="10" height="10" rx="2" fill="#64748b" stroke="#334155"/>'
            f'<text x="150" y="23" font-size="11" font-weight="700" fill="#334155">{label_a}</text>'
            f'<rect x="192" y="14" width="10" height="10" rx="2" fill="#cbd5e1" stroke="#334155"/>'
            f'<text x="206" y="23" font-size="11" font-weight="700" fill="#334155">{label_b}</text>'
            f'{"".join(rects)}'
            f'<path d="M 16 80 L 16 87 L {16 + sum_w - 2:.1f} 87 L {16 + sum_w - 2:.1f} 80" fill="none" stroke="#0f172a" stroke-width="1.6"/>'
            f'<text x="{16 + sum_w / 2:.1f}" y="104" text-anchor="middle" font-size="12" font-weight="800" fill="#0f172a">合起来 = ?</text>'
            "</svg>"
        )

    if kind == "q_rect":
        length = _esc(spec.get("length", "6"))
        width = _esc(spec.get("width", "4"))
        unit = _esc(spec.get("unit", "厘米"))
        is_area = spec.get("ask") == "area"
        ask_txt = f"面积 = ? 平方{unit}" if is_area else f"周长 = ? {unit}"
        dash = "" if is_area else ' stroke-dasharray="6 3"'
        return (
            '<svg viewBox="0 0 256 116" class="q-svg" role="img" aria-label="长方形示意图">'
            f'<rect x="40" y="28" width="136" height="60" rx="3" fill="#f8fafc" stroke="#0f172a" stroke-width="2.2"{dash}/>'
            f'<text x="108" y="20" text-anchor="middle" font-size="12" font-weight="700" fill="#0f172a">长 = {length} {unit}</text>'
            f'<text x="184" y="62" font-size="12" font-weight="700" fill="#0f172a">宽 {width}{unit}</text>'
            f'<text x="108" y="63" text-anchor="middle" font-size="12.5" font-weight="800" fill="#334155">{ask_txt}</text>'
            '<text x="108" y="106" text-anchor="middle" font-size="10.5" fill="#64748b">提示：长方形有 2 条长 + 2 条宽</text>'
            "</svg>"
        )

    if kind == "q_square":
        side = _esc(spec.get("side", "15"))
        unit = _esc(spec.get("unit", "厘米"))
        deco = bool(spec.get("decorative"))
        label = "四周花边 = ?" if deco else ("面积 = ?" if spec.get("ask") == "area" else "周长 = ?")
        outer = (
            '<rect x="54" y="14" width="84" height="84" rx="8" fill="none" stroke="#475569" stroke-width="2" stroke-dasharray="5 4"/>'
            if deco
            else ""
        )
        return (
            '<svg viewBox="0 0 256 114" class="q-svg" role="img" aria-label="正方形示意图">'
            f"{outer}"
            '<rect x="60" y="20" width="72" height="72" rx="4" fill="#f8fafc" stroke="#0f172a" stroke-width="2.2"/>'
            '<text x="96" y="60" text-anchor="middle" font-size="12" font-weight="700" fill="#0f172a">正方形</text>'
            f'<text x="154" y="50" font-size="12" font-weight="700" fill="#0f172a">边长 = {side} {unit}</text>'
            f'<text x="154" y="74" font-size="12" font-weight="800" fill="#334155">{label}</text>'
            '<text x="96" y="108" text-anchor="middle" font-size="10.5" fill="#64748b">4 条边一样长</text>'
            "</svg>"
        )

    if kind == "q_circle":
        val = _esc(spec.get("value", "2"))
        unit = _esc(spec.get("unit", "厘米"))
        mt = _esc(spec.get("measure_type", "半径"))
        return (
            '<svg viewBox="0 0 256 112" class="q-svg" role="img" aria-label="圆形示意图">'
            '<circle cx="84" cy="56" r="42" fill="#f8fafc" stroke="#0f172a" stroke-width="2.2"/>'
            '<circle cx="84" cy="56" r="3" fill="#0f172a"/>'
            '<line x1="84" y1="56" x2="126" y2="56" stroke="#334155" stroke-width="2" stroke-dasharray="4 2"/>'
            f'<text x="142" y="50" font-size="12" font-weight="700" fill="#0f172a">{mt} = {val}{unit}</text>'
            '<text x="142" y="72" font-size="12" font-weight="800" fill="#334155">求结果 = ?</text>'
            "</svg>"
        )

    if kind == "q_timeline":
        a = int(spec.get("seg_a", 40))
        b = int(spec.get("seg_b", 25))
        return (
            '<svg viewBox="0 0 256 106" class="q-svg" role="img" aria-label="时间线段图">'
            '<text x="16" y="22" font-size="11.5" font-weight="700" fill="#0f172a">时间线段示意图</text>'
            '<rect x="16" y="34" width="124" height="28" rx="5" fill="#e2e8f0" stroke="#334155" stroke-width="1.4"/>'
            f'<text x="78" y="52" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f172a">{a} 分钟</text>'
            '<rect x="144" y="34" width="94" height="28" rx="5" fill="#f8fafc" stroke="#334155" stroke-width="1.4"/>'
            f'<text x="191" y="52" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f172a">{b} 分钟</text>'
            '<path d="M 16 70 L 16 78 L 238 78 L 238 70" fill="none" stroke="#0f172a" stroke-width="1.6"/>'
            '<text x="128" y="96" text-anchor="middle" font-size="12" font-weight="800" fill="#0f172a">合起来一共 = ? 分钟</text>'
            "</svg>"
        )

    if kind == "q_number_bond":
        a = _esc(spec.get("a", ""))
        op = _esc(spec.get("op", "+"))
        b = _esc(spec.get("b", ""))
        return (
            '<svg viewBox="0 0 256 100" class="q-svg" role="img" aria-label="算式示意图">'
            '<circle cx="52" cy="50" r="24" fill="#f8fafc" stroke="#334155" stroke-width="1.8"/>'
            f'<text x="52" y="55" text-anchor="middle" font-size="15" font-weight="800" fill="#0f172a">{a}</text>'
            f'<text x="98" y="56" text-anchor="middle" font-size="18" font-weight="800" fill="#0f172a">{op}</text>'
            '<circle cx="144" cy="50" r="24" fill="#f8fafc" stroke="#334155" stroke-width="1.8"/>'
            f'<text x="144" y="55" text-anchor="middle" font-size="15" font-weight="800" fill="#0f172a">{b}</text>'
            '<text x="188" y="56" text-anchor="middle" font-size="16" font-weight="800" fill="#334155">=</text>'
            '<circle cx="222" cy="50" r="22" fill="#ffffff" stroke="#334155" stroke-width="1.8" stroke-dasharray="4 3"/>'
            '<text x="222" y="56" text-anchor="middle" font-size="16" font-weight="800" fill="#0f172a">?</text>'
            "</svg>"
        )

    if kind == "q_group_model":
        a = _esc(spec.get("a", ""))
        op = _esc(spec.get("op", "×"))
        b = _esc(spec.get("b", ""))
        return (
            '<svg viewBox="0 0 256 96" class="q-svg" role="img" aria-label="乘除运算图">'
            '<rect x="20" y="18" width="216" height="60" rx="10" fill="#f8fafc" stroke="#334155" stroke-width="1.6"/>'
            f'<text x="128" y="48" text-anchor="middle" font-size="17" font-weight="800" fill="#0f172a">{a} {op} {b} = ?</text>'
            '<text x="128" y="68" text-anchor="middle" font-size="11" fill="#475569">仔细列式，算完记得验算</text>'
            "</svg>"
        )

    if kind == "q_thinking_badge":
        label = _esc(spec.get("label") or "动脑想一想 · 举例说理由")
        return (
            '<svg viewBox="0 0 256 88" class="q-svg" role="img" aria-label="思维说理提示">'
            '<rect x="18" y="14" width="220" height="60" rx="10" fill="#f8fafc" stroke="#334155" stroke-width="1.5" stroke-dasharray="5 3"/>'
            f'<text x="128" y="49" text-anchor="middle" font-size="12.5" font-weight="700" fill="#0f172a">{label}</text>'
            "</svg>"
        )

    return ""


def _render_english_four_lines(rows: int = 1) -> str:
    """渲染小学英语经典【四线三格】手写练习格。"""
    blocks = []
    for _ in range(max(1, rows)):
        blocks.append(
            '<div class="en-four-line" aria-hidden="true">'
            '<span class="fl-top"></span>'
            '<span class="fl-mid-a"></span>'
            '<span class="fl-mid-b"></span>'
            '<span class="fl-bot"></span>'
            "</div>"
        )
    return '<div class="en-grid-wrap">' + "".join(blocks) + "</div>"


def _render_question_workspace(
    q: ExamQuestion,
    *,
    is_english: bool,
    opts: ExamPrintOptions,
) -> str:
    """按题型和留白档位渲染纸质手写作答区。"""
    ws_mult = {"compact": 0.72, "normal": 1.0, "spacious": 1.38}.get(opts.workspace_size, 1.0)
    qt = q.question_type

    if qt in (K12QuestionType.CHOICE, K12QuestionType.LISTENING_CHOICE):
        return ""

    if is_english:
        if qt in (K12QuestionType.DICTATION, K12QuestionType.FILL_BLANK):
            return _render_english_four_lines(1) if opts.show_answer_lines else '<div class="blank-space" style="height:26px"></div>'
        if qt == K12QuestionType.SENTENCE_ORDER:
            return _render_english_four_lines(2) if opts.show_answer_lines else '<div class="blank-space" style="height:46px"></div>'
        # READING_WRITING
        rows = 3 if opts.workspace_size == "compact" else (4 if opts.workspace_size == "normal" else 5)
        return _render_english_four_lines(rows) if opts.show_answer_lines else f'<div class="blank-space" style="height:{int(88 * ws_mult)}px"></div>'

    if qt == K12QuestionType.FILL_BLANK:
        # 题干里如已有括号/横线则仅留轻微下边距，否则补一条填写横线
        if "（ ）" in q.prompt or "（" in q.prompt or "____" in q.prompt:
            return ""
        unit_s = f"（{_esc(q.require_unit)}）" if q.require_unit else ""
        return f'<div class="fill-answer-line">答案：<span class="underline-slot"></span>{unit_s}</div>'

    if qt == K12QuestionType.CALCULATION:
        h = int(42 * ws_mult)
        cls = "calc-workbox lined" if opts.show_answer_lines else "calc-workbox"
        return f'<div class="{cls}" style="min-height:{h}px"></div>'

    if qt == K12QuestionType.WORD_PROBLEM:
        h = int(96 * ws_mult)
        if opts.show_answer_lines:
            lines_n = 3 if opts.workspace_size == "compact" else (4 if opts.workspace_size == "normal" else 5)
            ruled = "".join('<div class="ruled-line"></div>' for _ in range(lines_n))
            return (
                '<div class="word-workbox">'
                f"{ruled}"
                '<div class="answer-sentence-line">答：<span class="answer-sentence-slot"></span>。</div>'
                "</div>"
            )
        return (
            f'<div class="word-workbox plain" style="min-height:{h}px">'
            '<div class="answer-sentence-line">答：<span class="answer-sentence-slot"></span>。</div>'
            "</div>"
        )

    # READING_WRITING (数学说理/拓展题)
    lines_n = 3 if opts.workspace_size == "compact" else (4 if opts.workspace_size == "normal" else 5)
    if opts.show_answer_lines:
        return '<div class="word-workbox">' + "".join('<div class="ruled-line"></div>' for _ in range(lines_n)) + "</div>"
    return f'<div class="word-workbox plain" style="min-height:{int(86 * ws_mult)}px"></div>'


def _group_questions_into_sections(
    questions: list[ExamQuestion],
    *,
    is_english: bool,
) -> list[tuple[str, str, list[ExamQuestion]]]:
    """按连续相同题型聚合为标准试卷大题（保留原题序不破坏 seq_no）。"""
    meta_map = _SECTION_META_EN if is_english else _SECTION_META_MATH
    groups: list[tuple[K12QuestionType, list[ExamQuestion]]] = []
    for q in sorted(questions, key=lambda x: x.seq_no):
        if groups and groups[-1][0] == q.question_type:
            groups[-1][1].append(q)
        else:
            groups.append((q.question_type, [q]))

    sections: list[tuple[str, str, list[ExamQuestion]]] = []
    for idx, (qt, items) in enumerate(groups):
        cn_no = _CN_SECTION_NUMS[idx] if idx < len(_CN_SECTION_NUMS) else str(idx + 1)
        sec_name, sec_tip = meta_map.get(qt, ("综合题", "请认真审题并规范作答"))
        sec_total = round(sum(it.max_score for it in items), 1)
        sec_total_str = f"{sec_total:g}"
        heading = f"{cn_no}、{sec_name}（共 {len(items)} 题，共 {sec_total_str} 分）"
        sections.append((heading, sec_tip, items))
    return sections


def _render_student_sheet(paper: ExamPaper, opts: ExamPrintOptions) -> str:
    is_en = _is_english_paper(paper)
    ordered = sorted(paper.questions, key=lambda x: x.seq_no)
    total_score = round(sum(q.max_score for q in ordered), 1)
    est_mins = opts.duration_minutes or max(10, min(60, int(round(len(ordered) * (1.2 if opts.layout == "drill_grid" else 4.5) / 5) * 5)))

    is_drill_grid = opts.layout == "drill_grid" or (
        len(ordered) >= 8
        and not is_en
        and all(q.question_type == K12QuestionType.CALCULATION for q in ordered)
    )

    header_html = f"""
    <header class="paper-header">
      <div class="paper-meta-top">
        <span>试卷编号：<code>{_esc(paper.paper_id)}</code></span>
        <span>学段：{_esc(paper.grade)} · {_esc(paper.subject)}</span>
      </div>
      <h1 class="paper-title">{_esc(paper.title)}</h1>
      <div class="paper-subtitle">
        满分：{total_score:g} 分 ｜ 题量：{len(ordered)} 题 ｜ 建议用时：{est_mins} 分钟
      </div>
    """
    if opts.show_student_info:
        header_html += """
      <div class="student-info-bar">
        <div class="info-fields">
          <span>班级：<em class="info-line"></em></span>
          <span>姓名：<em class="info-line"></em></span>
          <span>日期：<em class="info-line short"></em>年<em class="info-line tiny"></em>月<em class="info-line tiny"></em>日</span>
        </div>
        <div class="score-box">
          <span class="score-label">得分</span>
          <span class="score-blank"></span>
        </div>
      </div>
        """
    header_html += "</header>"

    if is_drill_grid:
        cols_cls = "drill-grid cols-3" if (opts.layout == "compact" or len(ordered) >= 24) else "drill-grid cols-2"
        cell_min_h = {"compact": 40, "normal": 54, "spacious": 72}.get(opts.workspace_size, 54)
        cells: list[str] = []
        for q in ordered:
            prompt_clean = re.sub(r"^(?:请仔细)?计算[：:]\s*", "", q.prompt.strip())
            cells.append(
                f'<div class="drill-cell" style="min-height:{cell_min_h}px">'
                f'<span class="drill-no">({q.seq_no})</span>'
                f'<span class="drill-expr">{_esc(prompt_clean)}</span>'
                f'<span class="drill-ans-line"></span>'
                "</div>"
            )
        body_html = (
            '<section class="exam-section">'
            f'<div class="section-head"><strong>一、每日口算与计算练习（共 {len(ordered)} 题，满分 {total_score:g} 分）</strong>'
            '<span class="section-tip">请认真计算，分数结果请化为最简分数</span></div>'
            f'<div class="{cols_cls}">{"".join(cells)}</div>'
            "</section>"
        )
    else:
        sections = _group_questions_into_sections(ordered, is_english=is_en)
        sec_blocks: list[str] = []
        for heading, tip, items in sections:
            q_cards: list[str] = []
            for q in items:
                prompt_text = q.prompt.strip()
                choice_opts: list[tuple[str, str]] = []
                if q.question_type in (K12QuestionType.CHOICE, K12QuestionType.LISTENING_CHOICE):
                    prompt_text, choice_opts = _split_choice_prompt(prompt_text)
                    if "（" not in prompt_text and "(" not in prompt_text:
                        prompt_text = f"{prompt_text}（ &nbsp;&nbsp;&nbsp;&nbsp; ）"

                audio_badge = ""
                if q.audio_script:
                    audio_badge = (
                        f'<div class="audio-cue">🎧 <strong>听力/听写题</strong>'
                        f'（请由家长或系统播放录音 {q.audio_repeat} 遍后作答，听力原文见答案页）</div>'
                    )

                unit_hint = (
                    f' <span class="unit-pill">单位：{_esc(q.require_unit)}</span>'
                    if q.require_unit
                    else ""
                )
                tags_html = ""
                if opts.show_knowledge_tags and q.knowledge_keys:
                    tags = "".join(f'<span class="k-tag">{_esc(k)}</span>' for k in q.knowledge_keys[:2])
                    tags_html = f'<span class="k-tags">{tags}</span>'

                opts_html = ""
                if choice_opts:
                    max_opt_len = max(len(t) for _, t in choice_opts)
                    opt_cols = "opts-4" if (len(choice_opts) == 4 and max_opt_len <= 10) else ("opts-2" if max_opt_len <= 24 else "opts-1")
                    opts_html = (
                        f'<div class="choice-options {opt_cols}">'
                        + "".join(
                            f'<div class="choice-opt"><strong>{_esc(k)}.</strong> {_esc(t)}</div>'
                            for k, t in choice_opts
                        )
                        + "</div>"
                    )

                diagram_svg = render_question_diagram_svg(q.visual_diagram) if opts.show_diagrams else ""
                diagram_html = f'<div class="q-diagram">{diagram_svg}</div>' if diagram_svg else ""
                workspace_html = _render_question_workspace(q, is_english=is_en, opts=opts)

                q_cards.append(
                    f'<article class="question-item{" has-diagram" if diagram_html else ""}">'
                    '<div class="q-main">'
                    '<div class="q-prompt-row">'
                    f'<span class="q-seq">{q.seq_no}.</span>'
                    f'<div class="q-prompt-body">{audio_badge}'
                    f'<span class="q-text">{_esc(prompt_text)}</span>'
                    f'<span class="q-score">（{q.max_score:g} 分）</span>{unit_hint}{tags_html}'
                    f"{opts_html}"
                    "</div></div>"
                    f"{workspace_html}"
                    "</div>"
                    f"{diagram_html}"
                    "</article>"
                )

            sec_blocks.append(
                '<section class="exam-section">'
                f'<div class="section-head"><strong>{_esc(heading)}</strong>'
                f'<span class="section-tip">{_esc(tip)}</span></div>'
                f'<div class="section-questions">{"".join(q_cards)}</div>'
                "</section>"
            )
        body_html = "".join(sec_blocks)

    binding_html = (
        '<aside class="binding-line" aria-hidden="true">'
        '<span>装 &nbsp; · &nbsp; 订 &nbsp; · &nbsp; 线 &nbsp; · &nbsp; 内 &nbsp; · &nbsp; 不 &nbsp; · &nbsp; 要 &nbsp; · &nbsp; 答 &nbsp; · &nbsp; 题</span>'
        "</aside>"
        if opts.show_binding_line
        else ""
    )

    return (
        f'<div class="a4-sheet student-sheet{" with-binding" if opts.show_binding_line else ""}">'
        f"{binding_html}"
        '<div class="sheet-inner">'
        f"{header_html}"
        f"{body_html}"
        '<footer class="sheet-footer">'
        f'<span>K12 智能学伴 · 可打印考卷（编号：{_esc(paper.paper_id)}）</span>'
        '<span>作答完成后可拍照上传，系统自动对齐原卷批改并入错题本</span>'
        "</footer>"
        "</div></div>"
    )


def _render_answer_key_sheet(
    paper: ExamPaper,
    opts: ExamPrintOptions,
    *,
    common_pitfalls: dict[str, str] | None = None,
    page_break_before: bool = True,
) -> str:
    ordered = sorted(paper.questions, key=lambda x: x.seq_no)
    pitfalls = common_pitfalls or {}
    rows: list[str] = []
    for q in ordered:
        ans_text = q.exact_answer or "见参考解析 / 范文"
        extra_parts: list[str] = []
        if q.audio_script:
            extra_parts.append(f'<div><strong>🎧 听力/听写原文：</strong><code>{_esc(q.audio_script)}</code></div>')
        if q.accepted_answers:
            acc = " / ".join(_esc(a) for a in q.accepted_answers)
            extra_parts.append(f"<div><strong>等价正确答案：</strong>{acc}</div>")
        if q.reference_solution:
            sol = _esc(q.reference_solution).replace("\n", "<br/>")
            extra_parts.append(f"<div><strong>参考解析：</strong>{sol}</div>")
        if q.rubric_steps:
            steps = "；".join(
                f"{_esc(s.step_id)}（{s.max_score:g}分：{_esc(s.description)}）" for s in q.rubric_steps
            )
            extra_parts.append(f"<div><strong>分步采分点：</strong>{steps}</div>")
        if pitfalls.get(q.question_id):
            extra_parts.append(f'<div class="pitfall-line"><strong>💡 易错避坑提醒：</strong>{_esc(pitfalls[q.question_id])}</div>')

        rows.append(
            '<div class="key-item">'
            '<div class="key-head">'
            f'<strong>第 {q.seq_no} 题（{q.max_score:g} 分）</strong>'
            f'<span class="key-ans">标准答案：<code>{_esc(ans_text)}</code></span>'
            "</div>"
            f'<div class="key-body">{"".join(extra_parts) if extra_parts else "<div>无补充解析</div>"}</div>'
            "</div>"
        )

    brk_cls = " page-break-before" if page_break_before else ""
    return (
        f'<div class="a4-sheet answer-sheet{brk_cls}" id="answer-key-sheet">'
        '<div class="sheet-inner">'
        '<header class="paper-header answer-header">'
        f'<div class="paper-meta-top"><span>家长 / 教师核对专用</span><span>原卷编号：<code>{_esc(paper.paper_id)}</code></span></div>'
        f'<h1 class="paper-title">{_esc(paper.title)} · 参考答案与解析</h1>'
        f'<div class="paper-subtitle">{_esc(paper.grade)} · {_esc(paper.subject)} ｜ 共 {len(ordered)} 题</div>'
        "</header>"
        f'<div class="key-list">{"".join(rows)}</div>'
        '<footer class="sheet-footer">'
        '<span>K12 智能学伴 · 教师/家长答案解析页（建议单独剪下或单页打印）</span>'
        f'<span>试卷编号：{_esc(paper.paper_id)}</span>'
        "</footer>"
        "</div></div>"
    )


def export_exam_printable_html(
    paper: ExamPaper,
    *,
    options: ExamPrintOptions | None = None,
    common_pitfalls: dict[str, str] | None = None,
) -> str:
    """生成 100% 离线自包含、A4 印刷级排版的考卷打印 HTML（支持直接浏览器打印、另存 PDF 与下载）。"""
    opts = options or ExamPrintOptions()
    safe_title = _esc(paper.title)

    sheets_parts: list[str] = []
    if not opts.answer_key_only:
        sheets_parts.append(_render_student_sheet(paper, opts))
    if opts.answer_key_only or opts.include_answer_key:
        sheets_parts.append(
            _render_answer_key_sheet(
                paper,
                opts,
                common_pitfalls=common_pitfalls,
                page_break_before=not opts.answer_key_only,
            )
        )

    compact_cls = " layout-compact" if opts.layout == "compact" else ""
    auto_print_script = (
        "<script>window.addEventListener('load',function(){setTimeout(function(){window.print();},180);});</script>"
        if opts.auto_print
        else ""
    )
    toggle_btn_html = (
        '<button type="button" class="tb-btn secondary" onclick="toggleAnswerKey()">👁️ 显示/隐藏答案页</button>'
        if (opts.include_answer_key and not opts.answer_key_only)
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width,initial-scale=1.0" />
<title>{safe_title} - 可打印考卷</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 13mm 14mm 14mm 14mm;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    background: #eef2f7;
    color: #0f172a;
    font-family: "Songti SC", "SimSun", "Noto Serif CJK SC", "PingFang SC", "Microsoft YaHei", serif;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  .print-toolbar {{
    position: sticky;
    top: 0;
    z-index: 50;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 20px;
    background: #0f172a;
    color: #f8fafc;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
    font-size: 13px;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.18);
  }}
  .print-toolbar .tb-actions {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .tb-btn {{
    border: 0;
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 700;
    cursor: pointer;
    background: #2563eb;
    color: #fff;
  }}
  .tb-btn.secondary {{ background: #334155; color: #f8fafc; }}
  .tb-btn:hover {{ opacity: 0.92; }}

  .sheets-wrap {{
    max-width: 210mm;
    margin: 16px auto 28px;
    padding: 0 8px;
  }}
  .a4-sheet {{
    position: relative;
    background: #ffffff;
    width: 100%;
    min-height: 270mm;
    padding: 15mm 16mm 14mm 16mm;
    margin-bottom: 18px;
    border-radius: 6px;
    box-shadow: 0 4px 22px rgba(15, 23, 42, 0.12);
    display: flex;
    flex-direction: column;
  }}
  .a4-sheet.with-binding {{ padding-left: 24mm; }}
  .binding-line {{
    position: absolute;
    left: 6mm;
    top: 12mm;
    bottom: 12mm;
    width: 12mm;
    border-right: 1.5px dashed #475569;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #475569;
    font-size: 11px;
    letter-spacing: 2px;
  }}
  .binding-line span {{
    writing-mode: vertical-rl;
    text-orientation: upright;
  }}
  .sheet-inner {{ flex: 1; display: flex; flex-direction: column; }}

  .paper-header {{
    border-bottom: 2px solid #0f172a;
    padding-bottom: 10px;
    margin-bottom: 14px;
  }}
  .paper-meta-top {{
    display: flex;
    justify-content: space-between;
    font-size: 11px;
    color: #475569;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif;
    margin-bottom: 6px;
  }}
  .paper-meta-top code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    background: #f1f5f9;
    padding: 1px 5px;
    border-radius: 4px;
    color: #0f172a;
  }}
  .paper-title {{
    margin: 0;
    text-align: center;
    font-size: 21px;
    font-weight: 800;
    letter-spacing: 1px;
    color: #0f172a;
  }}
  .paper-subtitle {{
    margin-top: 5px;
    text-align: center;
    font-size: 12.5px;
    color: #334155;
  }}
  .student-info-bar {{
    margin-top: 12px;
    padding-top: 8px;
    border-top: 1px dashed #cbd5e1;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    font-size: 13px;
  }}
  .info-fields {{
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    align-items: baseline;
  }}
  .info-line {{
    display: inline-block;
    width: 78px;
    border-bottom: 1px solid #0f172a;
    margin: 0 2px;
  }}
  .info-line.short {{ width: 40px; }}
  .info-line.tiny {{ width: 22px; }}
  .score-box {{
    display: inline-flex;
    align-items: center;
    border: 1.5px solid #0f172a;
    border-radius: 4px;
    overflow: hidden;
    flex-shrink: 0;
  }}
  .score-label {{
    background: #f1f5f9;
    padding: 3px 8px;
    font-size: 12px;
    font-weight: 700;
    border-right: 1px solid #0f172a;
  }}
  .score-blank {{
    display: inline-block;
    width: 54px;
    height: 22px;
  }}

  .exam-section {{ margin-bottom: 16px; }}
  .section-head {{
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px;
    background: #f8fafc;
    border-left: 3.5px solid #0f172a;
    padding: 5px 10px;
    margin-bottom: 10px;
    font-size: 14.5px;
    break-after: avoid;
    page-break-after: avoid;
  }}
  .section-tip {{
    font-size: 11.5px;
    color: #475569;
    font-weight: 400;
  }}

  .question-item {{
    padding: 8px 4px 10px;
    border-bottom: 1px dotted #e2e8f0;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .question-item:last-child {{ border-bottom: 0; }}
  .question-item.has-diagram {{
    display: grid;
    grid-template-columns: minmax(0, 1fr) 215px;
    gap: 12px;
    align-items: start;
  }}
  .q-prompt-row {{
    display: flex;
    align-items: flex-start;
    gap: 6px;
    font-size: 14.5px;
    line-height: 1.7;
  }}
  .q-seq {{ font-weight: 800; min-width: 22px; }}
  .q-prompt-body {{ flex: 1; min-width: 0; }}
  .q-text {{ white-space: pre-wrap; }}
  .q-score {{ font-size: 12px; color: #475569; font-weight: 600; }}
  .unit-pill {{
    display: inline-block;
    font-size: 11px;
    border: 1px solid #94a3b8;
    border-radius: 4px;
    padding: 0 5px;
    margin-left: 4px;
    color: #334155;
  }}
  .k-tags {{ margin-left: 6px; }}
  .k-tag {{
    display: inline-block;
    font-size: 10.5px;
    background: #f1f5f9;
    color: #475569;
    border-radius: 4px;
    padding: 0 5px;
    margin-right: 4px;
  }}
  .audio-cue {{
    margin-bottom: 4px;
    padding: 3px 8px;
    border: 1px dashed #64748b;
    border-radius: 4px;
    background: #f8fafc;
    font-size: 12px;
    color: #334155;
  }}

  .choice-options {{
    display: grid;
    gap: 6px 16px;
    margin-top: 6px;
    padding-left: 2px;
    font-size: 14px;
  }}
  .choice-options.opts-4 {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
  .choice-options.opts-2 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .choice-options.opts-1 {{ grid-template-columns: 1fr; }}

  .q-diagram {{
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px;
    background: #ffffff;
    text-align: center;
  }}
  .q-svg {{ width: 100%; max-width: 200px; height: auto; display: block; margin: 0 auto; }}

  .fill-answer-line {{
    margin-top: 8px;
    padding-left: 28px;
    font-size: 13.5px;
    color: #334155;
  }}
  .underline-slot {{
    display: inline-block;
    width: 140px;
    border-bottom: 1.2px solid #0f172a;
    margin: 0 4px;
  }}
  .calc-workbox {{
    margin: 8px 0 2px 28px;
    border-radius: 4px;
  }}
  .calc-workbox.lined {{
    border: 1px dashed #cbd5e1;
    background: repeating-linear-gradient(
      to bottom,
      transparent 0px,
      transparent 23px,
      #f1f5f9 23px,
      #f1f5f9 24px
    );
  }}
  .word-workbox {{
    margin: 8px 0 4px 28px;
  }}
  .word-workbox.plain {{
    display: flex;
    flex-direction: column;
    justify-content: flex-end;
  }}
  .ruled-line {{
    height: 25px;
    border-bottom: 1px dashed #cbd5e1;
  }}
  .answer-sentence-line {{
    margin-top: 10px;
    font-size: 13.5px;
    color: #0f172a;
  }}
  .answer-sentence-slot {{
    display: inline-block;
    width: 72%;
    border-bottom: 1px solid #0f172a;
  }}

  /* 小学英语经典四线三格 */
  .en-grid-wrap {{ margin: 8px 0 4px 28px; display: flex; flex-direction: column; gap: 10px; }}
  .en-four-line {{
    position: relative;
    height: 30px;
    width: 100%;
  }}
  .en-four-line span {{
    position: absolute;
    left: 0;
    right: 0;
    display: block;
  }}
  .en-four-line .fl-top {{ top: 0; border-top: 1px solid #94a3b8; }}
  .en-four-line .fl-mid-a {{ top: 10px; border-top: 1px dashed #94a3b8; }}
  .en-four-line .fl-mid-b {{ top: 20px; border-top: 1.2px solid #dc2626; opacity: 0.55; }}
  .en-four-line .fl-bot {{ top: 30px; border-top: 1px solid #94a3b8; }}

  /* 口算打印卡多列网格 */
  .drill-grid {{
    display: grid;
    gap: 10px 18px;
    margin-top: 8px;
  }}
  .drill-grid.cols-2 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .drill-grid.cols-3 {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
  .drill-cell {{
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 6px 8px;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    font-size: 15px;
    font-family: ui-monospace, SFMono-Regular, Menlo, "PingFang SC", monospace;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .drill-no {{ font-size: 12px; color: #64748b; min-width: 26px; }}
  .drill-expr {{ font-weight: 700; white-space: nowrap; }}
  .drill-ans-line {{ flex: 1; border-bottom: 1.2px solid #334155; min-width: 34px; height: 16px; }}

  /* 教师/家长答案解析页 */
  .answer-header {{ border-bottom-color: #334155; }}
  .key-list {{ display: flex; flex-direction: column; gap: 10px; }}
  .key-item {{
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 8px 12px;
    break-inside: avoid;
    page-break-inside: avoid;
    font-size: 13px;
    line-height: 1.65;
  }}
  .key-head {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 8px;
    padding-bottom: 4px;
    margin-bottom: 5px;
    border-bottom: 1px dashed #e2e8f0;
  }}
  .key-ans code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    background: #f1f5f9;
    padding: 1px 6px;
    border-radius: 4px;
    font-weight: 700;
  }}
  .pitfall-line {{ margin-top: 3px; color: #92400e; }}

  .sheet-footer {{
    margin-top: auto;
    padding-top: 12px;
    border-top: 1px solid #e2e8f0;
    display: flex;
    justify-content: space-between;
    font-size: 10.5px;
    color: #64748b;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif;
  }}

  /* 紧凑省纸模式 */
  .layout-compact .a4-sheet {{ padding: 11mm 13mm 11mm 13mm; }}
  .layout-compact .a4-sheet.with-binding {{ padding-left: 21mm; }}
  .layout-compact .paper-title {{ font-size: 18px; }}
  .layout-compact .q-prompt-row {{ font-size: 13px; line-height: 1.5; }}
  .layout-compact .question-item {{ padding: 5px 2px 6px; }}
  .layout-compact .exam-section {{ margin-bottom: 10px; }}
  .layout-compact .ruled-line {{ height: 20px; }}

  .page-break-before {{
    break-before: page;
    page-break-before: always;
  }}
  .hidden-answer {{ display: none !important; }}

  @media print {{
    html, body {{ background: #ffffff !important; }}
    .no-print {{ display: none !important; }}
    .sheets-wrap {{ max-width: none; margin: 0; padding: 0; }}
    .a4-sheet {{
      min-height: auto;
      margin: 0;
      padding: 0;
      box-shadow: none;
      border-radius: 0;
    }}
    .a4-sheet.with-binding {{ padding-left: 14mm; }}
    .binding-line {{ left: 0; top: 0; bottom: 0; width: 10mm; }}
  }}
</style>
</head>
<body class="{compact_cls.strip()}">
  <div class="print-toolbar no-print">
    <div><strong>🖨️ K12 考卷打印预览</strong> · {safe_title}</div>
    <div class="tb-actions">
      {toggle_btn_html}
      <button type="button" class="tb-btn" onclick="window.print()">🖨️ 立即打印 / 另存为 PDF</button>
    </div>
  </div>
  <main class="sheets-wrap">
    {"".join(sheets_parts)}
  </main>
  <script>
    function toggleAnswerKey() {{
      var el = document.getElementById('answer-key-sheet');
      if (el) el.classList.toggle('hidden-answer');
    }}
  </script>
  {auto_print_script}
</body>
</html>"""
