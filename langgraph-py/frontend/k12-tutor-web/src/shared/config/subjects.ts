import type { GradeOption, SemesterOption, SubjectId } from "@/shared/api/types";

export interface ExamPresetAction {
  id: string;
  label: string;
  variant: "default" | "teal" | "outline";
  preset?: string;
  mode?: string;
  numQuestions?: number;
}

export interface QuickExpandChip {
  topicKey: string;
  label: string;
  mode: "expand" | "deep_dive";
}

export interface SubjectConfig {
  id: SubjectId;
  label: string;
  shortLabel: string;
  emoji: string;
  accentGradient: string;
  availableGrades: GradeOption[];
  showVocabTab: boolean;
  defaultExpandTopic: string;
  examActions: ExamPresetAction[];
  quickExpandChips: QuickExpandChip[];
  syllabusPlaceholder: string;
  emptyLessonHint: string;
}

export const ALL_GRADES: GradeOption[] = [
  "一年级",
  "二年级",
  "三年级",
  "四年级",
  "五年级",
  "六年级",
];

export const ALL_SEMESTERS: SemesterOption[] = ["上册", "下册"];

export const SUBJECT_REGISTRY: Record<SubjectId, SubjectConfig> = {
  数学: {
    id: "数学",
    label: "小学数学（人教版）",
    shortLabel: "小学数学",
    emoji: "📐",
    accentGradient: "from-blue-600 to-teal-600",
    availableGrades: ALL_GRADES,
    showVocabTab: false,
    defaultExpandTopic: "08_分数加减法",
    syllabusPlaceholder: "筛选单元（如：分数、周长）",
    emptyLessonHint:
      "点选左侧任意一节人教版数学课，自动生成矢量数学图解、课本高清原页、闯关微课与三阶提示。",
    examActions: [
      {
        id: "math_demo",
        label: "⚡ 加载三年级 6 题经典演示卷",
        variant: "default",
        preset: "grade3_demo",
      },
      {
        id: "math_micro",
        label: "🎲 按当前学段自动出 4 题",
        variant: "teal",
        mode: "micro_quiz",
        numQuestions: 4,
      },
      {
        id: "math_unit",
        label: "📄 自动出 6 题单元卷",
        variant: "outline",
        mode: "unit_exam",
        numQuestions: 6,
      },
      {
        id: "math_calc_sheet",
        label: "🧮 每日口算打印卡 (20题·¥0)",
        variant: "outline",
        mode: "calculation_sheet",
        numQuestions: 20,
      },
    ],
    quickExpandChips: [
      { topicKey: "08_分数加减法", label: "分数加减法", mode: "expand" },
      { topicKey: "18_平面图形与周长", label: "平面图形与周长", mode: "expand" },
      { topicKey: "07_分数的意义与大小", label: "分数的意义", mode: "expand" },
      { topicKey: "16_时间与时刻", label: "时间与时刻", mode: "expand" },
      { topicKey: "08_分数加减法", label: "🔬 深研分数加减", mode: "deep_dive" },
      { topicKey: "18_平面图形与周长", label: "🔬 深研周长反例", mode: "deep_dive" },
    ],
  },
  英语: {
    id: "英语",
    label: "小学英语 PEP",
    shortLabel: "小学英语 PEP",
    emoji: "🔤",
    accentGradient: "from-teal-600 to-blue-600",
    availableGrades: ["三年级", "四年级", "五年级", "六年级"],
    showVocabTab: true,
    defaultExpandTopic: "en_16_there_be_sentence",
    syllabusPlaceholder: "筛选单元（如：Unit 1、Hello）",
    emptyLessonHint:
      "点选左侧任意一节 PEP 英语课，自动生成核心单词点读、自然拼读拆词、多角色跟读对话与听力微测。",
    examActions: [
      {
        id: "en_demo",
        label: "⚡ 加载 PEP 三上综合演示卷",
        variant: "default",
        preset: "english_g3_demo",
      },
      {
        id: "en_vocab",
        label: "🎧 单元单词听写测",
        variant: "teal",
        mode: "vocab_dictation",
        numQuestions: 5,
      },
      {
        id: "en_listen",
        label: "🔊 纯听力专项测",
        variant: "outline",
        mode: "listening_quiz",
        numQuestions: 4,
      },
      {
        id: "en_unit",
        label: "📄 6 题单元综合卷",
        variant: "outline",
        mode: "unit_exam",
        numQuestions: 6,
      },
    ],
    quickExpandChips: [
      { topicKey: "en_16_there_be_sentence", label: "There be 句型", mode: "expand" },
      { topicKey: "en_01_greetings_intro", label: "问候与自我介绍", mode: "expand" },
      { topicKey: "en_16_there_be_sentence", label: "🔬 深研 There be", mode: "deep_dive" },
    ],
  },
};

export const SUBJECT_LIST: SubjectConfig[] = Object.values(SUBJECT_REGISTRY);

export function getSubjectConfig(subject: SubjectId): SubjectConfig {
  return SUBJECT_REGISTRY[subject] ?? SUBJECT_REGISTRY["数学"];
}

export const ROUTE_META: Record<string, { title: string; subtitle: string }> = {
  "/lessons": {
    title: "📘 课表导学与 5 步互动微课",
    subtitle: "基于人教版教材双库清洗聚合，严格按年级大纲防超纲",
  },
  "/exam": {
    title: "📝 在线交卷与确定性 + Rubric 批改",
    subtitle: "支持数学 Fraction 验算与英语听力/听写/连词成句自动批改入错题本",
  },
  "/vocab": {
    title: "🎧 英语单词艾宾浩斯听写本",
    subtitle: "听原声默写单词 → 智能拼写差异诊断 → 按 1/3/7/14 天遗忘曲线自动排期",
  },
  "/mistakes": {
    title: "🎯 错题本与三步消错闭环",
    subtitle: "隐解析重做 → 提炼避坑口诀 → 变式题验证 → 艾宾浩斯遗忘曲线排复测",
  },
  "/plan": {
    title: "📅 前置拓扑补弱学习方案",
    subtitle: "先补前置、再攻当前、最后拔高，附家长在家 3 分钟抽查话术",
  },
  "/expand": {
    title: "🔬 知识点三维拓展与四维深入研究",
    subtitle: "底层原理 · 易混对比 · 边界反例 · 翻转记忆自测卡",
  },
  "/video": {
    title: "🎬 卡通动画微课剧场",
    subtitle: "SVG 分层纸偶小老师 + 动态数学黑板 / 英语情景剧场 · 网页互动播 & 导 1080P MP4",
  },
};
