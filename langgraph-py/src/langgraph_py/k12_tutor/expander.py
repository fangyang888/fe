"""k12_tutor 知识点三维拓展与四维深入研究引擎（KnowledgeExpander）。

核心能力：
1. **三维拓展（`expand`）**：结合 `knowledge_map` 关系边（`prereq` / `contrast` / `extension`）与双库查证，
   按需生成「前置补基小测 / 横向易混对比表 / 向上拔高生活应用题」；
2. **深入研究模式（`deep_dive`）**：面向学有余力或想彻底搞懂底层逻辑的孩子，按 4 个维度输出深度探究报告：
   `① 底层原理（为什么这样算）`、`② 一题多解对比`、`③ 边界与反例实验`、`④ 出题陷阱与自查口诀`。
"""

from __future__ import annotations

from enum import Enum
import json
from pathlib import Path
import sqlite3

from pydantic import BaseModel, Field

from .knowledge_map import (
    PrimaryMathKnowledgeMap,
    get_default_knowledge_map,
    normalize_grade_semester,
)
from .llm import BaseK12LLM, ModelTier
from .paper_grader import CONCEPTS_KB_ID, DEFAULT_K12_KB_DIR, TEXTBOOK_KB_ID
from .schemas import KnowledgeRelationType

_GRADE_CN = {1: "一年级", 2: "二年级", 3: "三年级", 4: "四年级", 5: "五年级", 6: "六年级"}


class ExpansionDirection(str, Enum):
    """三维知识拓展方向。"""

    PREREQ = "prereq"          # 向下补基：前置基础回顾与诊断小测
    CONTRAST = "contrast"      # 横向辨析：易混知识点对比表
    EXTENSION = "extension"    # 向上拔高：跨主题生活综合应用
    ALL = "all"                # 三维全景拓展


class ExpansionReport(BaseModel):
    """三维知识拓展报告。"""

    knowledge_key: str
    topic_title: str
    grade: str
    direction: ExpansionDirection
    prereq_keys: list[str] = Field(default_factory=list)
    contrast_keys: list[str] = Field(default_factory=list)
    extension_keys: list[str] = Field(default_factory=list)
    prereq_section: str = ""
    contrast_section: str = ""
    extension_section: str = ""
    evidence_paths: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [
            f"# 🧭 知识点三维拓展：{self.topic_title}（`{self.knowledge_key}`）",
            "",
            f"> **学段**：{self.grade} ｜ **拓展方向**：`{self.direction.value}`",
            "",
        ]
        if self.prereq_section:
            lines.extend(["## 🧱 一、前置补基回顾与小测", self.prereq_section, ""])
        if self.contrast_section:
            lines.extend(["## ⚖️ 二、横向易混对比表", self.contrast_section, ""])
        if self.extension_section:
            lines.extend(["## 🚀 三、向上拔高生活应用题", self.extension_section, ""])
        if self.evidence_paths:
            lines.append(f"**📖 教材与概念卡出处**：{'；'.join(self.evidence_paths[:4])}")
        return "\n".join(lines).strip()


class DeepDiveReport(BaseModel):
    """四维深入研究报告。"""

    topic: str
    resolved_knowledge_key: str
    grade: str
    dim1_underlying_principle: str
    dim2_multi_solutions: str
    dim3_boundary_and_counterexamples: str
    dim4_traps_and_checklist: str
    evidence_paths: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [
            f"# 🔬 深入研究报告：{self.topic}",
            "",
            f"> **学段**：{self.grade} ｜ **锚定知识点**：`{self.resolved_knowledge_key}`",
            "",
            "## ① 底层原理（为什么这样算）",
            self.dim1_underlying_principle,
            "",
            "## ② 一题多解对比",
            self.dim2_multi_solutions,
            "",
            "## ③ 边界与反例实验",
            self.dim3_boundary_and_counterexamples,
            "",
            "## ④ 出题陷阱与自查口诀",
            self.dim4_traps_and_checklist,
        ]
        if self.evidence_paths:
            lines.append(f"\n**📖 教材与概念卡出处**：{'；'.join(self.evidence_paths[:4])}")
        return "\n".join(lines).strip()


class _LLMExpansionPayload(BaseModel):
    prereq_section: str = ""
    contrast_section: str = ""
    extension_section: str = ""


class _LLMDeepDivePayload(BaseModel):
    dim1_underlying_principle: str
    dim2_multi_solutions: str
    dim3_boundary_and_counterexamples: str
    dim4_traps_and_checklist: str


