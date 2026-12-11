"""小学英语确定性校验引擎（english_verifier.py）。

对标 `math_verifier.py`，在无需调用 LLM 的情况下对小学英语常见客观/半客观题型做出精准、温和、不冤枉孩子的判定：
1. 单词/短语听写与拼写填空（`verify_english_spelling`）：
   - 自动归一化弯引号、多余空格、平板/手机自动首字母大写（普通名词不误扣分）；
   - 精准识别专有名词小写（如 `monday`/`china`/`english`/`i`）给 80% 部分分并标 `FORMAT_INCOMPLETE`；
   - 基于 Levenshtein 编辑距离与相邻字母颠倒识别（如 `aple`、`form/from`）区分笔误（`CARELESS_CALCULATION`）与词汇未掌握（`CONCEPT_GAP`），并高亮差异字母位置；
2. 句子/连词成句校验（`verify_english_sentence`）：
   - 内置小学英语高频缩写等价表（`I'm` ↔ `I am`、`don't` ↔ `do not`、`what's` ↔ `what is`、`let's` ↔ `let us` 等）；
   - 区分“完全满分”、“词序对但漏首字母大写或句尾标点（80% 部分分）”、“词袋对但语序错（连词成句典型错）”；
   - 确定性捕捉高频小学语法陷阱：`a` + 元音音素（`a apple`）、`There have` 中式表达、主谓 `am/is/are` 搭配错、`did/does` 后动词未回原形；
3. 连词成句词袋自检（`validate_sentence_order_tokens`）：供 E3 出题校验复用，杜绝少词/多词废题。
"""

from __future__ import annotations

from collections import Counter
import re

from pydantic import BaseModel, Field

from .schemas import K12MistakeType


class EnglishVerifyOutcome(BaseModel):
    """英语确定性校验结果。"""

    is_full_score: bool
    awarded_score: float = Field(ge=0)
    max_score: float = Field(gt=0)
    mistake_types: list[K12MistakeType] = Field(default_factory=list)
    feedback: str
    spelling_diff: str = ""
    grammar_notes: list[str] = Field(default_factory=list)
    normalized_student: str = ""
    normalized_expected: str = ""


# 小学高频缩写 -> 完整形式等价表（全部小写匹配）
_CONTRACTIONS: tuple[tuple[str, str], ...] = (
    (r"\bi'm\b", "i am"),
    (r"\byou're\b", "you are"),
    (r"\bwe're\b", "we are"),
    (r"\bthey're\b", "they are"),
    (r"\bhe's\b", "he is"),
    (r"\bshe's\b", "she is"),
    (r"\bit's\b", "it is"),
    (r"\bthat's\b", "that is"),
    (r"\bwhat's\b", "what is"),
    (r"\bwhere's\b", "where is"),
    (r"\bwho's\b", "who is"),
    (r"\bhow's\b", "how is"),
    (r"\bthere's\b", "there is"),
    (r"\bhere's\b", "here is"),
    (r"\bname's\b", "name is"),
    (r"\bdinner's\b", "dinner is"),
    (r"\blet's\b", "let us"),
    (r"\bdon't\b", "do not"),
    (r"\bdoesn't\b", "does not"),
    (r"\bdidn't\b", "did not"),
    (r"\bcan't\b", "cannot"),
    (r"\bcannot\b", "cannot"),
    (r"\bwon't\b", "will not"),
    (r"\bisn't\b", "is not"),
    (r"\baren't\b", "are not"),
    (r"\bwasn't\b", "was not"),
    (r"\bweren't\b", "were not"),
    (r"\bhaven't\b", "have not"),
    (r"\bhasn't\b", "has not"),
    (r"\bi'd\b", "i would"),
    (r"\bi'll\b", "i will"),
    (r"\bwe'll\b", "we will"),
    (r"\bhe'll\b", "he will"),
    (r"\bshe'll\b", "she will"),
    (r"\bthey'll\b", "they will"),
    (r"\bi've\b", "i have"),
)

