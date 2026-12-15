"""小学数学 30 课知识图谱、前置拓扑排序与人教版 12 册单元/年级大纲映射（knowledge_map）。

核心职责：
1. 精准对齐 `k12_primary_math_concepts` 中的 30 篇核心概念卡（`PRIMARY_MATH_TOPICS`）；
2. 维护三类知识关系边：`prereq`（前置依赖，严格无环 DAG）、`contrast`（横向易混对比）、`extension`（向上拔高迁移）；
3. 提供 `topological_weakness_order(weak_keys)`：对薄弱知识点按“前置基础优先”做稳定拓扑排序；
4. 桥接人教版 1~6 年级上下册课本单元 ↔ 30 课 `knowledge_key` 与学段大纲上限，支撑 M2 讲课/出题防超纲与掌握度回写。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import re

from .schemas import KnowledgeEdge, KnowledgeRelationType


@dataclass(frozen=True)
class TopicMeta:
    """单个核心知识点的元信息（与 `k12_primary_math_concepts` 文件名一一对应）。"""

    key: str
    title: str
    domain: str               # 数与代数 | 图形与几何 | 统计与概率 | 综合与实践
    intro_grade: int          # 首次正式引入年级（1~6）
    intro_semester: str       # "上册" | "下册"
    keywords: tuple[str, ...] = ()


# 30 个主知识点，key 精准对齐 `data/k12_kb_data` 中 `k12_primary_math_concepts` 的 30 份文件名（去掉后缀）
PRIMARY_MATH_TOPICS: dict[str, TopicMeta] = {
    "01_自然数与数位": TopicMeta(
        "01_自然数与数位", "自然数与数位", "数与代数", 1, "上册",
        ("自然数", "数位", "认识数", "大数的认识", "万以内数的认识", "100以内数的认识", "20以内"),
    ),
    "02_加法和减法": TopicMeta(
        "02_加法和减法", "加法和减法", "数与代数", 1, "上册",
        ("加法", "减法", "进位", "退位", "万以内的加法和减法"),
    ),
    "03_乘法和除法": TopicMeta(
        "03_乘法和除法", "乘法和除法", "数与代数", 2, "上册",
        ("乘法", "除法", "表内乘法", "表内除法", "有余数的除法", "倍的认识", "多位数乘", "除数是"),
    ),
    "04_四则运算顺序与运算律": TopicMeta(
        "04_四则运算顺序与运算律", "四则运算顺序与运算律", "数与代数", 2, "下册",
        ("混合运算", "四则运算", "运算律", "交换律", "结合律", "分配律", "简便计算"),
    ),
    "05_近似数与估算": TopicMeta(
        "05_近似数与估算", "近似数与估算", "数与代数", 3, "上册",
        ("近似数", "估算", "四舍五入"),
    ),
    "06_因数倍数与质数": TopicMeta(
        "06_因数倍数与质数", "因数、倍数与质数", "数与代数", 5, "下册",
        ("因数", "倍数", "质数", "合数", "公因数", "公倍数", "约分", "通分"),
    ),
    "07_分数的意义与大小": TopicMeta(
        "07_分数的意义与大小", "分数的意义与大小", "数与代数", 3, "上册",
        ("分数", "分数的初步认识", "分数的意义", "真分数", "假分数", "带分数", "分数大小"),
    ),
    "08_分数加减法": TopicMeta(
        "08_分数加减法", "分数加减法", "数与代数", 3, "上册",
        ("分数加法", "分数减法", "分数加减", "同分母", "异分母"),
    ),
    "09_分数乘除法": TopicMeta(
        "09_分数乘除法", "分数乘除法", "数与代数", 6, "上册",
        ("分数乘法", "分数除法", "倒数"),
    ),
    "10_小数的意义与运算": TopicMeta(
        "10_小数的意义与运算", "小数的意义与运算", "数与代数", 3, "下册",
        ("小数", "小数的初步认识", "小数的意义", "小数加减", "小数乘法", "小数除法"),
    ),
    "11_百分数与折扣": TopicMeta(
        "11_百分数与折扣", "百分数与折扣", "数与代数", 6, "上册",
        ("百分数", "折扣", "成数", "税率", "利率", "百分比"),
    ),
    "12_比与比例": TopicMeta(
        "12_比与比例", "比与比例", "数与代数", 6, "上册",
        ("比", "比例", "比例尺", "正比例", "反比例", "化简比"),
    ),
    "13_用字母表示数与方程": TopicMeta(
        "13_用字母表示数与方程", "用字母表示数与方程", "数与代数", 5, "上册",
        ("方程", "简易方程", "用字母表示数", "解方程", "未知数"),
    ),
    "14_规律与数列": TopicMeta(
        "14_规律与数列", "规律与数列", "综合与实践", 1, "下册",
        ("找规律", "数列", "数与形", "周期"),
    ),
    "15_量与单位换算": TopicMeta(
        "15_量与单位换算", "量与单位换算", "图形与几何", 2, "上册",
        ("测量", "长度单位", "质量单位", "克和千克", "吨", "公顷", "平方千米", "单位换算"),
    ),
    "16_时间与时刻": TopicMeta(
        "16_时间与时刻", "时间与时刻", "综合与实践", 1, "上册",
        ("认识钟表", "认识时间", "时、分、秒", "时分秒", "经过时间", "24时计时法"),
    ),
    "17_角与线的位置关系": TopicMeta(
        "17_角与线的位置关系", "角与线的位置关系", "图形与几何", 2, "上册",
        ("角的初步认识", "角的度量", "线段", "射线", "直线", "平行", "垂直"),
    ),
    "18_平面图形与周长": TopicMeta(
        "18_平面图形与周长", "平面图形与周长", "图形与几何", 3, "上册",
        ("周长", "长方形和正方形", "平行四边形和梯形", "三角形", "平面图形"),
    ),
    "19_平面图形面积": TopicMeta(
        "19_平面图形面积", "平面图形面积", "图形与几何", 3, "下册",
        ("面积", "多边形的面积", "长方形面积", "三角形面积", "梯形面积"),
    ),
    "20_圆的周长与面积": TopicMeta(
        "20_圆的周长与面积", "圆的周长与面积", "图形与几何", 6, "上册",
        ("圆", "圆周率", "圆的周长", "圆的面积", "扇形"),
    ),
    "21_立体图形与表面积": TopicMeta(
        "21_立体图形与表面积", "立体图形与表面积", "图形与几何", 5, "下册",
        ("长方体", "正方体", "圆柱", "圆锥", "表面积", "展开图", "立体图形"),
    ),
    "22_体积与容积": TopicMeta(
        "22_体积与容积", "体积与容积", "图形与几何", 5, "下册",
        ("体积", "容积", "升", "毫升", "立方"),
    ),
    "23_方向位置与图形运动": TopicMeta(
        "23_方向位置与图形运动", "方向位置与图形运动", "图形与几何", 1, "上册",
        ("位置", "位置与方向", "观察物体", "图形的运动", "对称", "平移", "旋转"),
    ),
    "24_数据统计与平均数": TopicMeta(
        "24_数据统计与平均数", "数据统计与平均数", "统计与概率", 2, "下册",
        ("数据收集", "统计表", "条形统计图", "折线统计图", "扇形统计图", "平均数"),
    ),
    "25_随机现象与可能性": TopicMeta(
        "25_随机现象与可能性", "随机现象与可能性", "统计与概率", 5, "上册",
        ("可能性", "随机", "概率"),
    ),
    "26_应用题常见数量关系": TopicMeta(
        "26_应用题常见数量关系", "应用题常见数量关系", "综合与实践", 3, "上册",
        ("应用题", "单价", "速度", "路程", "工作效率", "和差倍", "鸡兔同笼", "集合", "鸽巢", "找次品"),
    ),
    "27_搭配与间隔问题": TopicMeta(
        "27_搭配与间隔问题", "搭配与间隔问题", "综合与实践", 2, "上册",
        ("搭配", "植树问题", "间隔", "排列", "组合", "数学广角"),
    ),
    "28_人民币与找零": TopicMeta(
        "28_人民币与找零", "人民币与找零", "综合与实践", 1, "下册",
        ("人民币", "元角分", "找零", "购物"),
    ),
    "29_年月日与闰年": TopicMeta(
        "29_年月日与闰年", "年、月、日与闰年", "综合与实践", 3, "下册",
        ("年、月、日", "年月日", "闰年", "平年", "季度"),
    ),
    "30_认识正数负数": TopicMeta(
        "30_认识正数负数", "认识正数与负数", "数与代数", 6, "下册",
        ("负数", "正数", "数轴", "零下"),
    ),
}


# 知识关系边（PREREQ 严格构成有向无环图 DAG；CONTRAST 横向易混对比；EXTENSION 向上拔高迁移）
PRIMARY_MATH_EDGES: list[KnowledgeEdge] = [
    # --- 数与代数前置链 ---
    KnowledgeEdge(from_key="01_自然数与数位", to_key="02_加法和减法", relation_type=KnowledgeRelationType.PREREQ, note="数位对齐是竖式加减法的基础"),
    KnowledgeEdge(from_key="01_自然数与数位", to_key="05_近似数与估算", relation_type=KnowledgeRelationType.PREREQ, note="四舍五入依赖数位概念"),
    KnowledgeEdge(from_key="01_自然数与数位", to_key="30_认识正数负数", relation_type=KnowledgeRelationType.PREREQ, note="自然数与 0 向反方向扩展出负数"),
    KnowledgeEdge(from_key="02_加法和减法", to_key="03_乘法和除法", relation_type=KnowledgeRelationType.PREREQ, note="乘法源于同数连加，除法源于平均分与连减"),
    KnowledgeEdge(from_key="02_加法和减法", to_key="28_人民币与找零", relation_type=KnowledgeRelationType.PREREQ, note="找零与凑钱依赖加减法"),
    KnowledgeEdge(from_key="03_乘法和除法", to_key="04_四则运算顺序与运算律", relation_type=KnowledgeRelationType.PREREQ, note="先乘除后加减及乘法分配律依赖乘除概念"),
    KnowledgeEdge(from_key="03_乘法和除法", to_key="06_因数倍数与质数", relation_type=KnowledgeRelationType.PREREQ, note="整除与因数倍数关系建立在乘除法之上"),
    KnowledgeEdge(from_key="03_乘法和除法", to_key="07_分数的意义与大小", relation_type=KnowledgeRelationType.PREREQ, note="分数的平均分本质与除法相通"),
    KnowledgeEdge(from_key="03_乘法和除法", to_key="26_应用题常见数量关系", relation_type=KnowledgeRelationType.PREREQ, note="单价×数量、速度×时间等依赖乘除建模"),
    KnowledgeEdge(from_key="04_四则运算顺序与运算律", to_key="13_用字母表示数与方程", relation_type=KnowledgeRelationType.PREREQ, note="等式变形与代数式化简依赖运算律"),
    KnowledgeEdge(from_key="06_因数倍数与质数", to_key="07_分数的意义与大小", relation_type=KnowledgeRelationType.PREREQ, note="约分与通分需要最大公因数与最小公倍数"),
    KnowledgeEdge(from_key="07_分数的意义与大小", to_key="08_分数加减法", relation_type=KnowledgeRelationType.PREREQ, note="理解分数单位与通分才能正确做分数加减"),
    KnowledgeEdge(from_key="07_分数的意义与大小", to_key="10_小数的意义与运算", relation_type=KnowledgeRelationType.PREREQ, note="小数是十进分数的另一种写法"),
    KnowledgeEdge(from_key="08_分数加减法", to_key="09_分数乘除法", relation_type=KnowledgeRelationType.PREREQ, note="熟练分数运算与约分后进阶分数乘除"),
    KnowledgeEdge(from_key="09_分数乘除法", to_key="11_百分数与折扣", relation_type=KnowledgeRelationType.PREREQ, note="百分数应用与单位'1'转化直接承接分数乘除"),
    KnowledgeEdge(from_key="10_小数的意义与运算", to_key="11_百分数与折扣", relation_type=KnowledgeRelationType.PREREQ, note="小数与百分数互化是折扣/利率计算必备"),
    KnowledgeEdge(from_key="09_分数乘除法", to_key="12_比与比例", relation_type=KnowledgeRelationType.PREREQ, note="比、分数与除法三者等价互通"),
    KnowledgeEdge(from_key="11_百分数与折扣", to_key="12_比与比例", relation_type=KnowledgeRelationType.PREREQ, note="比例尺与按比例分配常结合百分率综合考查"),
    KnowledgeEdge(from_key="04_四则运算顺序与运算律", to_key="24_数据统计与平均数", relation_type=KnowledgeRelationType.PREREQ, note="求平均数需要总和除以份数"),
    KnowledgeEdge(from_key="07_分数的意义与大小", to_key="25_随机现象与可能性", relation_type=KnowledgeRelationType.PREREQ, note="可能性的大小可用分数占比刻画"),
    # --- 量与几何前置链 ---
    KnowledgeEdge(from_key="01_自然数与数位", to_key="15_量与单位换算", relation_type=KnowledgeRelationType.PREREQ, note="十进/百进/千进单位换算依赖数位与进率"),
    KnowledgeEdge(from_key="15_量与单位换算", to_key="18_平面图形与周长", relation_type=KnowledgeRelationType.PREREQ, note="周长计算前须统一长度单位"),
    KnowledgeEdge(from_key="17_角与线的位置关系", to_key="18_平面图形与周长", relation_type=KnowledgeRelationType.PREREQ, note="认识直角/平行/垂直后理解长方形与平行四边形"),
    KnowledgeEdge(from_key="18_平面图形与周长", to_key="19_平面图形面积", relation_type=KnowledgeRelationType.PREREQ, note="先分清边长与周长，再推导平面图形面积公式"),
    KnowledgeEdge(from_key="19_平面图形面积", to_key="20_圆的周长与面积", relation_type=KnowledgeRelationType.PREREQ, note="圆的面积通过割补转化为近似长方形推导"),
    KnowledgeEdge(from_key="19_平面图形面积", to_key="21_立体图形与表面积", relation_type=KnowledgeRelationType.PREREQ, note="立体图形表面积是各展开面面积之和"),
    KnowledgeEdge(from_key="20_圆的周长与面积", to_key="21_立体图形与表面积", relation_type=KnowledgeRelationType.PREREQ, note="圆柱表面积需先算底面圆面积与侧面积"),
    KnowledgeEdge(from_key="21_立体图形与表面积", to_key="22_体积与容积", relation_type=KnowledgeRelationType.PREREQ, note="理解底面积与高后推导柱体与锥体体积"),
    KnowledgeEdge(from_key="16_时间与时刻", to_key="29_年月日与闰年", relation_type=KnowledgeRelationType.PREREQ, note="从时分秒扩展到更大的时间单位年月日"),
    KnowledgeEdge(from_key="02_加法和减法", to_key="14_规律与数列", relation_type=KnowledgeRelationType.PREREQ, note="等差与递增规律依赖加减差值观察"),
    KnowledgeEdge(from_key="14_规律与数列", to_key="27_搭配与间隔问题", relation_type=KnowledgeRelationType.PREREQ, note="植树间隔与搭配计数本质是找规律建模"),

    # --- 横向易混对比（CONTRAST） ---
    KnowledgeEdge(from_key="18_平面图形与周长", to_key="19_平面图形面积", relation_type=KnowledgeRelationType.CONTRAST, note="周长是围一周的长度（长度单位），面积是面的大小（面积单位）"),
    KnowledgeEdge(from_key="21_立体图形与表面积", to_key="22_体积与容积", relation_type=KnowledgeRelationType.CONTRAST, note="表面积看外表面（平方），体积/容积看所占空间（立方/升毫升）"),
    KnowledgeEdge(from_key="16_时间与时刻", to_key="29_年月日与闰年", relation_type=KnowledgeRelationType.CONTRAST, note="区分“时刻（点）”与“经过时间（段）”，以及跨日/跨月天数计算"),
    KnowledgeEdge(from_key="07_分数的意义与大小", to_key="10_小数的意义与运算", relation_type=KnowledgeRelationType.CONTRAST, note="分数既可表示具体量也可表示分率；小数与十进分数可互化"),
    KnowledgeEdge(from_key="08_分数加减法", to_key="09_分数乘除法", relation_type=KnowledgeRelationType.CONTRAST, note="分数加减需先通分且分母不变；分数乘法是分子乘分子、分母乘分母"),
    KnowledgeEdge(from_key="11_百分数与折扣", to_key="07_分数的意义与大小", relation_type=KnowledgeRelationType.CONTRAST, note="百分数只表示比率不能带单位，分数带单位时可表示具体数量"),
    KnowledgeEdge(from_key="12_比与比例", to_key="09_分数乘除法", relation_type=KnowledgeRelationType.CONTRAST, note="区分“化简比（结果是比）”与“求比值（结果是一个数）”"),

    # --- 向上拔高与迁移（EXTENSION） ---
    KnowledgeEdge(from_key="08_分数加减法", to_key="26_应用题常见数量关系", relation_type=KnowledgeRelationType.EXTENSION, note="将分数加减融入行程、工程与剩余量应用题"),
    KnowledgeEdge(from_key="13_用字母表示数与方程", to_key="26_应用题常见数量关系", relation_type=KnowledgeRelationType.EXTENSION, note="用列方程替代逆向算术解复杂和差倍/相遇问题"),
    KnowledgeEdge(from_key="18_平面图形与周长", to_key="27_搭配与间隔问题", relation_type=KnowledgeRelationType.EXTENSION, note="封闭图形周围植树与周长分段建模结合"),
    KnowledgeEdge(from_key="12_比与比例", to_key="26_应用题常见数量关系", relation_type=KnowledgeRelationType.EXTENSION, note="正反比例解决行程速度时间比与按比例分配综合题"),
    KnowledgeEdge(from_key="20_圆的周长与面积", to_key="22_体积与容积", relation_type=KnowledgeRelationType.EXTENSION, note="从圆面积迁移到圆柱与圆锥等积变形综合题"),
    KnowledgeEdge(from_key="24_数据统计与平均数", to_key="25_随机现象与可能性", relation_type=KnowledgeRelationType.EXTENSION, note="结合统计图表频数评估事件发生可能性大小"),
]


# 人教版 1~6 年级上下册核心单元 ↔ 30 课 knowledge_key 映射（用于防超纲与教材目录自动挂载知识点）
# 结构：(grade, semester, unit_keyword) -> tuple[knowledge_key, ...]
RENJIAO_UNIT_MAPPINGS: list[tuple[int, str, str, tuple[str, ...]]] = [
    # 一年级上册
    (1, "上册", "准备课", ("01_自然数与数位",)),
    (1, "上册", "位置", ("23_方向位置与图形运动",)),
    (1, "上册", "认识和加减法", ("01_自然数与数位", "02_加法和减法")),
    (1, "上册", "11~20各数的认识", ("01_自然数与数位", "02_加法和减法")),
    (1, "上册", "认识图形", ("21_立体图形与表面积",)),
    (1, "上册", "认识钟表", ("16_时间与时刻",)),
    (1, "上册", "20以内的进位加法", ("02_加法和减法",)),
    # 一年级下册
    (1, "下册", "认识图形", ("18_平面图形与周长",)),
    (1, "下册", "20以内的退位减法", ("02_加法和减法",)),
    (1, "下册", "分类与整理", ("24_数据统计与平均数",)),
    (1, "下册", "100以内数的认识", ("01_自然数与数位",)),
    (1, "下册", "认识人民币", ("28_人民币与找零",)),
    (1, "下册", "100以内的加法和减法", ("02_加法和减法",)),
    (1, "下册", "找规律", ("14_规律与数列",)),
    # 二年级上册
    (2, "上册", "长度单位", ("15_量与单位换算",)),
    (2, "上册", "100以内的加法和减法", ("02_加法和减法",)),
    (2, "上册", "角的初步认识", ("17_角与线的位置关系",)),
    (2, "上册", "表内乘法", ("03_乘法和除法",)),
    (2, "上册", "观察物体", ("23_方向位置与图形运动",)),
    (2, "上册", "认识时间", ("16_时间与时刻",)),
    (2, "上册", "搭配", ("27_搭配与间隔问题",)),
    # 二年级下册
    (2, "下册", "数据收集和整理", ("24_数据统计与平均数",)),
    (2, "下册", "数据收集整理", ("24_数据统计与平均数",)),
    (2, "下册", "表内除法", ("03_乘法和除法",)),
    (2, "下册", "图形的运动", ("23_方向位置与图形运动",)),
    (2, "下册", "混合运算", ("04_四则运算顺序与运算律",)),
    (2, "下册", "有余数的除法", ("03_乘法和除法",)),
    (2, "下册", "万以内数的认识", ("01_自然数与数位",)),
    (2, "下册", "克和千克", ("15_量与单位换算",)),
    (2, "下册", "推理", ("14_规律与数列",)),
    # 三年级上册
    (3, "上册", "时、分、秒", ("16_时间与时刻",)),
    (3, "上册", "万以内的加法和减法", ("02_加法和减法", "05_近似数与估算")),
    (3, "上册", "测量", ("15_量与单位换算",)),
    (3, "上册", "倍的认识", ("03_乘法和除法", "26_应用题常见数量关系")),
    (3, "上册", "多位数乘一位数", ("03_乘法和除法", "05_近似数与估算")),
    (3, "上册", "长方形和正方形", ("18_平面图形与周长",)),
    (3, "上册", "分数的初步认识", ("07_分数的意义与大小", "08_分数加减法")),
    (3, "上册", "集合", ("26_应用题常见数量关系",)),
    # 三年级下册
    (3, "下册", "位置与方向", ("23_方向位置与图形运动",)),
    (3, "下册", "除数是一位数的除法", ("03_乘法和除法", "05_近似数与估算")),
    (3, "下册", "复式统计表", ("24_数据统计与平均数",)),
    (3, "下册", "两位数乘两位数", ("03_乘法和除法",)),
    (3, "下册", "面积", ("19_平面图形面积",)),
    (3, "下册", "年、月、日", ("29_年月日与闰年", "16_时间与时刻")),
    (3, "下册", "小数的初步认识", ("10_小数的意义与运算",)),
    (3, "下册", "搭配", ("27_搭配与间隔问题",)),
    # 四年级上册
    (4, "上册", "大数的认识", ("01_自然数与数位", "05_近似数与估算")),
    (4, "上册", "公顷和平方千米", ("15_量与单位换算", "19_平面图形面积")),
    (4, "上册", "角的度量", ("17_角与线的位置关系",)),
    (4, "上册", "三位数乘两位数", ("03_乘法和除法", "26_应用题常见数量关系")),
    (4, "上册", "平行四边形和梯形", ("17_角与线的位置关系", "18_平面图形与周长")),
    (4, "上册", "除数是两位数的除法", ("03_乘法和除法",)),
    (4, "上册", "条形统计图", ("24_数据统计与平均数",)),
    (4, "上册", "优化", ("26_应用题常见数量关系",)),
    # 四年级下册
    (4, "下册", "四则运算", ("04_四则运算顺序与运算律",)),
    (4, "下册", "观察物体", ("23_方向位置与图形运动",)),
    (4, "下册", "运算律", ("04_四则运算顺序与运算律",)),
    (4, "下册", "小数的意义和性质", ("10_小数的意义与运算", "05_近似数与估算", "15_量与单位换算")),
    (4, "下册", "小数", ("10_小数的意义与运算",)),
    (4, "下册", "三角形", ("17_角与线的位置关系", "18_平面图形与周长")),
    (4, "下册", "小数的加法和减法", ("10_小数的意义与运算",)),
    (4, "下册", "图形的运动", ("23_方向位置与图形运动",)),
    (4, "下册", "平均数与条形统计图", ("24_数据统计与平均数",)),
    (4, "下册", "鸡兔同笼", ("26_应用题常见数量关系",)),
    # 五年级上册
    (5, "上册", "小数乘法", ("10_小数的意义与运算",)),
    (5, "上册", "位置", ("23_方向位置与图形运动",)),
    (5, "上册", "小数除法", ("10_小数的意义与运算", "05_近似数与估算")),
    (5, "上册", "可能性", ("25_随机现象与可能性",)),
    (5, "上册", "简易方程", ("13_用字母表示数与方程",)),
    (5, "上册", "多边形的面积", ("19_平面图形面积",)),
    (5, "上册", "植树问题", ("27_搭配与间隔问题",)),
    # 五年级下册
    (5, "下册", "观察物体", ("23_方向位置与图形运动",)),
    (5, "下册", "因数和倍数", ("06_因数倍数与质数",)),
    (5, "下册", "长方体和正方体", ("21_立体图形与表面积", "22_体积与容积")),
    (5, "下册", "分数的意义和性质", ("07_分数的意义与大小", "06_因数倍数与质数")),
    (5, "下册", "图形的运动", ("23_方向位置与图形运动",)),
    (5, "下册", "分数的加法和减法", ("08_分数加减法",)),
    (5, "下册", "折线统计图", ("24_数据统计与平均数",)),
    (5, "下册", "找次品", ("26_应用题常见数量关系",)),
    # 六年级上册
    (6, "上册", "分数乘法", ("09_分数乘除法",)),
    (6, "上册", "位置与方向", ("23_方向位置与图形运动",)),
    (6, "上册", "分数除法", ("09_分数乘除法",)),
    (6, "上册", "比", ("12_比与比例",)),
    (6, "上册", "圆", ("20_圆的周长与面积",)),
    (6, "上册", "百分数", ("11_百分数与折扣",)),
    (6, "上册", "扇形统计图", ("24_数据统计与平均数",)),
    (6, "上册", "数与形", ("14_规律与数列",)),
    # 六年级下册
    (6, "下册", "负数", ("30_认识正数负数",)),
    (6, "下册", "百分数", ("11_百分数与折扣",)),
    (6, "下册", "圆柱与圆锥", ("21_立体图形与表面积", "22_体积与容积", "20_圆的周长与面积")),
    (6, "下册", "比例", ("12_比与比例",)),
    (6, "下册", "鸽巢问题", ("26_应用题常见数量关系",)),
]

_CN_GRADE_MAP = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}


def _term_rank(grade: int, semester: str) -> int:
    """将 `(年级, 学期)` 映射为线性递增序号（1上=1, 1下=2, ..., 6下=12）。"""
    sem_offset = 0 if semester == "上册" else 1
    return (grade - 1) * 2 + sem_offset + 1


def normalize_grade_semester(grade: str | int, semester: str | None = None) -> tuple[int, str]:
    """将各种年级/学期写法统一归一化为 `(1..6, '上册'|'下册')`。

    示例：
    - `("小学三年级", None)` -> `(3, "下册")`（未指定学期时默认按全学年上+下册）
    - `("三年级上册", None)` -> `(3, "上册")`
    - `(3, "上")` -> `(3, "上册")`
    """
    g_num = 3
    detected_sem: str | None = None

    if isinstance(grade, int):
        g_num = max(1, min(6, grade))
    else:
        text = (grade or "").strip()
        m_digit = re.search(r"[1-6]", text)
        if m_digit:
            g_num = int(m_digit.group(0))
        else:
            for cn, val in _CN_GRADE_MAP.items():
                if cn in text:
                    g_num = val
                    break
        if "上" in text:
            detected_sem = "上册"
        elif "下" in text:
            detected_sem = "下册"

    if semester:
        sem_clean = semester.strip()
        if "上" in sem_clean:
            final_sem = "上册"
        elif "下" in sem_clean:
            final_sem = "下册"
        else:
            final_sem = detected_sem or "下册"
    else:
        final_sem = detected_sem or "下册"

    return g_num, final_sem


class PrimaryMathKnowledgeMap:
    """小学数学 30 课知识图谱与教材大纲管理器。"""

    def __init__(
        self,
        topics: dict[str, TopicMeta] | None = None,
        edges: list[KnowledgeEdge] | None = None,
    ) -> None:
        self.topics: dict[str, TopicMeta] = dict(topics or PRIMARY_MATH_TOPICS)
        self.edges: list[KnowledgeEdge] = list(edges or PRIMARY_MATH_EDGES)
        self._topic_order: dict[str, int] = {k: idx for idx, k in enumerate(self.topics.keys())}

        # 邻接表索引
        self._prereq_parents: dict[str, list[str]] = {k: [] for k in self.topics}
        self._prereq_children: dict[str, list[str]] = {k: [] for k in self.topics}
        self._contrasts: dict[str, list[str]] = {k: [] for k in self.topics}
        self._extensions: dict[str, list[str]] = {k: [] for k in self.topics}

        for edge in self.edges:
            if edge.relation_type == KnowledgeRelationType.PREREQ:
                self._prereq_parents.setdefault(edge.to_key, []).append(edge.from_key)
                self._prereq_children.setdefault(edge.from_key, []).append(edge.to_key)
            elif edge.relation_type == KnowledgeRelationType.CONTRAST:
                self._contrasts.setdefault(edge.from_key, []).append(edge.to_key)
                self._contrasts.setdefault(edge.to_key, []).append(edge.from_key)
            elif edge.relation_type == KnowledgeRelationType.EXTENSION:
                self._extensions.setdefault(edge.from_key, []).append(edge.to_key)

    def list_topics(self) -> list[TopicMeta]:
        return list(self.topics.values())

    def get_topic(self, key: str) -> TopicMeta | None:
        return self.topics.get(key)

    def get_all_edges(self) -> list[KnowledgeEdge]:
        return list(self.edges)

    def get_prerequisites(self, key: str, *, recursive: bool = False) -> list[str]:
        """查询某知识点的前置依赖知识点（支持仅直接前置或递归展开全部祖先）。"""
        if not recursive:
            return list(dict.fromkeys(self._prereq_parents.get(key, [])))

        visited: set[str] = set()
        queue: deque[str] = deque(self._prereq_parents.get(key, []))
        while queue:
            cur = queue.popleft()
            if cur in visited:
                continue
            visited.add(cur)
            for parent in self._prereq_parents.get(cur, []):
                if parent not in visited:
                    queue.append(parent)
        return self.topological_weakness_order(list(visited))

    def get_contrasts(self, key: str) -> list[str]:
        """查询与某知识点横向易混的对比知识点（双向对称）。"""
        return list(dict.fromkeys(self._contrasts.get(key, [])))

    def get_extensions(self, key: str) -> list[str]:
        """查询某知识点向上拔高/迁移应用的目标知识点。"""
        return list(dict.fromkeys(self._extensions.get(key, [])))

    def topological_weakness_order(
        self,
        weak_keys: list[str],
        *,
        include_missing_prereqs: bool = False,
    ) -> list[str]:
        """对一组薄弱知识点执行稳定拓扑排序，严格保证“前置基础优先于后继知识点”。

        参数：
            weak_keys: 待排序的薄弱知识点列表（自动去重，未知 key 保留在末尾）。
            include_missing_prereqs: 为 True 时自动补入这些薄弱点的前置祖先一起排序。
        """
        dedup_input = list(dict.fromkeys(k for k in weak_keys if k))
        if not dedup_input:
            return []

        node_set: set[str] = set(dedup_input)
        if include_missing_prereqs:
            stack = list(dedup_input)
            while stack:
                cur = stack.pop()
                for p in self._prereq_parents.get(cur, []):
                    if p not in node_set:
                        node_set.add(p)
                        stack.append(p)

        # 构造传递闭包意义下的子图依赖（例如输入含 [06, 08] 但不含 07，06 仍应排在 08 之前！）
        in_degree: dict[str, int] = {k: 0 for k in node_set}
        adj: dict[str, list[str]] = {k: [] for k in node_set}

        # 计算每个节点在全图中的所有祖先
        ancestors_cache: dict[str, set[str]] = {}
        for k in node_set:
            anc: set[str] = set()
            q = deque(self._prereq_parents.get(k, []))
            while q:
                p = q.popleft()
                if p not in anc:
                    anc.add(p)
                    q.extend(self._prereq_parents.get(p, []))
            ancestors_cache[k] = anc

        for target in node_set:
            for anc in ancestors_cache[target]:
                if anc in node_set and anc != target:
                    adj[anc].append(target)
                    in_degree[target] += 1

        # 稳定 tie-break：按内置课程编号顺序（未知 key 按输入顺序排后）
        input_pos = {k: i for i, k in enumerate(dedup_input)}

        def _sort_key(k: str) -> tuple[int, int]:
            return (self._topic_order.get(k, 999), input_pos.get(k, 999))

        ready = sorted([k for k, deg in in_degree.items() if deg == 0], key=_sort_key)
        ordered: list[str] = []

        while ready:
            cur = ready.pop(0)
            ordered.append(cur)
            for nxt in adj[cur]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    ready.append(nxt)
                    ready.sort(key=_sort_key)

        # 兜底：若外部自定义边意外有环，按确定顺序补齐剩余节点
        if len(ordered) < len(node_set):
            remaining = sorted([k for k in node_set if k not in ordered], key=_sort_key)
            ordered.extend(remaining)
        return ordered

    def get_grade_allowed_keys(self, grade: str | int, semester: str | None = None) -> list[str]:
        """返回指定年级与学期大纲允许考查的全部 `knowledge_key`（防超纲硬边界）。"""
        g_num, sem = normalize_grade_semester(grade, semester)
        limit_rank = _term_rank(g_num, sem)
        allowed = [
            key
            for key, meta in self.topics.items()
            if _term_rank(meta.intro_grade, meta.intro_semester) <= limit_rank
        ]
        # 补充该学期及之前人教版明确出现的单元知识点
        for m_grade, m_sem, _, keys in RENJIAO_UNIT_MAPPINGS:
            if _term_rank(m_grade, m_sem) <= limit_rank:
                for k in keys:
                    if k in self.topics and k not in allowed:
                        allowed.append(k)
        return sorted(allowed, key=lambda k: self._topic_order.get(k, 999))

    def is_within_grade_syllabus(
        self,
        knowledge_key: str,
        grade: str | int,
        semester: str | None = None,
    ) -> bool:
        """判断指定知识点是否在某年级/学期教学大纲范围内。"""
        return knowledge_key in set(self.get_grade_allowed_keys(grade, semester))

    def map_unit_to_knowledge_keys(
        self,
        grade: str | int,
        semester: str | None,
        unit_title: str,
    ) -> list[str]:
        """将人教版课本单元标题（如 `8 分数的初步认识`）精准映射到 30 课 `knowledge_key` 列表。"""
        g_num, sem = normalize_grade_semester(grade, semester)
        clean_title = re.sub(r"^\d+[\s.、]*", "", (unit_title or "").strip())
        if not clean_title:
            return []

        matched: list[str] = []
        # 1) 优先同年级同学期精确/子串匹配（按关键词长度降序避免短词抢占）
        same_term = [
            (kw, keys)
            for m_g, m_s, kw, keys in RENJIAO_UNIT_MAPPINGS
            if m_g == g_num and m_s == sem
        ]
        for kw, keys in sorted(same_term, key=lambda x: len(x[0]), reverse=True):
            if kw in clean_title:
                for k in keys:
                    if k not in matched:
                        matched.append(k)
        if matched:
            return matched

        # 2) 回退到跨学期/跨年级单元关键词匹配（仍按大纲上限过滤）
        allowed_set = set(self.get_grade_allowed_keys(g_num, sem))
        for _, _, kw, keys in sorted(RENJIAO_UNIT_MAPPINGS, key=lambda x: len(x[2]), reverse=True):
            if kw in clean_title:
                for k in keys:
                    if k in allowed_set and k not in matched:
                        matched.append(k)
        if matched:
            return matched

        # 3) 最终按 30 课 TopicMeta.keywords 做模糊兜底匹配
        for key, meta in self.topics.items():
            if any(kw in clean_title for kw in meta.keywords):
                if key not in matched:
                    matched.append(key)
        return matched


_DEFAULT_KNOWLEDGE_MAP: PrimaryMathKnowledgeMap | None = None


def get_default_knowledge_map() -> PrimaryMathKnowledgeMap:
    """获取默认 30 课小学数学知识图谱单例。"""
    global _DEFAULT_KNOWLEDGE_MAP
    if _DEFAULT_KNOWLEDGE_MAP is None:
        _DEFAULT_KNOWLEDGE_MAP = PrimaryMathKnowledgeMap()
    return _DEFAULT_KNOWLEDGE_MAP
