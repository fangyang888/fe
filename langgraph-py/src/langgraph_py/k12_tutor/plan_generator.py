"""k12_tutor 个性化阶段学习方案生成器（StudyPlanGenerator）。

算法闭环：
1. 汇总 `student_mastery` 薄弱点 + 最近整卷 `mistake_type_distribution` + `mistake_book` 到期错题；
2. 调 `knowledge_map.topological_weakness_order` 严守 **「先补前置，再攻当前，最后拔高」** 顺序；
3. 按错因分布动态配比每日任务结构（概念弱多配讲义与例题，粗心/规范弱多配限时基础验算与三查清单，思路弱多配圈词画图）；
4. 输出结构化 `StudyPlan` 并落盘 `store.save_study_plan`，附可直接打印/发给家长的 Markdown 计划表（含每日验收标准与家长 3 分钟抽查话术）。
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
import uuid

from .english_knowledge_map import (
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
)
from .knowledge_map import PrimaryMathKnowledgeMap, get_default_knowledge_map
from .learner_memory import LearnerMemoryManager
from .llm import BaseK12LLM, ModelTier
from .schemas import DailyTask, K12MistakeType, MistakeRecord, StudentMastery, StudyPlan
from .store import K12StudyStore

_MISTAKE_CN: dict[str, str] = {
    K12MistakeType.CONCEPT_GAP.value: "概念/公式理解偏差",
    K12MistakeType.PREREQUISITE_WEAK.value: "前置基础薄弱",
    K12MistakeType.CARELESS_CALCULATION.value: "计算粗心/抄错数",
    K12MistakeType.MISREAD_CONDITION.value: "审题漏条件/看错单位",
    K12MistakeType.STRATEGY_STUCK.value: "思路卡壳/未作答",
    K12MistakeType.FORMAT_INCOMPLETE.value: "书写规范扣分（约分/单位/答句）",
}


def render_study_plan_md(
    plan: StudyPlan,
    *,
    knowledge_map: PrimaryMathKnowledgeMap | None = None,
    english_knowledge_map: PrimaryEnglishKnowledgeMap | None = None,
) -> str:
    """将结构化 `StudyPlan` 渲染为可直接打印或发给家长的清晰 Markdown 计划表（兼容数学与英语）。"""
    km = knowledge_map or get_default_knowledge_map()
    ekm = english_knowledge_map or get_default_english_knowledge_map()

    def _fmt_topic(k: str) -> str:
        meta = ekm.get_topic(k) if k.startswith("en_") else km.get_topic(k)
        if meta is None:
            meta = km.get_topic(k) or ekm.get_topic(k)
        return f"{meta.title}（`{k}`）" if meta else f"`{k}`"

    priority_str = " → ".join(_fmt_topic(k) for k in plan.priority_knowledge_order) or "按当前教材进度稳步推进"
    lines = [
        f"# 📅 {plan.horizon_days} 天个性化提分学习方案",
        "",
        f"> **学生**：`{plan.student_id}` ｜ **方案 ID**：`{plan.plan_id}` ｜ **周期**：{plan.horizon_days} 天",
        "",
        "## 🩺 一、学情诊断与补弱策略",
        plan.diagnosis_summary,
        "",
        f"- **拓扑补弱优先级（先补前置 → 再攻当前 → 最后拔高）**：{priority_str}",
        "",
        "## 🗓️ 二、每日可执行学习安排",
        "",
    ]
    for day in plan.daily_schedule:
        lines.append(f"### Day {day.day_index} · 聚焦「{_fmt_topic(day.focus_knowledge_key)}」（约 {day.estimated_minutes} 分钟）")
        for idx, t in enumerate(day.tasks, start=1):
            lines.append(f"{idx}. {t}")
        if day.goal_check:
            lines.append(f"- **✅ 今日验收标准**：{day.goal_check}")
        lines.append("")

    if plan.parent_guidance:
        lines.append("## 👨‍👩‍👧 三、家长在家 3 分钟抽查话术")
        for g in plan.parent_guidance:
            lines.append(f"- {g}")

    return "\n".join(lines).strip()


class StudyPlanGenerator:
    """基于知识图谱拓扑排序与错因画像的 7/14 天个性化学习方案生成器。"""

    def __init__(
        self,
        *,
        store: K12StudyStore,
        llm: BaseK12LLM | None = None,
        knowledge_map: PrimaryMathKnowledgeMap | None = None,
        english_knowledge_map: PrimaryEnglishKnowledgeMap | None = None,
        memory: LearnerMemoryManager | None = None,
    ) -> None:
        self.store = store
        self.llm = llm
        self.knowledge_map = knowledge_map or get_default_knowledge_map()
        self.english_knowledge_map = english_knowledge_map or get_default_english_knowledge_map()
        self.memory = memory or LearnerMemoryManager(store, llm=llm)

    def generate_plan(
        self,
        student_id: str,
        *,
        horizon_days: int = 7,
        daily_minutes: int = 25,
        grade: str = "小学三年级",
        semester: str = "上册",
        subject: str = "数学",
        weak_threshold: float = 0.85,
        auto_save: bool = True,
        now: datetime | None = None,
    ) -> StudyPlan:
        """为指定学生生成结构化阶段学习方案（支持数学与英语，严格遵循前置拓扑顺序 + 错因配比）。"""
        if "英语" in (subject or "") or "english" in (subject or "").lower():
            return self._generate_english_plan(
                student_id=student_id,
                horizon_days=horizon_days,
                daily_minutes=daily_minutes,
                grade=grade,
                semester=semester,
                weak_threshold=weak_threshold,
                auto_save=auto_save,
                now=now,
            )
        days = max(1, min(30, int(horizon_days)))
        minutes = max(10, min(120, int(daily_minutes)))

        # 1) 汇总三大档案数据源（按学科过滤，避免数学方案混入英语 en_* 知识点）
        mastery_list = [m for m in self.store.get_student_mastery(student_id) if not m.knowledge_key.startswith("en_")]
        mastery_by_key: dict[str, StudentMastery] = {m.knowledge_key: m for m in mastery_list}
        due_mistakes = [
            mk for mk in self.store.get_due_mistakes(student_id, as_of=now, limit=30)
            if not mk.knowledge_key.startswith("en_")
        ]
        recent_reports = [
            r for r in self.store.list_grading_reports(student_id, limit=10)
            if "英语" not in r.subject and "english" not in r.subject.lower()
        ][:5]

        mistake_dist: Counter[str] = Counter()
        for rep in recent_reports:
            for k, v in rep.mistake_type_distribution.items():
                mistake_dist[k] += int(v)
        if not mistake_dist:
            for mk in due_mistakes:
                mistake_dist[mk.mistake_type.value] += 1

        # 2) 确定薄弱知识点并按「先补前置 → 再攻当前」做拓扑排序
        allowed_keys = self.knowledge_map.get_grade_allowed_keys(grade, semester)
        allowed_set = set(allowed_keys)

        raw_weak: list[str] = [m.knowledge_key for m in mastery_list if m.mastery_score < weak_threshold]
        for mk in due_mistakes:
            if mk.knowledge_key and mk.knowledge_key not in raw_weak and mk.knowledge_key in self.knowledge_map.topics:
                raw_weak.append(mk.knowledge_key)

        is_cold_start = not raw_weak and not mastery_list
        if is_cold_start:
            # 新学生冷启动：取当前学段核心 3 个知识点并按拓扑排序
            candidate_keys = allowed_keys[-3:] if len(allowed_keys) >= 3 else list(allowed_keys)
        else:
            if not raw_weak:
                # 所有已测知识点都 >= 0.85：挑选掌握度相对靠后的 2 个做拔高巩固
                raw_weak = [m.knowledge_key for m in mastery_list[:2]]
            # 补入薄弱点在当前学段内且尚未熟练（未知或 < weak_threshold）的直接前置基础
            candidate_keys = list(dict.fromkeys(raw_weak))
            for wk in list(raw_weak):
                for prereq in self.knowledge_map.get_prerequisites(wk):
                    if prereq not in allowed_set:
                        continue
                    pm = mastery_by_key.get(prereq)
                    if pm is None or pm.mastery_score < weak_threshold:
                        if prereq not in candidate_keys:
                            candidate_keys.append(prereq)

        priority_order = self.knowledge_map.topological_weakness_order(candidate_keys)

        # 3) 识别主导错因画像（决定每日任务配比）
        dominant_profile = self._classify_mistake_profile(mistake_dist)

        # 按知识点归类到期错题，方便排进对应日期
        mistakes_by_topic: dict[str, list[MistakeRecord]] = {}
        for mk in due_mistakes:
            mistakes_by_topic.setdefault(mk.knowledge_key, []).append(mk)

        # 4) 生成 Day 1..N 每日计划（前 N-1 天按拓扑顺序补弱，最后 1 天做阶段复测与拔高）
        daily_schedule: list[DailyTask] = []
        core_days = max(1, days - 1) if days >= 2 else 1

        for day_idx in range(1, days + 1):
            if days >= 2 and day_idx == days:
                # 收官日：阶段小卷验收 + 思维拓展拔高
                focus_key = priority_order[-1] if priority_order else (allowed_keys[-1] if allowed_keys else "综合")
                focus_title = self._topic_title(focus_key)
                ext_targets = self.knowledge_map.get_extensions(focus_key)
                ext_hint = f"（结合拓展方向：{self._topic_title(ext_targets[0])}）" if ext_targets else ""
                daily_schedule.append(
                    DailyTask(
                        day_index=day_idx,
                        focus_knowledge_key=focus_key,
                        estimated_minutes=minutes,
                        tasks=[
                            f"【错题清零抽查 · {max(5, minutes // 4)}分钟】重抽本周错题本里的 2 道高频错题，不看提示独立完成。",
                            f"【阶段微测验收 · {max(10, minutes // 2)}分钟】完成 4~6 题「{focus_title}」及前置知识点混合过关卷，走自动改卷更新掌握度。",
                            f"【思维拔高挑战 · {max(5, minutes - max(5, minutes // 4) - max(10, minutes // 2))}分钟】完成 1 道生活应用/说理拓展题{ext_hint}。",
                        ],
                        goal_check=f"阶段复测得分率 >= 85%，本周到期错题全部通过变式题验证进入 MASTERED！",
                    )
                )
                continue

            # 按拓扑顺序分配前 N-1 天：保证前置知识点严格排在靠前天数
            topic_idx = min(len(priority_order) - 1, ((day_idx - 1) * len(priority_order)) // core_days)
            focus_key = priority_order[topic_idx]
            focus_title = self._topic_title(focus_key)
            topic_mistakes = mistakes_by_topic.get(focus_key, [])
            is_prereq_day = focus_key not in raw_weak and not is_cold_start

            tasks, goal_check = self._build_daily_tasks(
                focus_key=focus_key,
                focus_title=focus_title,
                minutes=minutes,
                profile=dominant_profile,
                topic_mistakes=topic_mistakes,
                is_prereq_day=is_prereq_day,
                is_cold_start=is_cold_start,
            )
            daily_schedule.append(
                DailyTask(
                    day_index=day_idx,
                    focus_knowledge_key=focus_key,
                    estimated_minutes=minutes,
                    tasks=tasks,
                    goal_check=goal_check,
                )
            )

        # 5) 汇总学情诊断与家长 3 分钟抽查话术
        diagnosis = self._build_diagnosis_summary(
            student_id=student_id,
            horizon_days=days,
            daily_minutes=minutes,
            priority_order=priority_order,
            mastery_by_key=mastery_by_key,
            due_mistakes=due_mistakes,
            mistake_dist=mistake_dist,
            dominant_profile=dominant_profile,
            is_cold_start=is_cold_start,
        )
        parent_guidance = self._build_parent_guidance(
            priority_order=priority_order,
            dominant_profile=dominant_profile,
            due_mistakes=due_mistakes,
        )

        # 融合 L2 长期学习画像（兴趣类比 + 活跃易错习惯专项自查）
        mem_hints = self.memory.get_personalization_hints(student_id)
        if mem_hints.get("interests"):
            interest_str = "、".join(mem_hints["interests"][:3])
            diagnosis += f"（已结合孩子的兴趣画像「{interest_str}」优先设计生活类比与激励方式）"
            parent_guidance.append(
                f"【兴趣激励加分】孩子对「{interest_str}」兴趣浓厚，在家讲例题或打卡奖励时可多用相关小故事类比，更容易主动投入！"
            )
        if mem_hints.get("pre_submit_checklist"):
            top_chk = mem_hints["pre_submit_checklist"][0]
            parent_guidance.append(f"【L2 长期画像重点盯防】{top_chk}。")

        # 若配置了 LLM，可用 FAST 档做一句话润色（保持结构与拓扑顺序 100% 不变）
        if self.llm is not None:
            try:
                resp = self.llm.complete(
                    [
                        {
                            "role": "system",
                            "content": f"你是温暖专业的{grade}数学学习规划师。请把下面学情诊断润色为 2~3 句简洁鼓励、直击重点的话，不改变任何知识点顺序与数字。",
                        },
                        {"role": "user", "content": diagnosis},
                    ],
                    tier=ModelTier.FAST,
                    temperature=0.2,
                    max_tokens=300,
                )
                if resp.content.strip():
                    diagnosis = resp.content.strip()
            except Exception:
                pass

        plan = StudyPlan(
            plan_id=f"plan_{uuid.uuid4().hex[:10]}",
            student_id=student_id,
            horizon_days=days,
            diagnosis_summary=diagnosis,
            priority_knowledge_order=priority_order,
            daily_schedule=daily_schedule,
            parent_guidance=parent_guidance,
        )

        if auto_save:
            self.store.save_study_plan(plan, now=now)

        return plan

    def _topic_title(self, key: str) -> str:
        meta = self.knowledge_map.get_topic(key)
        return meta.title if meta else key

    @staticmethod
    def _classify_mistake_profile(mistake_dist: Counter[str]) -> str:
        if not mistake_dist:
            return "balanced"
        concept_cnt = (
            mistake_dist.get(K12MistakeType.CONCEPT_GAP.value, 0)
            + mistake_dist.get(K12MistakeType.PREREQUISITE_WEAK.value, 0)
        )
        careless_cnt = (
            mistake_dist.get(K12MistakeType.CARELESS_CALCULATION.value, 0)
            + mistake_dist.get(K12MistakeType.FORMAT_INCOMPLETE.value, 0)
        )
        strategy_cnt = (
            mistake_dist.get(K12MistakeType.STRATEGY_STUCK.value, 0)
            + mistake_dist.get(K12MistakeType.MISREAD_CONDITION.value, 0)
        )
        top = max(concept_cnt, careless_cnt, strategy_cnt)
        if top == 0:
            return "balanced"
        if concept_cnt >= careless_cnt and concept_cnt >= strategy_cnt:
            return "concept_heavy"
        if careless_cnt >= strategy_cnt:
            return "careless_format_heavy"
        return "strategy_misread_heavy"

    @staticmethod
    def _build_daily_tasks(
        *,
        focus_key: str,
        focus_title: str,
        minutes: int,
        profile: str,
        topic_mistakes: list[MistakeRecord],
        is_prereq_day: bool,
        is_cold_start: bool,
    ) -> tuple[list[str], str]:
        m1 = max(5, round(minutes * 0.4))
        m2 = max(5, round(minutes * 0.35))
        m3 = max(5, minutes - m1 - m2)

        mistake_slot = (
            f"重做错题本中「{focus_title}」到期错题 {min(2, len(topic_mistakes))} 道 + 提炼避坑口诀并过 1 道变式题"
            if topic_mistakes
            else f"完成 2 道「{focus_title}」典型例题变式巩固"
        )

        if is_cold_start:
            return (
                [
                    f"【课本微课 · {m1}分钟】学习「{focus_title}」5 步互动微课，圈出核心定义与生活图示。",
                    f"【摸底随堂测 · {m2}分钟】独立完成 3 道随堂过关微测，建立初始掌握度画像。",
                    f"【口诀复述 · {m3}分钟】合上课本，用 1 句话把今天最容易错的地方讲给家长听。",
                ],
                f"完成「{focus_title}」摸底微测，答对至少 2/3 并能口述核心规则。",
            )

        prefix_tag = "前置补基" if is_prereq_day else "核心攻坚"
        if profile == "concept_heavy":
            return (
                [
                    f"【{prefix_tag}讲义与图示 · {m1}分钟】精读「{focus_title}」概念卡与课本例题，用画图/实物讲明白“为什么这样算”。",
                    f"【错题消错与例题仿写 · {m2}分钟】{mistake_slot}。",
                    f"【过关小测 · {m3}分钟】完成 2 道基础过关题，全对才算解锁下一关。",
                ],
                f"能脱离答案自己讲透「{focus_title}」核心原理，且 2 道变式/过关题全对。",
            )

        if profile == "careless_format_heavy":
            return (
                [
                    f"【限时基础验算 · {m1}分钟】围绕「{focus_title}」完成 6 道基础计算/填空题，草稿纸对齐书写并用逆运算验算。",
                    f"【三查清单纠错 · {m2}分钟】{mistake_slot}；每题交卷前必须核对「约分 + 单位 + 答句」。",
                    f"【避坑打卡 · {m3}分钟】朗读 2 遍个人避坑口诀，记录今日“零粗心”战绩。",
                ],
                f"6 道基础题零粗心失误、零规范扣分（约分/单位/答句全齐）。",
            )

        if profile == "strategy_misread_heavy":
            return (
                [
                    f"【圈词画图读题 · {m1}分钟】围绕「{focus_title}」练习 2 道应用题：先圈已知条件与单位，再画线段图/示意图。",
                    f"【脚手架消错 · {m2}分钟】{mistake_slot}（卡壳时只看 Level 1/2 提示，不直接看答案）。",
                    f"【思路复盘 · {m3}分钟】用“先求……再求……”两句话复述解题路线。",
                ],
                f"能独立画出题目条件示意图并正确列出第一步算式。",
            )

        return (
            [
                f"【{prefix_tag}微课回顾 · {m1}分钟】快速过一遍「{focus_title}」课本要点与易错对比。",
                f"【靶向消错练习 · {m2}分钟】{mistake_slot}。",
                f"【巩固微测 · {m3}分钟】完成 2~3 道随堂巩固题，检查书写规范。",
            ],
            f"「{focus_title}」随堂巩固正确率 >= 85%，错题状态推进一级。",
        )

    def _build_diagnosis_summary(
        self,
        *,
        student_id: str,
        horizon_days: int,
        daily_minutes: int,
        priority_order: list[str],
        mastery_by_key: dict[str, StudentMastery],
        due_mistakes: list[MistakeRecord],
        mistake_dist: Counter[str],
        dominant_profile: str,
        is_cold_start: bool,
    ) -> str:
        if is_cold_start:
            return (
                f"学生 `{student_id}` 暂无历史作答档案，已按当前年级大纲生成 {horizon_days} 天启航摸底方案"
                f"（每日 {daily_minutes} 分钟），先测再补、快速建立个性化掌握度画像。"
            )

        profile_desc = {
            "concept_heavy": "当前以**概念/前置原理薄弱**为主，本方案重点加配“课本图示讲义 + 错题重做 + 原理复述”",
            "careless_format_heavy": "当前以**计算粗心与书写规范扣分**为主，本方案重点加配“限时基础验算 + 约分/单位/答句三查清单”",
            "strategy_misread_heavy": "当前以**审题漏条件与思路卡壳**为主，本方案重点加配“圈画关键词 + 画图建模 + 三阶脚手架引导”",
            "balanced": "当前各维度较为均衡，本方案采用“前置夯实 + 错题消错 + 随堂过关”稳步提分节奏",
        }[dominant_profile]

        ordered_titles = " → ".join(self._topic_title(k) for k in priority_order)
        top_mistakes = "、".join(
            f"{_MISTAKE_CN.get(k, k)}({v}次)" for k, v in mistake_dist.most_common(2)
        )
        mistake_part = f"近期高频错因：{top_mistakes}；" if top_mistakes else ""
        return (
            f"结合学生 `{student_id}` 的掌握度档案与 **{len(due_mistakes)} 道到期错题**，{mistake_part}"
            f"{profile_desc}。严格按知识图谱前置依赖，未来 {horizon_days} 天（每日 {daily_minutes} 分钟）"
            f"按 **{ordered_titles}** 顺序逐个击破！"
        )

    def _build_parent_guidance(
        self,
        *,
        priority_order: list[str],
        dominant_profile: str,
        due_mistakes: list[MistakeRecord],
    ) -> list[str]:
        first_title = self._topic_title(priority_order[0]) if priority_order else "当天知识点"
        scripts = [
            f"【第 1 分钟 · 角色互换】让孩子当小老师：“宝贝，你今天复习了「{first_title}」，能给我讲讲最容易踩的那个坑是什么吗？”（能讲出来说明真懂了！）",
        ]
        if dominant_profile == "careless_format_heavy":
            scripts.append(
                "【第 2 分钟 · 三查口令】批改或检查作业前只问一句：“交卷前咱们过一遍三查——约分了吗？单位写了吗？‘答’字完整了吗？”（把检查权交还给孩子）"
            )
        elif dominant_profile == "concept_heavy":
            scripts.append(
                "【第 2 分钟 · 画图验证】遇到孩子卡壳不直接报答案，而是问：“咱们拿草稿纸画个小饼或线段图看看，这一份到底代表多少？”"
            )
        else:
            scripts.append(
                "【第 2 分钟 · 圈词复述】让孩子指着题干念出最关键的两个条件，问一句：“题目最后问的是什么单位？”"
            )

        if due_mistakes:
            sample_mk = due_mistakes[0]
            note_hint = f"（避坑口诀：{sample_mk.pitfall_note}）" if sample_mk.pitfall_note else ""
            scripts.append(
                f"【第 3 分钟 · 肯定具体进步】抽查 1 道错题本变式题{note_hint}，不管快慢先夸具体细节：“今天草稿写得很整齐/记得约分了，比上次稳多啦！”"
            )
        else:
            scripts.append(
                "【第 3 分钟 · 正向收尾】完成当日验收后及时给一个具体表扬：“今天专注完成了 25 分钟计划，节奏特别棒！”"
            )
        return scripts

    def _generate_english_plan(
        self,
        *,
        student_id: str,
        horizon_days: int = 7,
        daily_minutes: int = 25,
        grade: str = "小学三年级",
        semester: str = "上册",
        weak_threshold: float = 0.85,
        auto_save: bool = True,
        now: datetime | None = None,
    ) -> StudyPlan:
        """生成小学英语（PEP）专属 7/14 天学习方案：5 分钟到期单词听写 + 10 分钟课文点读跟读 + 10 分钟专项微测。"""
        days = max(1, min(30, int(horizon_days)))
        minutes = max(10, min(120, int(daily_minutes)))
        ekm = self.english_knowledge_map

        mastery_list = [m for m in self.store.get_student_mastery(student_id) if m.knowledge_key.startswith("en_")]
        mastery_by_key = {m.knowledge_key: m for m in mastery_list}
        due_mistakes = [
            mk for mk in self.store.get_due_mistakes(student_id, as_of=now, limit=30)
            if mk.knowledge_key.startswith("en_")
        ]
        due_vocab = self.store.get_due_vocab(student_id, as_of=now, limit=20)
        allowed_keys = ekm.get_grade_allowed_keys(grade, semester)
        allowed_set = set(allowed_keys)

        raw_weak = [m.knowledge_key for m in mastery_list if m.mastery_score < weak_threshold]
        for mk in due_mistakes:
            if mk.knowledge_key not in raw_weak and mk.knowledge_key in ekm.topics:
                raw_weak.append(mk.knowledge_key)

        is_cold_start = not raw_weak and not mastery_list
        if is_cold_start:
            candidate_keys = allowed_keys[:3] if len(allowed_keys) >= 3 else list(allowed_keys)
        else:
            if not raw_weak:
                raw_weak = [m.knowledge_key for m in mastery_list[:2]]
            candidate_keys = list(dict.fromkeys(raw_weak))
            for wk in list(raw_weak):
                for prereq in ekm.get_prerequisites(wk):
                    if prereq not in allowed_set:
                        continue
                    pm = mastery_by_key.get(prereq)
                    if pm is None or pm.mastery_score < weak_threshold:
                        if prereq not in candidate_keys:
                            candidate_keys.append(prereq)

        priority_order = ekm.topological_weakness_order(candidate_keys)

        def _en_title(k: str) -> str:
            t = ekm.get_topic(k)
            return t.title if t else k

        m_vocab = max(5, round(minutes * 0.25))
        m_read = max(5, round(minutes * 0.40))
        m_quiz = max(5, minutes - m_vocab - m_read)
        due_word_preview = "、".join(w["word"] for w in due_vocab[:5]) if due_vocab else "本单元核心词 5 个"

        daily_schedule: list[DailyTask] = []
        core_days = max(1, days - 1) if days >= 2 else 1
        for day_idx in range(1, days + 1):
            if days >= 2 and day_idx == days:
                focus_key = priority_order[-1] if priority_order else (allowed_keys[0] if allowed_keys else "en_01_greetings_intro")
                focus_title = _en_title(focus_key)
                daily_schedule.append(
                    DailyTask(
                        day_index=day_idx,
                        focus_knowledge_key=focus_key,
                        estimated_minutes=minutes,
                        tasks=[
                            f"【听写总复习 · {m_vocab}分钟】复听本周到期单词（{due_word_preview}），全对即进入下一艾宾浩斯阶段。",
                            f"【单元综合听力+读写测 · {m_read + m_quiz}分钟】完成 1 套 PEP「{focus_title}」含听力+听写+连词成句综合小卷，自动改卷更新掌握度。",
                        ],
                        goal_check="本周听写正确率 >= 90%，综合验收卷得分率 >= 85%！",
                    )
                )
                continue

            topic_idx = min(len(priority_order) - 1, ((day_idx - 1) * len(priority_order)) // core_days)
            focus_key = priority_order[topic_idx]
            focus_title = _en_title(focus_key)
            daily_schedule.append(
                DailyTask(
                    day_index=day_idx,
                    focus_knowledge_key=focus_key,
                    estimated_minutes=minutes,
                    tasks=[
                        f"【到期单词听写 · {m_vocab}分钟】点播音频听写今日到期词汇（{due_word_preview}），拼错词立刻切换 0.75x 慢速跟读两遍。",
                        f"【PEP 课文点读与分角色跟读 · {m_read}分钟】学习「{focus_title}」5 步微课：先整段听原声，再开启“隐藏一个角色”给课本配音！",
                        f"【语法/听力微测 · {m_quiz}分钟】完成 2~3 道「{focus_title}」听力选择或连词成句题，交卷前检查首字母大写、专有名词大写与句尾标点。",
                    ],
                    goal_check=f"能流利跟读「{focus_title}」核心对话，听写与微测正确率 >= 85%。",
                )
            )

        ordered_names = " → ".join(_en_title(k) for k in priority_order)
        diagnosis = (
            f"为学生 `{student_id}` 定制了 {days} 天（每日 {minutes} 分钟）PEP 小学英语听说读写方案："
            f"当前有 **{len(due_vocab)} 个到期复习词**、**{len(due_mistakes)} 道英语错题**。"
            f"按英语知识图谱前置依赖，将依次攻克 **{ordered_names}**！"
        )
        parent_guidance = [
            f"【第 1 分钟 · 手机一键播音抽查】家长无需自己念英文！直接打开网页/手机端点击「单词听写本」播放音频，让孩子听原声默写 3 个词（{due_word_preview}）。",
            "【第 2 分钟 · 角色配音互动】打开今日 PEP 课文对话，点击“隐藏一个角色”，家长点播一句、孩子脱口接下一句，把英语变成亲子小游戏！",
            "【第 3 分钟 · 三查口令收尾】检查连词成句或写话时只问一句：“句首大写了吗？人名和 I 大写了吗？句尾标点加上了吗？”",
        ]
        mem_hints = self.memory.get_personalization_hints(student_id)
        if mem_hints.get("interests"):
            interest_str = "、".join(mem_hints["interests"][:3])
            diagnosis += f"（已结合孩子兴趣偏好「{interest_str}」推荐趣味伴读与对话话题）"
            parent_guidance.append(
                f"【兴趣延展】可用「{interest_str}」主题开启英语定制分级伴读或情景对话，让孩子在熟悉话题里轻松复现本周生词！"
            )

        plan = StudyPlan(
            plan_id=f"en_plan_{uuid.uuid4().hex[:10]}",
            student_id=student_id,
            horizon_days=days,
            diagnosis_summary=diagnosis,
            priority_knowledge_order=priority_order,
            daily_schedule=daily_schedule,
            parent_guidance=parent_guidance,
        )
        if auto_save:
            self.store.save_study_plan(plan, now=now)
        return plan