# 小学必背必须首字母大写的专有名词集合（星期、月份、国家语言、人称 I、PEP 常见人名）
_PROPER_NOUNS_LOWER: frozenset[str] = frozenset(
    {
        "i",
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
        "january", "february", "march", "april", "may", "june",
        "july", "august", "september", "october", "november", "december",
        "china", "chinese", "english", "uk", "usa", "canada", "australia",
        "beijing", "shanghai", "london", "sydney", "canberra", "turpan",
        "mike", "sarah", "john", "amy", "oliver", "zoom", "zip",
        "wu", "binbin", "chen", "jie", "zhang", "peng", "miss", "mr", "mrs", "ms", "white", "jones",
    }
)

# 必须用 an 的小学高频元音音素开头词
_AN_WORDS: frozenset[str] = frozenset(
    {
        "apple", "ant", "arm", "art", "actor", "actress", "astronaut",
        "egg", "elephant", "eraser", "english", "evening", "email", "ear", "eye",
        "ice", "idea", "island", "insect", "interesting", "italian",
        "orange", "old", "onion", "office", "owl", "octopus",
        "umbrella", "uncle", "hour", "honest",
    }
)
# 虽然元音字母开头但发辅音音素 /j/，必须用 a 的小学高频词
_A_EXCEPTION_WORDS: frozenset[str] = frozenset({"university", "useful", "uniform", "ufo", "european"})

_PAST_NON_BASE_AFTER_DID: dict[str, str] = {
    "went": "go",
    "did": "do",
    "saw": "see",
    "ate": "eat",
    "bought": "buy",
    "took": "take",
    "slept": "sleep",
    "had": "have",
    "played": "play",
    "watched": "watch",
    "cleaned": "clean",
    "stayed": "stay",
    "visited": "visit",
}


def normalize_quotes_and_spaces(text: str) -> str:
    """统一弯引号、中文标点、多余空白。"""
    s = (text or "").strip()
    s = s.replace("’", "'").replace("‘", "'").replace("`", "'")
    s = s.replace("？", "?").replace("！", "!").replace("。", ".").replace("，", ",")
    s = re.sub(r"\s+", " ", s)
    # 去掉标点前的多余空格（如 "Hello !" -> "Hello!"）
    s = re.sub(r"\s+([?.!,])", r"\1", s)
    return s.strip()