# 离线四维深研精选内容（围绕小学数学高频核心模块，0 API 费用也能提供深度教学价值）
_OFFLINE_DEEP_DIVE: dict[str, tuple[str, str, str, str]] = {
    "08_分数加减法": (
        "分数本质上是**“多少个相同大小的分数单位”**。比如 `1/8 + 3/8`，就是 `1 个 1/8` 加上 `3 个 1/8`，"
        "合起来自然是 `4 个 1/8`（即 `4/8 = 1/2`）。分母代表“每一份有多大”，就像“1 个苹果 + 3 个苹果 = 4 个苹果”，"
        "单位“苹果”（分母 8）绝不会变成“双倍苹果”（16）！这也是同分母相加分母不变的根本原因。",
        "**例题**：一块巧克力平均分成 8 块，哥哥吃了 `1/8`，弟弟吃了 `3/8`，还剩这块巧克力的几分之几？\n"
        "- **解法一（连减法）**：`1 - 1/8 - 3/8 = 7/8 - 3/8 = 4/8 = 1/2`（按吃掉顺序一步步减，直观不易漏）。\n"
        "- **解法二（先合后减法）**：先算一共吃了 `1/8 + 3/8 = 4/8`，再算剩下 `1 - 4/8 = 4/8 = 1/2`（先算总消耗，步骤更紧凑）。\n"
        "- **对比**：当有多个人一起吃时，解法二把“先求和再减 1”打包，计算更省力。",
        "- **边界 1（分子等于分母）**：当结果算出 `8/8` 时，表示取满了全部 8 份，必须化简写作整数 `1`；\n"
        "- **边界 2（0 的情况）**：`3/7 - 3/7 = 0`，不能写成 `0/7`；\n"
        "- **反例实验（分母不同不能直接加）**：拿一张纸的一半 `1/2` 和另一张同样纸的 `1/4` 拼在一起，拼出的是 `3/4`，"
        "而不是 `(1+1)/(2+4) = 2/6`！因为两份大小不同，必须先切成同样大小的小块（通分）才能数份数。",
        "- **陷阱 1**：把分母也加起来（`1/8 + 3/8 → 4/16`）；\n"
        "- **陷阱 2**：算出 `3/6`、`4/8` 后忘了约分成最简分数；\n"
        "- **陷阱 3**：遇到 `1 - 3/5` 忘了把 `1` 改写成 `5/5`；\n"
        "- **自查口诀**：> **分母同、看份数，分子加减分母住；遇到 1、先变形，算完约分最标准！**",
    ),
    "18_平面图形与周长": (
        "**周长**的“周”是“绕一圈”，“长”是“长度”，指封闭图形**外边缘一整圈线段的长度总和**。"
        "长方形有 2 条相等的长和 2 条相等的宽，所以 `长 + 宽 + 长 + 宽` 可以合并成 `(长 + 宽) × 2`；"
        "正方形 4 条边全相等，所以简化为 `边长 × 4`。",
        "**例题**：长 8 厘米、宽 4 厘米的长方形，求周长。\n"
        "- **解法一（定义连加法）**：`8 + 4 + 8 + 4 = 24`（厘米）—— 紧扣定义，适合不规则图形与初学者检查；\n"
        "- **解法二（分组乘法）**：`8 × 2 + 4 × 2 = 16 + 8 = 24`（厘米）—— 两条长加两条宽，思路清晰；\n"
        "- **解法三（半周长 × 2）**：`(8 + 4) × 2 = 12 × 2 = 24`（厘米）—— 算得最快，也是最常用公式！",
        "- **边界 1（不封闭图形没有周长）**：角、开口折线围不成一个封闭区域，不能说它有周长；\n"
        "- **边界 2（靠墙围篱笆只算 3 条边）**：如果长方形菜园有一面靠墙，周长公式不能硬套 `×2`，只需算不靠墙的三条边；\n"
        "- **反例实验（剪掉一角周长未必变短）**：从长方形右上角剪掉一个小长方形，面积变小了，但把凹进去的两条边向外“平移”补回原角，"
        "你会惊讶地发现——**周长竟然完全不变**！",
        "- **陷阱 1**：长方形只算 `长 + 宽` 忘了乘 2；\n"
        "- **陷阱 2**：题目长用分米、宽用厘米，没先统一单位就直接相加；\n"
        "- **陷阱 3**：把周长（长度单位：厘米）和面积（面积单位：平方厘米）混淆；\n"
        "- **自查口诀**：> **周长绕边走一圈，单位统一再开算；靠墙少边画图看，写完数值带长度！**",
    ),
}


