"""中小学确定性数学与客观题验算引擎（math_verifier）。

核心原则：绝不把“算术、等值分数、约分、单位、选择题、带余除法、比与比例、简单方程、复名数、含 π 计算”
全丢给大模型心算！
通过 Python `fractions.Fraction`、`sympy` 安全求值与规则引擎做 100% 确定性校验，能精准区分：
- 完全正确（满分）
- 数值等价但未化简为最简分数 / 最简整数比（如 `3/6` vs `1/2`、`6:8` vs `3:4`）-> 扣规范分，标 `FORMAT_INCOMPLETE`
- 数值正确但漏写/写错单位（如 `20` vs `20厘米`）-> 扣规范分，标 `FORMAT_INCOMPLETE`
- 同分母分数相加把分母也相加（如 `1/8 + 3/8 = 4/16`）-> 精准识别 `CONCEPT_GAP`
- 带余除法余数大于等于除数（如 `17 ÷ 3 = 4……5`）-> 精准识别 `CONCEPT_GAP`
- 未作答空白 -> 0 分，标 `STRATEGY_STUCK` 并给出温和起步提示
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
import re

from .schemas import K12MistakeType

# 常见中小学数学单位同义归一化表
UNIT_ALIASES: dict[str, str] = {
    "km": "千米",
    "千米": "千米",
    "公里": "千米",
    "m": "米",
    "米": "米",
    "dm": "分米",
    "分米": "分米",
    "cm": "厘米",
    "厘米": "厘米",
    "mm": "毫米",
    "毫米": "毫米",
    "m2": "平方米",
    "m²": "平方米",
    "平方米": "平方米",
    "dm2": "平方分米",
    "dm²": "平方分米",
    "平方分米": "平方分米",
    "cm2": "平方厘米",
    "cm²": "平方厘米",
    "平方厘米": "平方厘米",
    "公顷": "公顷",
    "m3": "立方米",
    "m³": "立方米",
    "立方米": "立方米",
    "dm3": "立方分米",
    "dm³": "立方分米",
    "立方分米": "立方分米",
    "cm3": "立方厘米",
    "cm³": "立方厘米",
    "立方厘米": "立方厘米",
    "l": "升",
    "升": "升",
    "ml": "毫升",
    "毫升": "毫升",
    "t": "吨",
    "吨": "吨",
    "kg": "千克",
    "千克": "千克",
    "公斤": "千克",
    "g": "克",
    "克": "克",
    "h": "小时",
    "小时": "小时",
    "时": "小时",
    "min": "分钟",
    "分钟": "分钟",
    "分": "分",
    "s": "秒",
    "秒": "秒",
    "元": "元",
    "角": "角",
    "块": "块",
    "个": "个",
    "人": "人",
    "本": "本",
    "页": "页",
    "棵": "棵",
    "辆": "辆",
    "只": "只",
    "条": "条",
    "张": "张",
    "份": "份",
}

# 按长度降序排列，优先匹配“平方厘米”“厘米”等长单位
_SORTED_UNIT_KEYS = sorted(UNIT_ALIASES.keys(), key=len, reverse=True)
_UNIT_SUFFIX_RE = re.compile(
    r"(?P<unit>" + "|".join(re.escape(u) for u in _SORTED_UNIT_KEYS) + r")$",
    re.IGNORECASE,
)

_FRAC_RE = re.compile(r"^(?P<sign>[+-]?)\s*(?P<num>\d+)\s*/\s*(?P<den>\d+)$")
_MIXED_FRAC_RE = re.compile(r"^(?P<sign>[+-]?)\s*(?P<whole>\d+)\s*(?:又|\s+)\s*(?P<num>\d+)\s*/\s*(?P<den>\d+)$")
_PERCENT_RE = re.compile(r"^(?P<val>[+-]?\d+(?:\.\d+)?)\s*%$")
_DECIMAL_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_SAME_DEN_ADD_RE = re.compile(r"(\d+)\s*/\s*(\d+)\s*\+\s*(\d+)\s*/\s*(\d+)")
_DIV_PROMPT_RE = re.compile(r"(\d+)\s*[÷/]\s*(\d+)")
_QUOTIENT_REMAINDER_RE = re.compile(
    r"^(?:商\s*)?(?P<q>\d+)\s*(?:……|\.{2,}|…+|余\s*|R\s*|r\s*)\s*(?P<r>\d+)$"
)
_RATIO_RE = re.compile(
    r"^(?P<a>\d+(?:\.\d+)?|\d+\s*/\s*\d+)\s*[:：]\s*(?P<b>\d+(?:\.\d+)?|\d+\s*/\s*\d+)$"
)
_EQ_VAR_RE = re.compile(r"^(?:解\s*[:：]?\s*)?(?P<var>[a-zA-Z])\s*=\s*(?P<rhs>.+)$")
_PI_COEFF_RE = re.compile(
    r"^(?P<sign>[+-]?)\s*(?P<coeff>(?:\d+(?:\.\d+)?|\d+\s*/\s*\d+)?)\s*\*?\s*(?:π|pi)$",
    re.IGNORECASE,
)

# 复名数维度换算表（按同一物理量换算到基准整数倍）
_COMPOUND_UNIT_FAMILIES: dict[str, dict[str, Fraction]] = {
    "time": {
        "小时": Fraction(3600),
        "时": Fraction(3600),
        "h": Fraction(3600),
        "分钟": Fraction(60),
        "分": Fraction(60),
        "min": Fraction(60),
        "秒": Fraction(1),
        "s": Fraction(1),
    },
    "length": {
        "千米": Fraction(1_000_000),
        "公里": Fraction(1_000_000),
        "km": Fraction(1_000_000),
        "米": Fraction(1_000),
        "m": Fraction(1_000),
        "分米": Fraction(100),
        "dm": Fraction(100),
        "厘米": Fraction(10),
        "cm": Fraction(10),
        "毫米": Fraction(1),
        "mm": Fraction(1),
    },
    "mass": {
        "吨": Fraction(1_000_000),
        "t": Fraction(1_000_000),
        "千克": Fraction(1_000),
        "公斤": Fraction(1_000),
        "kg": Fraction(1_000),
        "克": Fraction(1),
        "g": Fraction(1),
    },
    "money": {
        "元": Fraction(100),
        "块": Fraction(100),
        "角": Fraction(10),
        "分": Fraction(1),
    },
}
_ALL_COMPOUND_UNITS = sorted(
    {u for fam in _COMPOUND_UNIT_FAMILIES.values() for u in fam},
    key=len,
    reverse=True,
)
_COMPOUND_TERM_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(" + "|".join(re.escape(u) for u in _ALL_COMPOUND_UNITS) + r")",
    re.IGNORECASE,
)


@dataclass
class ParsedMathValue:
    """解析后的精确数学值（含原始分子分母信息用于判断是否约分，以及归一化单位）。"""

    value: Fraction
    unit: str = ""
    raw_num: int | None = None
    raw_den: int | None = None
    is_fraction_form: bool = False

    @property
    def is_simplified(self) -> bool:
        if not self.is_fraction_form or self.raw_num is None or self.raw_den is None:
            return True
        if self.raw_den == 1:
            return False
        return math.gcd(abs(self.raw_num), abs(self.raw_den)) == 1


@dataclass
class MathVerifyOutcome:
    """确定性数学/客观题校验结论。"""

    awarded_score: float
    max_score: float
    is_full_score: bool
    mistake_types: list[K12MistakeType]
    feedback: str
    parsed_ok: bool = True


@dataclass
class ExprEvalResult:
    """基于 sympy 的安全算式求值结果（供出题验算复用，杜绝 eval()）。"""

    ok: bool
    value_fraction: Fraction | None = None
    value_float: float | None = None
    exact_str: str = ""
    error: str = ""


def normalize_unit(unit: str | None) -> str:
    if not unit:
        return ""
    cleaned = unit.strip().strip("()（）").lower()
    return UNIT_ALIASES.get(cleaned, unit.strip().strip("()（）"))


def units_equivalent(student_unit: str | None, expected_unit: str | None) -> bool:
    """比较两个单位是否等价（在时间语境下兼容 '分' 与 '分钟'，且不误伤货币 '分'）。"""
    su = normalize_unit(student_unit)
    eu = normalize_unit(expected_unit)
    if not eu:
        return True
    if su == eu:
        return True
    # 期望单位为“分钟”时，小学生常简写为“分”（如 30分），应判等价；反之若期望是货币“分”，不接受“分钟”
    if eu == "分钟" and su == "分":
        return True
    return False


def _strip_leading_answer_prefix(raw_text: str) -> str:
    text = (raw_text or "").strip()
    text = text.replace("＝", "=").replace("／", "/").replace("。", "").strip()
    text = re.sub(r"^(?:答|答案|解)\s*[:：]?\s*", "", text).strip()
    return text


def _extract_tail_unit(seg: str) -> tuple[str, str]:
    """提取末尾单位并返回 `(去掉单位后的主体, 归一化单位)`。"""
    unit = ""
    paren_unit = re.search(r"[（(]([^）)]+)[）)]$", seg)
    if paren_unit:
        cand = paren_unit.group(1).strip()
        if cand.lower() in UNIT_ALIASES or cand in UNIT_ALIASES:
            unit = normalize_unit(cand)
            seg = seg[: paren_unit.start()].strip()
    if not unit:
        um = _UNIT_SUFFIX_RE.search(seg)
        if um:
            unit = normalize_unit(um.group("unit"))
            seg = seg[: um.start()].strip()
    return seg.strip(), unit


def parse_quotient_remainder(raw_text: str) -> tuple[int, int] | None:
    """解析带余除法结果，如 `5……2`、`5...2`、`5余2`、`商5余2`。"""
    seg = extract_final_answer_segment(raw_text)
    if not seg:
        return None
    m = _QUOTIENT_REMAINDER_RE.match(seg)
    if not m:
        return None
    return int(m.group("q")), int(m.group("r"))


def parse_ratio(raw_text: str) -> tuple[Fraction, Fraction, bool] | None:
    """解析比与比例表达（如 `3:4`、`6：8`、`1/2:1/3`），返回 `(前项, 后项, 是否最简整数比)`。"""
    seg = extract_final_answer_segment(raw_text)
    if not seg:
        return None
    m = _RATIO_RE.match(seg)
    if not m:
        return None
    a_str = re.sub(r"\s+", "", m.group("a"))
    b_str = re.sub(r"\s+", "", m.group("b"))
    try:
        a = Fraction(a_str)
        b = Fraction(b_str)
    except (ValueError, ZeroDivisionError):
        return None
    if b == 0:
        return None
    is_int_ratio = a.denominator == 1 and b.denominator == 1 and a >= 0 and b > 0
    is_simplified = is_int_ratio and math.gcd(int(a), int(b)) == 1
    return a, b, is_simplified


def parse_compound_quantity(raw_text: str) -> tuple[str, Fraction] | None:
    """解析复名数（如 `2时30分`、`1米5厘米`、`3千克500克`、`2元5角`），返回 `(物理量维度, 基准单位精确值)`。"""
    seg = extract_final_answer_segment(raw_text)
    if not seg:
        return None
    matches = list(_COMPOUND_TERM_RE.finditer(seg))
    if len(matches) < 2:
        return None
    # 确保除空白外整个字符串均由复名数项构成
    covered = "".join(m.group(0) for m in matches)
    if re.sub(r"\s+", "", covered).lower() != re.sub(r"\s+", "", seg).lower():
        return None

    terms: list[tuple[Fraction, str]] = []
    for m in matches:
        val = Fraction(m.group(1))
        raw_u = m.group(2).lower()
        terms.append((val, raw_u))

    for family_name, table in _COMPOUND_UNIT_FAMILIES.items():
        if all(u in table for _, u in terms):
            total = sum((v * table[u] for v, u in terms), Fraction(0))
            return family_name, total
    return None


def parse_pi_expression(raw_text: str) -> tuple[Fraction, str] | None:
    """解析含 π 的圆周长/面积表达（如 `4π`、`2.5pi`、`4π厘米`），返回 `(π 的精确系数, 归一化单位)`。"""
    seg = extract_final_answer_segment(raw_text)
    if not seg:
        return None
    body, unit = _extract_tail_unit(seg)
    m = _PI_COEFF_RE.match(body)
    if not m:
        return None
    coeff_str = re.sub(r"\s+", "", m.group("coeff") or "")
    coeff = Fraction(coeff_str) if coeff_str else Fraction(1)
    if m.group("sign") == "-":
        coeff = -coeff
    return coeff, unit


def safe_eval_math_expr(expr: str) -> ExprEvalResult:
    """基于 sympy 的安全数学算式求值器（严禁使用 eval()，供 M2 出题自动验算复用）。

    支持：`+ - * / () × ÷ ^`、分数、小数、`pi`/`π`。
    """
    raw = (expr or "").strip()
    if not raw:
        return ExprEvalResult(ok=False, error="表达式为空")
    if len(raw) > 200:
        return ExprEvalResult(ok=False, error="表达式过长")
    if "__" in raw or any(tok in raw for tok in ("import", "lambda", ";", "`", "[", "]", "{", "}")):
        return ExprEvalResult(ok=False, error="表达式包含非法字符或关键字")

    cleaned = (
        raw.replace("×", "*")
        .replace("·", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("（", "(")
        .replace("）", ")")
        .replace("^", "**")
        .replace("π", "pi")
    )
    # 仅允许数字、运算符、小数点、空白与 pi
    if not re.fullmatch(r"[0-9+\-*/().\s,pPiI]+", cleaned):
        return ExprEvalResult(ok=False, error=f"表达式包含不支持的符号: {raw}")

    try:
        import sympy as sp
        from sympy.parsing.sympy_parser import (
            implicit_multiplication_application,
            parse_expr,
            rationalize,
            standard_transformations,
        )

        safe_locals = {"pi": sp.pi, "PI": sp.pi, "Pi": sp.pi}
        safe_globals = {"Integer": sp.Integer, "Float": sp.Float, "Rational": sp.Rational, "Symbol": sp.Symbol}
        transforms = standard_transformations + (implicit_multiplication_application, rationalize)
        node = parse_expr(cleaned, local_dict=safe_locals, global_dict=safe_globals, transformations=transforms)
        if node.free_symbols:
            return ExprEvalResult(ok=False, error=f"表达式存在未绑定变量: {node.free_symbols}")

        simplified = sp.simplify(node)
        val_float = float(simplified.evalf())
        if simplified.is_rational:
            p, q = sp.fraction(simplified)
            frac = Fraction(int(p), int(q))
            exact_str = str(frac)
            return ExprEvalResult(ok=True, value_fraction=frac, value_float=val_float, exact_str=exact_str)

        return ExprEvalResult(
            ok=True,
            value_fraction=None,
            value_float=val_float,
            exact_str=str(simplified).replace("*pi", "π").replace("pi", "π"),
        )
    except Exception as exc:
        return ExprEvalResult(ok=False, error=f"sympy 求值失败: {exc}")


def extract_final_answer_segment(raw_text: str) -> str:
    """提取学生作答中的最终结果段（兼容多行应用题如 `2/7 + 3/7 = 5/7\\n答：两天一共看了全书的 5/7。`）。"""
    text = raw_text.strip()
    if not text:
        return ""
    text = text.replace("＝", "=").replace("／", "/").strip()
    if "=" in text:
        # 取最后一个 `=` 后紧邻的同行计算结果，去掉后续换行及“答：...”作答句
        rhs = text.split("=")[-1].strip()
        rhs = re.split(r"[\r\n]+|(?=[答])", rhs, maxsplit=1)[0].strip()
        text = rhs
    # 去掉前缀如 "答：" / "答案：" / "解：" 以及末尾标点
    text = re.sub(r"^(?:答|答案|解)\s*[:：]?\s*", "", text).strip()
    text = text.rstrip("。.,，；;!！").strip()
    return text


def parse_exact_math_value(raw_text: str) -> ParsedMathValue | None:
    """将整数、小数、分数、带分数、百分数（可选尾部单位）解析为精确 `Fraction`。"""
    seg = extract_final_answer_segment(raw_text)
    if not seg:
        return None

    # 提取尾部单位（支持 "20厘米"、"20(厘米)"、"20 cm"）
    unit = ""
    paren_unit = re.search(r"[（(]([^）)]+)[）)]$", seg)
    if paren_unit:
        cand = paren_unit.group(1).strip()
        if cand.lower() in UNIT_ALIASES or cand in UNIT_ALIASES:
            unit = normalize_unit(cand)
            seg = seg[: paren_unit.start()].strip()
    if not unit:
        um = _UNIT_SUFFIX_RE.search(seg)
        if um:
            unit = normalize_unit(um.group("unit"))
            seg = seg[: um.start()].strip()

    seg = seg.strip()
    if not seg:
        return None

    # 1) 带分数：1又1/2 或 1 1/2
    m_mix = _MIXED_FRAC_RE.match(seg)
    if m_mix:
        den = int(m_mix.group("den"))
        if den == 0:
            return None
        whole = int(m_mix.group("whole"))
        num = int(m_mix.group("num"))
        val = Fraction(whole * den + num, den)
        if m_mix.group("sign") == "-":
            val = -val
        return ParsedMathValue(value=val, unit=unit, raw_num=num, raw_den=den, is_fraction_form=True)

    # 2) 分数：3/6, 5/8
    m_frac = _FRAC_RE.match(seg)
    if m_frac:
        den = int(m_frac.group("den"))
        if den == 0:
            return None
        num = int(m_frac.group("num"))
        val = Fraction(num, den)
        if m_frac.group("sign") == "-":
            val = -val
        return ParsedMathValue(value=val, unit=unit, raw_num=num, raw_den=den, is_fraction_form=True)

    # 3) 百分数：50%
    m_pct = _PERCENT_RE.match(seg)
    if m_pct:
        val = Fraction(m_pct.group("val")) / 100
        return ParsedMathValue(value=val, unit=unit)

    # 4) 整数或小数：20, 3.5
    if _DECIMAL_RE.match(seg):
        return ParsedMathValue(value=Fraction(seg), unit=unit)

    return None


def detect_denominator_addition_mistake(prompt: str, student_val: ParsedMathValue) -> str | None:
    """专门检测小学分数经典错因：同分母分数相加时把分母也相加了（如 `1/8 + 3/8 = 4/16`）。"""
    if not student_val.is_fraction_form or student_val.raw_num is None or student_val.raw_den is None:
        return None
    m = _SAME_DEN_ADD_RE.search(prompt.replace("／", "/"))
    if not m:
        return None
    n1, d1, n2, d2 = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    if d1 != d2 or d1 <= 0:
        return None
    if student_val.raw_num == n1 + n2 and student_val.raw_den == d1 + d2:
        return (
            f"我发现你把分母也加起来了（{d1}+{d2}={d1 + d2}）！记住哦："
            f"同分母分数相加，每一份的大小（分母 {d1}）保持不变，只需要把取出的份数（分子 {n1}+{n2}={n1 + n2}）相加。"
        )
    return None


def verify_choice_answer(
    student_answer: str,
    expected_answer: str,
    max_score: float,
) -> MathVerifyOutcome:
    """选择题 / 判断题确定性判分。"""
    raw = (student_answer or "").strip()
    if not raw:
        return MathVerifyOutcome(
            awarded_score=0.0,
            max_score=max_score,
            is_full_score=False,
            mistake_types=[K12MistakeType.STRATEGY_STUCK],
            feedback="这道题还没有填写答案哦，可以先读一遍题目关键词再试着选出最符合的一项。",
        )

    def _norm_choice(s: str) -> str:
        t = s.strip().upper()
        if any(k in t for k in ("对", "√", "正确", "TRUE", "YES")):
            return "TRUE"
        if any(k in t for k in ("错", "×", "错误", "FALSE", "NO")):
            return "FALSE"
        m = re.search(r"[A-F]", t)
        return m.group(0) if m else t

    s_norm = _norm_choice(raw)
    e_norm = _norm_choice(expected_answer)
    if s_norm == e_norm:
        return MathVerifyOutcome(
            awarded_score=max_score,
            max_score=max_score,
            is_full_score=True,
            mistake_types=[],
            feedback="选对啦！判断非常准确，继续保持！",
        )

    return MathVerifyOutcome(
        awarded_score=0.0,
        max_score=max_score,
        is_full_score=False,
        mistake_types=[K12MistakeType.CONCEPT_GAP],
        feedback=f"这道题选的是 `{raw}`，正确答案应为 `{expected_answer}`。建议结合题目条件和教材核心规则再辨析一下为什么其他选项不成立。",
    )


def verify_math_answer(
    prompt: str,
    student_answer: str,
    expected_answer: str,
    max_score: float,
    require_simplified: bool = True,
    require_unit: str | None = None,
) -> MathVerifyOutcome:
    """数学计算题 / 数值填空题确定性验算。

    支持：整数/小数/分数/带分数/百分数、约分与单位检查、同分母分母相加诊断、
    带余除法、比与比例、简单方程（x=...）、复名数、多空填空与含 π 圆计算。
    """
    raw = (student_answer or "").strip()
    if not raw:
        return MathVerifyOutcome(
            awarded_score=0.0,
            max_score=max_score,
            is_full_score=False,
            mistake_types=[K12MistakeType.STRATEGY_STUCK],
            feedback="这道题暂时空着没填哦，别着急，先看看题目给出的已知条件，试着迈出第一步！",
        )

    # 0-a) 多空填空题（标准答案显式以 ';' 或 '；' 分隔多空）
    if ";" in expected_answer or "；" in expected_answer:
        exp_parts = [p.strip() for p in re.split(r"[;；]", expected_answer) if p.strip()]
        stu_parts = [p.strip() for p in re.split(r"[;；,，、\n]", raw) if p.strip()]
        if len(exp_parts) >= 2:
            per_score = max_score / len(exp_parts)
            total_awarded = 0.0
            all_mistakes: list[K12MistakeType] = []
            part_notes: list[str] = []
            for idx, exp_p in enumerate(exp_parts, start=1):
                stu_p = stu_parts[idx - 1] if idx - 1 < len(stu_parts) else ""
                sub = verify_math_answer(
                    prompt=prompt,
                    student_answer=stu_p,
                    expected_answer=exp_p,
                    max_score=per_score,
                    require_simplified=require_simplified,
                    require_unit=None,
                )
                total_awarded += sub.awarded_score
                for mt in sub.mistake_types:
                    if mt not in all_mistakes:
                        all_mistakes.append(mt)
                mark = "正确" if sub.is_full_score else f"待改进（{sub.feedback}）"
                part_notes.append(f"第 {idx} 空{mark}")
            total_awarded = round(min(max_score, total_awarded), 2)
            is_full = abs(total_awarded - max_score) < 1e-6 and not all_mistakes
            return MathVerifyOutcome(
                awarded_score=max_score if is_full else total_awarded,
                max_score=max_score,
                is_full_score=is_full,
                mistake_types=[] if is_full else all_mistakes,
                feedback="全部填空回答正确，非常细心！" if is_full else "；".join(part_notes),
            )

    # 0-b) 带余除法（如 17 ÷ 3 = 5……2 / 5余2）
    exp_qr = parse_quotient_remainder(expected_answer)
    if exp_qr is not None:
        stu_qr = parse_quotient_remainder(raw)
        if stu_qr == exp_qr:
            return MathVerifyOutcome(
                awarded_score=max_score,
                max_score=max_score,
                is_full_score=True,
                mistake_types=[],
                feedback="带余除法算得完全正确，商和余数都很准确！",
            )
        if stu_qr is not None:
            sq, sr = stu_qr
            # 检查经典概念错：余数 >= 除数
            dm = _DIV_PROMPT_RE.search(prompt)
            if dm:
                divisor = int(dm.group(2))
                if divisor > 0 and sr >= divisor:
                    return MathVerifyOutcome(
                        awarded_score=0.0,
                        max_score=max_score,
                        is_full_score=False,
                        mistake_types=[K12MistakeType.CONCEPT_GAP],
                        feedback=(
                            f"注意啦！你写的余数是 {sr}，但除数是 {divisor}。"
                            f"记住带余除法的铁律：余数一定要比除数小（应为 `{exp_qr[0]}……{exp_qr[1]}`）！"
                        ),
                    )
            return MathVerifyOutcome(
                awarded_score=0.0,
                max_score=max_score,
                is_full_score=False,
                mistake_types=[K12MistakeType.CARELESS_CALCULATION],
                feedback=f"你算出的结果是商 {sq} 余 {sr}，正确答案是商 {exp_qr[0]} 余 {exp_qr[1]}，可以用“商×除数+余数=被除数”验算一下哦！",
            )
        return MathVerifyOutcome(
            awarded_score=0.0,
            max_score=max_score,
            is_full_score=False,
            mistake_types=[K12MistakeType.FORMAT_INCOMPLETE],
            feedback=f"这是一道带余除法题，需要同时写出商和余数（如 `{exp_qr[0]}……{exp_qr[1]}`）。",
        )

    # 0-c) 比与比例（如 3:4 / 6:8）
    exp_ratio = parse_ratio(expected_answer)
    if exp_ratio is not None:
        ea, eb, _ = exp_ratio
        stu_ratio = parse_ratio(raw)
        if stu_ratio is not None:
            sa, sb, s_simp = stu_ratio
            if sa * eb == ea * sb:
                if require_simplified and not s_simp:
                    awarded = round(max_score * 0.8, 2)
                    return MathVerifyOutcome(
                        awarded_score=awarded,
                        max_score=max_score,
                        is_full_score=False,
                        mistake_types=[K12MistakeType.FORMAT_INCOMPLETE],
                        feedback=f"比值算对啦！不过 `{raw}` 还可以继续化简，写成最简整数比 `{expected_answer}` 更规范哦。",
                    )
                return MathVerifyOutcome(
                    awarded_score=max_score,
                    max_score=max_score,
                    is_full_score=True,
                    mistake_types=[],
                    feedback="比与化简完全正确，给你点赞！",
                )
            return MathVerifyOutcome(
                awarded_score=0.0,
                max_score=max_score,
                is_full_score=False,
                mistake_types=[K12MistakeType.CARELESS_CALCULATION],
                feedback=f"你写的比是 `{raw}`，最简整数比应为 `{expected_answer}`，注意前项和后项要同时除以最大公因数。",
            )
        return MathVerifyOutcome(
            awarded_score=0.0,
            max_score=max_score,
            is_full_score=False,
            mistake_types=[K12MistakeType.FORMAT_INCOMPLETE],
            feedback=f"这道题要求写成比的形式（如 `{expected_answer}`），请检查作答格式。",
        )

    # 0-d) 复名数（如 2时30分 / 1米5厘米 / 2元5角）
    exp_comp = parse_compound_quantity(expected_answer)
    if exp_comp is not None:
        exp_fam, exp_base = exp_comp
        stu_comp = parse_compound_quantity(raw)
        if stu_comp is not None:
            stu_fam, stu_base = stu_comp
            if stu_fam == exp_fam and stu_base == exp_base:
                return MathVerifyOutcome(
                    awarded_score=max_score,
                    max_score=max_score,
                    is_full_score=True,
                    mistake_types=[],
                    feedback="复名数换算完全正确，单位也很清晰！",
                )
            return MathVerifyOutcome(
                awarded_score=0.0,
                max_score=max_score,
                is_full_score=False,
                mistake_types=[K12MistakeType.CARELESS_CALCULATION],
                feedback=f"你的作答 `{raw}` 与标准答案 `{expected_answer}` 不一致，请检查相邻单位之间的进率哦！",
            )
        # 兼容学生写成单一单位等价量（如标准答案 2时30分，学生写 150分钟）
        stu_single = parse_exact_math_value(raw)
        if stu_single is not None and stu_single.unit:
            fam_table = _COMPOUND_UNIT_FAMILIES.get(exp_fam, {})
            u_factor = fam_table.get(stu_single.unit.lower()) or fam_table.get(stu_single.unit)
            if u_factor is not None and stu_single.value * u_factor == exp_base:
                return MathVerifyOutcome(
                    awarded_score=max_score,
                    max_score=max_score,
                    is_full_score=True,
                    mistake_types=[],
                    feedback="数值换算等价且完全正确！",
                )

    # 0-e) 含 π 的圆周长/面积（如标准答案 4π 或 12.56，兼容 4π 与 3.14 近似值）
    exp_pi = parse_pi_expression(expected_answer)
    stu_pi = parse_pi_expression(raw)
    if exp_pi is not None or stu_pi is not None:
        exp_unit_pi = normalize_unit(require_unit or (exp_pi[1] if exp_pi else ""))
        stu_unit_pi = normalize_unit(stu_pi[1] if stu_pi else "")
        matched_val = False
        if exp_pi is not None and stu_pi is not None:
            matched_val = exp_pi[0] == stu_pi[0]
        elif exp_pi is not None:
            stu_num = parse_exact_math_value(raw)
            if stu_num is not None:
                stu_unit_pi = stu_num.unit
                approx = float(exp_pi[0]) * 3.14
                matched_val = abs(float(stu_num.value) - approx) <= 0.02
        elif stu_pi is not None:
            exp_num = parse_exact_math_value(expected_answer)
            if exp_num is not None:
                exp_unit_pi = normalize_unit(require_unit or exp_num.unit)
                approx = float(stu_pi[0]) * 3.14
                matched_val = abs(float(exp_num.value) - approx) <= 0.02

        if matched_val:
            if exp_unit_pi and not units_equivalent(stu_unit_pi, exp_unit_pi):
                awarded = round(max_score * 0.8, 2)
                return MathVerifyOutcome(
                    awarded_score=awarded,
                    max_score=max_score,
                    is_full_score=False,
                    mistake_types=[K12MistakeType.FORMAT_INCOMPLETE],
                    feedback=f"含 π 计算数值是对的，但单位应写为“{exp_unit_pi}”哦！",
                )
            return MathVerifyOutcome(
                awarded_score=max_score,
                max_score=max_score,
                is_full_score=True,
                mistake_types=[],
                feedback="圆的相关计算准确无误，非常棒！",
            )
        return MathVerifyOutcome(
            awarded_score=0.0,
            max_score=max_score,
            is_full_score=False,
            mistake_types=[K12MistakeType.CARELESS_CALCULATION],
            feedback=f"你的作答 `{raw}` 与标准答案 `{expected_answer}` 有偏差，请检查半径/直径及圆周率 π 的代入哦。",
        )

    # 0-f) 简单方程变量一致性校验（如标准答案 `x = 5`，若学生写成 `y = 5` 给出温和提醒）
    exp_eq_m = _EQ_VAR_RE.match(_strip_leading_answer_prefix(expected_answer))
    stu_eq_m = _EQ_VAR_RE.match(_strip_leading_answer_prefix(raw))
    if exp_eq_m and stu_eq_m and exp_eq_m.group("var").lower() != stu_eq_m.group("var").lower():
        return MathVerifyOutcome(
            awarded_score=0.0,
            max_score=max_score,
            is_full_score=False,
            mistake_types=[K12MistakeType.FORMAT_INCOMPLETE],
            feedback=f"题目未知数是 `{exp_eq_m.group('var')}`，你写成了 `{stu_eq_m.group('var')}`，注意核对未知数字母哦。",
        )

    exp_parsed = parse_exact_math_value(expected_answer)
    stu_parsed = parse_exact_math_value(raw)
    if exp_parsed is None or stu_parsed is None:
        # 无法按纯数值解析时，尝试标准化字符串精确比对
        s_clean = re.sub(r"\s+", "", extract_final_answer_segment(raw)).lower()
        e_clean = re.sub(r"\s+", "", extract_final_answer_segment(expected_answer)).lower()
        if s_clean == e_clean:
            return MathVerifyOutcome(
                awarded_score=max_score,
                max_score=max_score,
                is_full_score=True,
                mistake_types=[],
                feedback="回答完全正确，非常棒！",
            )
        return MathVerifyOutcome(
            awarded_score=0.0,
            max_score=max_score,
            is_full_score=False,
            mistake_types=[K12MistakeType.CARELESS_CALCULATION],
            feedback=f"你的作答 `{raw}` 与标准答案 `{expected_answer}` 不一致，请对照检查步骤。",
            parsed_ok=False,
        )

    expected_unit = normalize_unit(require_unit or exp_parsed.unit)
    student_unit = normalize_unit(stu_parsed.unit)

    # 1) 数值完全等价
    if stu_parsed.value == exp_parsed.value:
        deductions: list[str] = []
        mistakes: list[K12MistakeType] = []

        if require_simplified and stu_parsed.is_fraction_form and not stu_parsed.is_simplified:
            deductions.append(f"计算结果是对的，不过 `{stu_parsed.raw_num}/{stu_parsed.raw_den}` 还可以继续约分，化成最简分数 `{exp_parsed.value}` 更规范")
            mistakes.append(K12MistakeType.FORMAT_INCOMPLETE)

        if expected_unit and not units_equivalent(student_unit, expected_unit):
            if not student_unit:
                deductions.append(f"数值算对啦，但漏写了单位“{expected_unit}”")
            else:
                deductions.append(f"数值正确，但单位写成了“{student_unit}”，应为“{expected_unit}”")
            if K12MistakeType.FORMAT_INCOMPLETE not in mistakes:
                mistakes.append(K12MistakeType.FORMAT_INCOMPLETE)

        if not deductions:
            return MathVerifyOutcome(
                awarded_score=max_score,
                max_score=max_score,
                is_full_score=True,
                mistake_types=[],
                feedback="计算完全正确，书写也很规范，给你点赞！",
            )

        # 数值对但规范扣分：每类规范问题扣 20%（最低保留 60% 分值）
        ratio = max(0.6, 1.0 - 0.2 * len(deductions))
        awarded = round(max_score * ratio, 2)
        return MathVerifyOutcome(
            awarded_score=awarded,
            max_score=max_score,
            is_full_score=False,
            mistake_types=mistakes,
            feedback="；".join(deductions) + "！下次交卷前记得检查约分和单位哦。",
        )

    # 2) 数值不等：优先排查“同分母分数把分母也相加”等概念性错因
    den_err = detect_denominator_addition_mistake(prompt, stu_parsed)
    if den_err:
        return MathVerifyOutcome(
            awarded_score=0.0,
            max_score=max_score,
            is_full_score=False,
            mistake_types=[K12MistakeType.CONCEPT_GAP],
            feedback=den_err,
        )

    return MathVerifyOutcome(
        awarded_score=0.0,
        max_score=max_score,
        is_full_score=False,
        mistake_types=[K12MistakeType.CARELESS_CALCULATION],
        feedback=f"算出来的结果 `{raw}` 还有一点偏差（正确结果应为 `{expected_answer}`），建议一步一步重新验算一遍！",
    )