def expand_english_contractions(text: str) -> str:
    """将常见英语缩写归一化为完整形式（小写），用于语义等价比对。"""
    s = normalize_quotes_and_spaces(text).lower()
    for pat, repl in _CONTRACTIONS:
        s = re.sub(pat, repl, s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def strip_sentence_punctuation(text: str) -> str:
    """移除句子中的标点符号并压缩空格（保留词内撇号与连字符）。"""
    s = normalize_quotes_and_spaces(text)
    s = re.sub(r"[?.!,;:\"]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_word_tokens(text: str) -> list[str]:
    """提取小写词序列（用于连词成句词袋核对）。"""
    s = expand_english_contractions(strip_sentence_punctuation(text))
    return [tok for tok in re.findall(r"[a-z0-9'-]+", s) if tok]


def levenshtein_distance(a: str, b: str) -> int:
    """计算两个字符串的 Levenshtein 编辑距离（支持识别单字母错/漏/多/相邻颠倒）。"""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _is_adjacent_transposition(a: str, b: str) -> bool:
    """判断是否仅仅是相邻两个字母写反（如 `form` vs `from`、`teh` vs `the`）。"""
    if len(a) != len(b) or a == b:
        return False
    diffs = [i for i in range(len(a)) if a[i] != b[i]]
    return len(diffs) == 2 and diffs[1] == diffs[0] + 1 and a[diffs[0]] == b[diffs[1]] and a[diffs[1]] == b[diffs[0]]


def format_spelling_diff(student: str, expected: str) -> str:
    """生成孩子一眼能看懂的拼写差异对比（标注缺失或出错的字母）。"""
    s = student.strip()
    e = expected.strip()
    if not s or not e or s.lower() == e.lower():
        return ""
    # 找出最长公共前缀与后缀，精准框出中间出错片段
    sl, el = s.lower(), e.lower()
    pre = 0
    while pre < min(len(sl), len(el)) and sl[pre] == el[pre]:
        pre += 1
    suf = 0
    while suf < min(len(sl) - pre, len(el) - pre) and sl[len(sl) - 1 - suf] == el[len(el) - 1 - suf]:
        suf += 1
    e_mid = e[pre : len(e) - suf] if suf else e[pre:]
    e_pre = e[:pre]
    e_suf = e[len(e) - suf :] if suf else ""
    highlighted_expected = f"{e_pre}[{e_mid}]{e_suf}" if e_mid else e
    return f"你的拼写 `{s}` → 正确拼写 `{highlighted_expected}`"


def detect_common_english_grammar_pitfalls(student: str, expected: str = "") -> list[str]:
    """确定性捕捉小学英语高频语法错误（返回温和的中文提示列表）。"""
    notes: list[str] = []
    s_norm = normalize_quotes_and_spaces(student)
    s_low = s_norm.lower()

    # 1) a / an 冠词误用
    for m in re.finditer(r"\ba\s+([a-z]+)\b", s_low):
        nxt = m.group(1)
        if nxt in _AN_WORDS:
            notes.append(f"`{nxt}` 以元音音素开头，前面要用 `an {nxt}`，不能用 `a {nxt}`。")
    for m in re.finditer(r"\ban\s+([a-z]+)\b", s_low):
        nxt = m.group(1)
        if nxt in _A_EXCEPTION_WORDS:
            notes.append(f"`{nxt}` 虽然以元音字母开头，但首音素是辅音 /j/，应用 `a {nxt}`。")

    # 2) 中式英语 There have / There has
    if re.search(r"\bthere\s+(?:have|has)\b", s_low):
        notes.append("表示“某处有某物”只能用 `There is / There are`，不能写成 `There have`。")

    # 3) Be 动词主谓搭配错
    if re.search(r"\b(?:he|she|it)\s+are\b", s_low):
        notes.append("`he / she / it` 是第三人称单数，Be 动词要搭配 `is`，不能用 `are`。")
    if re.search(r"\b(?:you|we|they)\s+is\b", s_low):
        notes.append("`you / we / they` 要搭配 `are`，不能用 `is`。")
    if re.search(r"\bi\s+(?:is|are)\b", s_low):
        notes.append("`I` 永远搭配 `am`（I am / I'm）。")

    # 4) did 后动词未回原形
    for past_v, base_v in _PAST_NON_BASE_AFTER_DID.items():
        if re.search(rf"\b(?:did|didn't)\b[^?.!]{{0,24}}\b{past_v}\b", s_low):
            notes.append(f"句中已经有了 `did / didn't`，动词 `{past_v}` 要打回原形 `{base_v}`。")
            break

    # 5) does 后动词未回原形（常见三单）
    if re.search(r"\b(?:does|doesn't)\b[^?.!]{0,24}\b(?:likes|lives|goes|watches|plays|has|eats|reads)\b", s_low):
        notes.append("请出助动词 `does / doesn't` 后，后面的实义动词要打回原形（去掉 `-s / -es`）。")

    # 6) 情态动词 can / should 后加了 -s
    if re.search(r"\b(?:can|can't|should)\s+(?:swims|plays|sings|dances|runs|eats|goes)\b", s_low):
        notes.append("情态动词 `can / should` 后面必须接动词原形。")

    # 7) 专有名词或人称 I 漏大写（仅当参考答案存在大写要求时提示）
    if expected:
        for tok in re.findall(r"\b[A-Za-z]+\b", expected):
            if tok[0].isupper() and tok.lower() in _PROPER_NOUNS_LOWER:
                if re.search(rf"\b{re.escape(tok.lower())}\b", s_norm):
                    notes.append(f"`{tok}` 是专有名词或人称代词 `I`，首字母必须大写。")
                    break

    return list(dict.fromkeys(notes))


def _has_proper_noun_case_error(student: str, expected: str) -> bool:
    """检查是否存在专有名词/人称 `I` 漏写大写的情况。"""
    s_tokens = re.findall(r"\b[A-Za-z]+\b", student)
    e_tokens = re.findall(r"\b[A-Za-z]+\b", expected)
    if len(s_tokens) != len(e_tokens):
        return False
    for st, et in zip(s_tokens, e_tokens, strict=True):
        if st.lower() == et.lower() and et[0].isupper() and not st[0].isupper():
            if et.lower() in _PROPER_NOUNS_LOWER:
                return True
    return False


def verify_english_spelling(
    student_answer: str,
    expected_answer: str,
    *,
    max_score: float = 10.0,
    accepted_answers: list[str] | None = None,
    require_case_sensitive: bool = False,
) -> EnglishVerifyOutcome:
    """校验英语单词/短语听写与拼写填空（确定性 + 编辑距离笔误诊断 + 专有名词大小写检查）。"""
    s_raw = normalize_quotes_and_spaces(student_answer)
    candidates = [normalize_quotes_and_spaces(expected_answer)]
    if accepted_answers:
        for item in accepted_answers:
            c = normalize_quotes_and_spaces(item)
            if c and c not in candidates:
                candidates.append(c)
    primary_expected = candidates[0] if candidates else ""

    if not s_raw:
        return EnglishVerifyOutcome(
            is_full_score=False,
            awarded_score=0.0,
            max_score=max_score,
            mistake_types=[K12MistakeType.STRATEGY_STUCK],
            feedback="这道听写/拼写题还没有作答哦！再听一遍发音，按自然拼读一个音节一个音节拼出来试试。",
            normalized_student="",
            normalized_expected=primary_expected,
        )

    # 1) 精确匹配或缩写等价匹配
    s_expanded = expand_english_contractions(strip_sentence_punctuation(s_raw))
    for cand in candidates:
        if s_raw == cand:
            return EnglishVerifyOutcome(
                is_full_score=True,
                awarded_score=round(max_score, 2),
                max_score=max_score,
                mistake_types=[],
                feedback="拼写完全正确，发音和字母记得非常牢！",
                normalized_student=s_raw,
                normalized_expected=cand,
            )

    # 2) 忽略大小写与末尾标点完全一致
    s_clean_low = strip_sentence_punctuation(s_raw).lower()
    for cand in candidates:
        c_clean_low = strip_sentence_punctuation(cand).lower()
        c_expanded = expand_english_contractions(strip_sentence_punctuation(cand))
        if s_clean_low == c_clean_low or s_expanded == c_expanded:
            # 检查是否触发专有名词大小写或严格大小写扣分
            if _has_proper_noun_case_error(s_raw, cand) or (require_case_sensitive and s_raw != cand):
                partial = round(max_score * 0.8, 2)
                return EnglishVerifyOutcome(
                    is_full_score=False,
                    awarded_score=partial,
                    max_score=max_score,
                    mistake_types=[K12MistakeType.FORMAT_INCOMPLETE],
                    feedback=f"字母拼对了，但注意大小写规范：应写为 `{cand}`（星期、月份、人名、国家、语言和 `I` 首字母必须大写哦）。",
                    normalized_student=s_raw,
                    normalized_expected=cand,
                )
            # 普通名词被手机/平板自动大写首字母（如 Apple vs apple）不冤枉扣分
            return EnglishVerifyOutcome(
                is_full_score=True,
                awarded_score=round(max_score, 2),
                max_score=max_score,
                mistake_types=[],
                feedback="拼写正确，很棒！",
                normalized_student=s_raw,
                normalized_expected=cand,
            )

    # 3) 计算与最接近标答的编辑距离，区分近形笔误 vs 词汇未掌握
    best_cand = primary_expected
    best_dist = 999
    for cand in candidates:
        d = levenshtein_distance(s_clean_low, strip_sentence_punctuation(cand).lower())
        if d < best_dist:
            best_dist = d
            best_cand = cand

    diff_str = format_spelling_diff(s_raw, best_cand)
    grammar_notes = detect_common_english_grammar_pitfalls(s_raw, best_cand)
    c_len = len(strip_sentence_punctuation(best_cand))
    transposed = _is_adjacent_transposition(s_clean_low, strip_sentence_punctuation(best_cand).lower())

    if transposed or best_dist == 1 or (best_dist == 2 and c_len >= 6):
        partial = round(max_score * 0.3, 2) if c_len >= 4 else 0.0
        reason = "有两个相邻字母写反了" if transposed else f"只差了 {best_dist} 个字母的小笔误"
        extra = f" 语法提示：{' '.join(grammar_notes)}" if grammar_notes else ""
        return EnglishVerifyOutcome(
            is_full_score=False,
            awarded_score=partial,
            max_score=max_score,
            mistake_types=[K12MistakeType.CARELESS_CALCULATION],
            feedback=f"非常接近啦！{reason}：{diff_str}。放慢语速再听一遍，把容易漏掉的字母多写两遍！{extra}",
            spelling_diff=diff_str,
            grammar_notes=grammar_notes,
            normalized_student=s_raw,
            normalized_expected=best_cand,
        )

    extra = f" 另外注意：{' '.join(grammar_notes)}" if grammar_notes else ""
    return EnglishVerifyOutcome(
        is_full_score=False,
        awarded_score=0.0,
        max_score=max_score,
        mistake_types=[K12MistakeType.CONCEPT_GAP],
        feedback=f"这个词还没记牢哦：{diff_str}。建议先点击 0.75x 慢速再听两遍，按读音拆开记！{extra}",
        spelling_diff=diff_str,
        grammar_notes=grammar_notes,
        normalized_student=s_raw,
        normalized_expected=best_cand,
    )


def verify_english_sentence(
    student_answer: str,
    expected_answer: str,
    *,
    max_score: float = 10.0,
    accepted_answers: list[str] | None = None,
    require_punctuation: bool = True,
    require_capitalization: bool = True,
) -> EnglishVerifyOutcome:
    """校验英语句子题 / 连词成句（支持缩写等价、首字母大写与句尾标点精细部分分、词袋语序诊断）。"""
    s_raw = normalize_quotes_and_spaces(student_answer)
    candidates = [normalize_quotes_and_spaces(expected_answer)]
    if accepted_answers:
        for item in accepted_answers:
            c = normalize_quotes_and_spaces(item)
            if c and c not in candidates:
                candidates.append(c)
    primary_expected = candidates[0] if candidates else ""

    if not s_raw:
        return EnglishVerifyOutcome(
            is_full_score=False,
            awarded_score=0.0,
            max_score=max_score,
            mistake_types=[K12MistakeType.STRATEGY_STUCK],
            feedback="这道连词成句/句型题还没有填写哦！先找主语（谁）和动词（做什么），再注意结尾标点。",
            normalized_student="",
            normalized_expected=primary_expected,
        )

    s_exp = expand_english_contractions(strip_sentence_punctuation(s_raw))
    s_end_punct = s_raw[-1] if s_raw and s_raw[-1] in ".?!" else ""
    s_starts_upper = bool(s_raw) and s_raw[0].isupper()

    # 1) 检查是否与任一候选答案语义完全一致（含缩写等价）
    matched_cand: str | None = None
    for cand in candidates:
        c_exp = expand_english_contractions(strip_sentence_punctuation(cand))
        if s_exp == c_exp:
            matched_cand = cand
            break

    if matched_cand is not None:
        format_issues: list[str] = []
        c_end_punct = matched_cand[-1] if matched_cand and matched_cand[-1] in ".?!" else ""
        if require_capitalization and matched_cand[0].isupper() and not s_starts_upper:
            format_issues.append("句子开头首字母漏大写")
        if _has_proper_noun_case_error(strip_sentence_punctuation(s_raw), strip_sentence_punctuation(matched_cand)):
            format_issues.append("句中专有名词或 `I` 漏大写")
        if require_punctuation and c_end_punct:
            if not s_end_punct:
                format_issues.append(f"句尾漏写标点 `{c_end_punct}`")
            elif c_end_punct == "?" and s_end_punct != "?":
                format_issues.append("疑问句句尾应用问号 `?`")

        if not format_issues:
            return EnglishVerifyOutcome(
                is_full_score=True,
                awarded_score=round(max_score, 2),
                max_score=max_score,
                mistake_types=[],
                feedback="语序、大小写和标点全部正确，非常规范！",
                normalized_student=s_raw,
                normalized_expected=matched_cand,
            )

        partial = round(max_score * 0.8, 2)
        return EnglishVerifyOutcome(
            is_full_score=False,
            awarded_score=partial,
            max_score=max_score,
            mistake_types=[K12MistakeType.FORMAT_INCOMPLETE],
            feedback=f"句子语序完全正确！可惜在书写规范上扣了一点分（{'、'.join(format_issues)}）。规范写法：`{matched_cand}`。",
            grammar_notes=format_issues,
            normalized_student=s_raw,
            normalized_expected=matched_cand,
        )

    # 2) 检查是否“词袋全对，只是语序排错”（连词成句最典型错误）
    s_toks = extract_word_tokens(s_raw)
    c_toks = extract_word_tokens(primary_expected)
    grammar_notes = detect_common_english_grammar_pitfalls(s_raw, primary_expected)

    if s_toks and Counter(s_toks) == Counter(c_toks):
        partial = round(max_score * 0.2, 2)
        return EnglishVerifyOutcome(
            is_full_score=False,
            awarded_score=partial,
            max_score=max_score,
            mistake_types=[K12MistakeType.CONCEPT_GAP],
            feedback=(
                f"所有单词都用上了，但英语语序排错了哦！规范语序应为：`{primary_expected}`。"
                "（小窍门：陈述句先主语后动词，疑问句把疑问词/助动词放最前面。）"
            ),
            grammar_notes=grammar_notes,
            normalized_student=s_raw,
            normalized_expected=primary_expected,
        )

    # 3) 单词缺失、多词或语法错误
    missing = list((Counter(c_toks) - Counter(s_toks)).elements())
    extra = list((Counter(s_toks) - Counter(c_toks)).elements())
    detail_parts: list[str] = []
    if missing:
        detail_parts.append(f"漏了或写错了词：`{', '.join(missing[:4])}`")
    if extra:
        detail_parts.append(f"多出/用错词：`{', '.join(extra[:4])}`")
    if grammar_notes:
        detail_parts.extend(grammar_notes)
    detail_text = "；".join(detail_parts) if detail_parts else "与参考句型不符"

    return EnglishVerifyOutcome(
        is_full_score=False,
        awarded_score=0.0,
        max_score=max_score,
        mistake_types=[K12MistakeType.CONCEPT_GAP],
        feedback=f"句子还差一点点：{detail_text}。规范参考：`{primary_expected}`。",
        grammar_notes=grammar_notes,
        normalized_student=s_raw,
        normalized_expected=primary_expected,
    )


def validate_sentence_order_tokens(prompt_words: list[str], reference_sentence: str) -> tuple[bool, str]:
    """校验连词成句题目的打乱词袋是否与标准答案严格一致（供出题质检使用，杜绝少词/多词废题）。"""
    given = Counter(
        tok
        for item in prompt_words
        for tok in re.findall(r"[a-z0-9'-]+", normalize_quotes_and_spaces(item).lower())
    )
    expected = Counter(
        re.findall(r"[a-z0-9'-]+", strip_sentence_punctuation(reference_sentence).lower())
    )
    if given == expected:
        return True, "ok"
    missing = list((expected - given).elements())
    extra = list((given - expected).elements())
    return False, f"词袋不一致：缺词={missing}, 多词={extra}"