class KnowledgeExpander:
    """结合知识图谱与教材双库的「三维拓展 + 四维深研」引擎。"""

    def __init__(
        self,
        *,
        kb_dir: str | Path = DEFAULT_K12_KB_DIR,
        llm: BaseK12LLM | None = None,
        knowledge_map: PrimaryMathKnowledgeMap | None = None,
    ) -> None:
        self.kb_dir = Path(kb_dir)
        self.llm = llm
        self.knowledge_map = knowledge_map or get_default_knowledge_map()

    def _resolve_knowledge_key(self, topic_or_key: str) -> str:
        raw = (topic_or_key or "").strip()
        if raw in self.knowledge_map.topics:
            return raw
        # 1) 标题精确/子串优先
        for k, meta in self.knowledge_map.topics.items():
            if raw in k or raw in meta.title or meta.title in raw:
                return k
        # 2) 按关键词最长命中长度与命中总分择优（避免短词“分数”抢占“分数加减/同分母”）
        best_key: str | None = None
        best_score: tuple[int, int] = (0, 0)
        for k, meta in self.knowledge_map.topics.items():
            matched_lens = [len(kw) for kw in meta.keywords if kw in raw or raw in kw]
            if matched_lens:
                score = (max(matched_lens), sum(matched_lens))
                if score > best_score:
                    best_score = score
                    best_key = k
        return best_key or raw

    def _lookup_evidence(self, keys: list[str], grade: str, limit: int = 4) -> tuple[str, list[str]]:
        meta_db = self.kb_dir / "kb_meta.db"
        if not meta_db.exists():
            return "", []

        g_num, _ = normalize_grade_semester(grade)
        grade_cn = _GRADE_CN.get(g_num, "三年级")
        paths: list[str] = []
        snippets: list[str] = []

        conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.cursor()
            for k in keys[:3]:
                f_row = cur.execute(
                    "SELECT file_id, file_name FROM kb_files WHERE kb_id = ? AND file_name LIKE ? LIMIT 1",
                    (CONCEPTS_KB_ID, f"{k}%"),
                ).fetchone()
                if f_row:
                    c_row = cur.execute(
                        "SELECT breadcrumbs_json, content FROM kb_chunks WHERE file_id = ? ORDER BY chunk_index ASC LIMIT 1",
                        (f_row["file_id"],),
                    ).fetchone()
                    if c_row:
                        bc = json.loads(c_row["breadcrumbs_json"] or "[]")
                        p = " / ".join(bc) if bc else f_row["file_name"]
                        if p not in paths:
                            paths.append(p)
                        snippets.append(f"【概念卡：{p}】\n{(c_row['content'] or '')[:420]}")

            # 补充一条本年级课本出处
            primary_meta = self.knowledge_map.get_topic(keys[0]) if keys else None
            if primary_meta:
                tb_files = cur.execute(
                    "SELECT file_id FROM kb_files WHERE kb_id = ? AND file_name LIKE ?",
                    (TEXTBOOK_KB_ID, f"%{grade_cn}%"),
                ).fetchall()
                fids = [r["file_id"] for r in tb_files]
                for kw in primary_meta.keywords[:3]:
                    if fids:
                        ph = ",".join("?" for _ in fids)
                        row = cur.execute(
                            f"SELECT breadcrumbs_json, content FROM kb_chunks WHERE kb_id = ? AND file_id IN ({ph}) AND breadcrumbs_json LIKE ? LIMIT 1",
                            [TEXTBOOK_KB_ID, *fids, f"%{kw}%"],
                        ).fetchone()
                    else:
                        row = None
                    if row:
                        bc = json.loads(row["breadcrumbs_json"] or "[]")
                        p = " / ".join(bc)
                        if p and p not in paths:
                            paths.append(p)
                        snippets.append(f"【教材：{p}】\n{(row['content'] or '')[:320]}")
                        break
        finally:
            conn.close()

        return "\n\n".join(snippets[:limit]), paths[:limit]

    def _edge_note(self, a: str, b: str, rel: KnowledgeRelationType) -> str:
        for e in self.knowledge_map.edges:
            if e.relation_type != rel:
                continue
            if (e.from_key == a and e.to_key == b) or (
                rel == KnowledgeRelationType.CONTRAST and e.from_key == b and e.to_key == a
            ):
                return e.note
        return ""

    # ------------------------------------------------------------------
    # 1. 三维拓展（expand）
    # ------------------------------------------------------------------
    def expand(
        self,
        knowledge_key: str,
        *,
        direction: ExpansionDirection | str = ExpansionDirection.ALL,
        grade: str = "小学三年级",
        semester: str = "上册",
    ) -> ExpansionReport:
        """围绕指定知识点展开三维拓展（前置补基 / 横向易混对比 / 向上拔高应用）。"""
        dir_enum = ExpansionDirection(direction)
        resolved_key = self._resolve_knowledge_key(knowledge_key)
        meta = self.knowledge_map.get_topic(resolved_key)
        topic_title = meta.title if meta else resolved_key

        prereqs = self.knowledge_map.get_prerequisites(resolved_key)
        contrasts = self.knowledge_map.get_contrasts(resolved_key)
        extensions = self.knowledge_map.get_extensions(resolved_key)
        allowed_set = set(self.knowledge_map.get_grade_allowed_keys(grade, semester))

        rel_keys = [resolved_key, *prereqs[:1], *contrasts[:1], *extensions[:1]]
        context_text, evidence_paths = self._lookup_evidence(rel_keys, grade=grade)

        prereq_sec = ""
        contrast_sec = ""
        ext_sec = ""

        if self.llm is not None:
            sys_prompt = (
                f"你是擅长启发思维的中国{grade}数学教研名师。请围绕知识点「{topic_title}（{resolved_key}）」"
                f"按要求方向 `{dir_enum.value}` 生成三维拓展内容（不涉及的方向留空字符串）。\n"
                "只输出纯 JSON：`{\"prereq_section\": \"...\", \"contrast_section\": \"...\", \"extension_section\": \"...\"}`。\n"
                "要求：`contrast_section` 使用清晰 Markdown 对比表格；`extension_section` 给出 1 道贴近生活且不超纲的拔高应用题与思路引导。"
            )
            usr_prompt = (
                f"前置知识点：{prereqs}\n横向易混知识点：{contrasts}\n向上拔高知识点：{extensions}\n"
                f"当前年级允许大纲：{sorted(allowed_set)}\n\n【双库参考资料】\n{context_text or '（无）'}"
            )
            res = self.llm.complete_structured(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
                _LLMExpansionPayload,
                tier=ModelTier.STRONG,
                max_retries=2,
                temperature=0.3,
            )
            if res.ok and res.parsed is not None:
                prereq_sec = res.parsed.prereq_section
                contrast_sec = res.parsed.contrast_section
                ext_sec = res.parsed.extension_section

        # 离线构建或补齐 LLM 未覆盖的维度
        if dir_enum in (ExpansionDirection.PREREQ, ExpansionDirection.ALL) and not prereq_sec:
            prereq_sec = self._build_offline_prereq(resolved_key, topic_title, prereqs)
        if dir_enum in (ExpansionDirection.CONTRAST, ExpansionDirection.ALL) and not contrast_sec:
            contrast_sec = self._build_offline_contrast(resolved_key, topic_title, contrasts)
        if dir_enum in (ExpansionDirection.EXTENSION, ExpansionDirection.ALL) and not ext_sec:
            ext_sec = self._build_offline_extension(resolved_key, topic_title, extensions, allowed_set)

        return ExpansionReport(
            knowledge_key=resolved_key,
            topic_title=topic_title,
            grade=grade,
            direction=dir_enum,
            prereq_keys=prereqs,
            contrast_keys=contrasts,
            extension_keys=extensions,
            prereq_section=prereq_sec if dir_enum in (ExpansionDirection.PREREQ, ExpansionDirection.ALL) else "",
            contrast_section=contrast_sec if dir_enum in (ExpansionDirection.CONTRAST, ExpansionDirection.ALL) else "",
            extension_section=ext_sec if dir_enum in (ExpansionDirection.EXTENSION, ExpansionDirection.ALL) else "",
            evidence_paths=evidence_paths,
        )

    def _build_offline_prereq(self, key: str, title: str, prereqs: list[str]) -> str:
        if not prereqs:
            return f"「{title}」已经是数与代数/几何的起步基石知识点，重点夯实生活直觉与基础口算即可。"
        lines = [f"要稳稳拿下「{title}」，必须先打牢以下前置基石："]
        for p in prereqs:
            p_meta = self.knowledge_map.get_topic(p)
            p_title = p_meta.title if p_meta else p
            note = self._edge_note(p, key, KnowledgeRelationType.PREREQ)
            lines.append(f"- **`{p}`（{p_title}）**：{note or '核心前置基础'}")
        lines.append("\n**补基热身小测**：")
        if "07_分数的意义与大小" in prereqs:
            lines.append("1. 把 1 根绳子平均分成 8 段，每段是这根绳子的几分之几？3 段是几个这样的分数单位？（答：`1/8`，3 个）")
        elif "15_量与单位换算" in prereqs:
            lines.append("1. 单位换算热身：1 分米 = （ ）厘米，2 米 = （ ）厘米。（答：10，200）")
        else:
            lines.append(f"1. 用自己的话复述「{prereqs[0]}」的一条核心规则，并举一个生活中的小例子。")
        return "\n".join(lines)

    def _build_offline_contrast(self, key: str, title: str, contrasts: list[str]) -> str:
        if not contrasts:
            return (
                f"| 对比维度 | {title} | 常见误区对照 |\n"
                "| :--- | :--- | :--- |\n"
                f"| 核心含义 | 紧扣「{title}」课本定义与适用条件 | 凭感觉套公式、忽略前提条件 |\n"
                "| 自查要点 | 圈关键词 → 列规范算式 → 查单位与化简 | 算完直接交卷不验算 |"
            )

        target_c = contrasts[0]
        c_meta = self.knowledge_map.get_topic(target_c)
        c_title = c_meta.title if c_meta else target_c
        note = self._edge_note(key, target_c, KnowledgeRelationType.CONTRAST)

        if {key, target_c} == {"18_平面图形与周长", "19_平面图形面积"}:
            return (
                "| 对比维度 | 平面图形与周长 | 平面图形面积 |\n"
                "| :--- | :--- | :--- |\n"
                "| 本质含义 | 绕图形外边缘一整圈的**线的长度** | 图形所占**平面的大小** |\n"
                "| 长方形公式 | `(长 + 宽) × 2` | `长 × 宽` |\n"
                "| 常用单位 | 厘米、分米、米（长度单位） | 平方厘米、平方分米、平方米（带“平方”） |\n"
                "| 秒辨口诀 | **周长看边框，围篱笆算周长** | **面积看里面，铺地砖算面积** |"
            )

        return (
            f"| 对比维度 | {title}（`{key}`） | {c_title}（`{target_c}`） |\n"
            "| :--- | :--- | :--- |\n"
            f"| 核心辨析 | {note or f'聚焦「{title}」的核心定义与运算规则'} | 容易混淆点：注意与「{c_title}」在单位、适用场景上的本质差异 |\n"
            "| 解题第一步 | 先判断题目求的是哪一类量，圈出关键词 | 做完后反向核对单位和结果合理性 |"
        )

    def _build_offline_extension(
        self,
        key: str,
        title: str,
        extensions: list[str],
        allowed_set: set[str],
    ) -> str:
        ext_notes: list[str] = []
        for ex in extensions:
            ex_meta = self.knowledge_map.get_topic(ex)
            ex_title = ex_meta.title if ex_meta else ex
            tag = "" if ex in allowed_set else "（高年级进阶预告）"
            note = self._edge_note(key, ex, KnowledgeRelationType.EXTENSION)
            ext_notes.append(f"- **`{ex}`（{ex_title}）{tag}**：{note or '综合迁移应用'}")

        header = "\n".join(ext_notes) if ext_notes else f"- 将「{title}」迁移到真实生活多步综合问题中。"
        if key == "08_分数加减法":
            challenge = (
                "\n\n**生活拔高挑战题**：\n"
                "周末野餐，妈妈把一张披萨平均切成了 8 块。爸爸吃了 `3/8`，妈妈吃了 `2/8`，小明吃了 `1/8`。\n"
                "（1）一家三口一共吃了这张披萨的几分之几？（需化成最简分数）\n"
                "（2）剩下的披萨占整张披萨的几分之几？\n"
                "> **思路引导**：先算总消耗 `3/8 + 2/8 + 1/8 = 6/8 = 3/4`；再用整体 `1 = 8/8` 减去吃掉的 `6/8`，剩 `2/8 = 1/4`。"
            )
        elif key == "18_平面图形与周长":
            challenge = (
                "\n\n**生活拔高挑战题**：\n"
                "爷爷想用篱笆靠着一面长墙围一个长 10 米、宽 6 米的长方形菜园（长边靠墙），至少需要多少米篱笆？\n"
                "> **思路引导**：画草图看清靠墙的那条长边不需要围篱笆！只需要围 `1 条长 + 2 条宽 = 10 + 6 × 2 = 22`（米）。"
            )
        else:
            challenge = (
                f"\n\n**生活拔高挑战题**：\n"
                f"请你当一回“小出题人”：结合「{title}」和今天买文具/分零食的真实场景，自编一道两步计算的生活应用题，并写出分步算式与“答”句！"
            )
        return header + challenge

    # ------------------------------------------------------------------
    # 2. 深入研究模式（deep_dive：4 维度）
    # ------------------------------------------------------------------
    def deep_dive(
        self,
        topic: str,
        *,
        grade: str = "小学三年级",
        semester: str = "上册",
    ) -> DeepDiveReport:
        """围绕指定主题输出 4 维深入研究报告（底层原理 / 一题多解 / 边界反例 / 陷阱与口诀）。"""
        resolved_key = self._resolve_knowledge_key(topic)
        meta = self.knowledge_map.get_topic(resolved_key)
        display_topic = f"{topic}（{meta.title}）" if (meta and meta.title not in topic) else topic
        context_text, evidence_paths = self._lookup_evidence([resolved_key], grade=grade)

        if self.llm is not None:
            sys_prompt = (
                f"你是擅长数学思维深研的{grade}名师，请针对主题「{display_topic}」输出 4 维深入研究报告：\n"
                "1. `dim1_underlying_principle`：底层原理（为什么这样算，用孩子听得懂的直观模型讲透）；\n"
                "2. `dim2_multi_solutions`：一题多解对比（给出 1 道代表例题与至少 2 种解法横向对比优劣）；\n"
                "3. `dim3_boundary_and_counterexamples`：边界与反例实验（什么情况下公式失效或直觉出错）；\n"
                "4. `dim4_traps_and_checklist`：出题陷阱清单与 1 句朗朗上口的自查口诀。\n"
                "严格不超纲，只输出纯 JSON 对象。"
            )
            usr_prompt = f"学段：{grade}{semester}\n锚定知识点：{resolved_key}\n\n【双库参考资料】\n{context_text or '（无）'}"
            res = self.llm.complete_structured(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
                _LLMDeepDivePayload,
                tier=ModelTier.STRONG,
                max_retries=2,
                temperature=0.3,
            )
            if res.ok and res.parsed is not None:
                p = res.parsed
                return DeepDiveReport(
                    topic=display_topic,
                    resolved_knowledge_key=resolved_key,
                    grade=grade,
                    dim1_underlying_principle=p.dim1_underlying_principle,
                    dim2_multi_solutions=p.dim2_multi_solutions,
                    dim3_boundary_and_counterexamples=p.dim3_boundary_and_counterexamples,
                    dim4_traps_and_checklist=p.dim4_traps_and_checklist,
                    evidence_paths=evidence_paths,
                )

        # 离线 0 API 费用四维深研输出
        if resolved_key in _OFFLINE_DEEP_DIVE:
            d1, d2, d3, d4 = _OFFLINE_DEEP_DIVE[resolved_key]
        else:
            excerpt = context_text[:300] if context_text else f"围绕「{display_topic}」紧扣课本核心定义展开。"
            d1 = f"**核心本质**：{excerpt}\n\n用“单位/份数/图形”模型把抽象公式还原成看得见的实物操作，就能真正明白为什么这样算。"
            d2 = (
                f"- **解法一（定义直推法）**：直接按照「{display_topic}」的基础定义一步一步展开，最稳妥不易错；\n"
                "- **解法二（模型/公式简算法）**：识别数量关系或运算律后合并同类步骤，速度更快、适合检验解法一的结果。"
            )
            d3 = (
                "- **边界检验**：把题目里的数字换成 `0`、`1` 或特别简单的数，检验公式是否依然成立；\n"
                "- **反例实验**：故意去掉定义里的一个前提词（如“平均分”“封闭图形”“单位统一”），立刻能看出为什么少了前提就会算错！"
            )
            d4 = (
                "- **高频陷阱**：① 漏看隐含条件或单位不统一；② 中间步骤抄错数；③ 算完忘记化简、写单位或写“答”；\n"
                f"- **自查口诀**：> **学透「{meta.title if meta else topic}」三步走：先看前提懂原理，多解互验找反例，单位答句查到底！**"
            )

        return DeepDiveReport(
            topic=display_topic,
            resolved_knowledge_key=resolved_key,
            grade=grade,
            dim1_underlying_principle=d1,
            dim2_multi_solutions=d2,
            dim3_boundary_and_counterexamples=d3,
            dim4_traps_and_checklist=d4,
            evidence_paths=evidence_paths,
        )
