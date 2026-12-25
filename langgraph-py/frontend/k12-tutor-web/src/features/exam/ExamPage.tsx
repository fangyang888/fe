import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Loader2,
  MapPin,
  PencilLine,
  Printer,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Star,
  Trophy,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { generateExam, gradeExam } from "@/shared/api/exam";
import { buildPaperFromMistakes } from "@/shared/api/mistakes";
import type {
  ExamGradingReport,
  ExamPaper,
  GenerateExamResponse,
} from "@/shared/api/types";
import {
  type ExamPresetAction,
  getSubjectConfig,
} from "@/shared/config/subjects";
import { useSystemInfo } from "@/shared/hooks/useSystemInfo";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import { ExamPrintDialog } from "./ExamPrintDialog";
import { ExemplarBankPanel } from "./ExemplarBankPanel";
import { GradingReportView } from "./GradingReportView";
import { PhotoGradePanel } from "./PhotoGradePanel";
import { QuestionCard } from "./QuestionCard";

const REGION_OPTIONS = [
  "全国通用",
  "北京海淀",
  "北京",
  "上海",
  "广东广州",
  "广东深圳",
  "广东",
  "湖北武汉",
  "浙江杭州",
  "江苏",
  "四川成都",
  "河南",
  "福建福州",
] as const;

const TRACK_LABELS: Record<string, string> = {
  school_sync: "校内同步",
  olympiad_math: "🏆 奥数培优",
  olympiad_english: "🏆 竞赛英语·KET",
};

function formatGenEngine(data: GenerateExamResponse | null): string {
  if (!data) return "";
  if (data.generation_source === "mistakes_bookmark") {
    return "⭐ 收藏错题原题直出 · ¥0";
  }
  if (data.generation_provider === "gemini") {
    return `Google Gemini${data.generation_model ? ` (${data.generation_model})` : ""}`;
  }
  if (data.generation_source === "llm" && data.generation_provider) {
    return `兜底 ${data.generation_provider}${data.generation_model ? ` (${data.generation_model})` : ""}`;
  }
  return "离线确定性引擎 · ¥0";
}

export function ExamPage() {
  const { subject, studentId, grade, semester } = useProfileStore();
  const { data: info } = useSystemInfo();
  const queryClient = useQueryClient();
  const cfg = getSubjectConfig(subject);
  const ttsLive = Boolean(info?.tts_live);
  const favCount = info?.favorite_mistake_count ?? 0;

  const [examData, setExamData] = useState<GenerateExamResponse | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [report, setReport] = useState<ExamGradingReport | null>(null);
  const [reportPaper, setReportPaper] = useState<ExamPaper | null>(null);
  const [generating, setGenerating] = useState(false);
  const [genElapsedSec, setGenElapsedSec] = useState(0);
  const [grading, setGrading] = useState(false);

  useEffect(() => {
    if (!generating) {
      setGenElapsedSec(0);
      return;
    }
    const timer = window.setInterval(() => {
      setGenElapsedSec((s) => s + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [generating]);
  const [entryMode, setEntryMode] = useState<"online" | "photo" | "exemplars">("online");
  const [printOpen, setPrintOpen] = useState(false);
  const exemplarCount = info?.exemplar_stats?.total_exemplars ?? 0;

  // 赛道与地区偏好（对所有快捷预设与自定义组卷生效）
  const [selectedTrack, setSelectedTrack] = useState<string>("school_sync");
  const [selectedRegion, setSelectedRegion] = useState<string>("全国通用");
  const effectiveTrack =
    subject === "英语"
      ? selectedTrack === "olympiad_english"
        ? "olympiad_english"
        : "school_sync"
      : selectedTrack === "olympiad_math"
        ? "olympiad_math"
        : "school_sync";

  // 自定义出卷选项
  const [showCustom, setShowCustom] = useState(false);
  const [customMode, setCustomMode] = useState<string>("unit_exam");
  const [customCount, setCustomCount] = useState<number>(8);
  const [customDifficulty, setCustomDifficulty] = useState<"easy" | "standard" | "challenge">("standard");
  const [focusFavorites, setFocusFavorites] = useState<boolean>(false);

  const reportRef = useRef<HTMLDivElement | null>(null);

  const applyGeneratedPaper = (data: GenerateExamResponse) => {
    setExamData(data);
    setReport(null);
    setReportPaper(null);
    const emptyAnswers: Record<string, string> = {};
    for (const q of data.paper.questions) {
      emptyAnswers[q.question_id] = "";
    }
    setAnswers(emptyAnswers);
  };

  const handleGenerate = async (action: ExamPresetAction) => {
    setGenerating(true);
    try {
      const data = await generateExam({
        subject,
        student_id: studentId,
        grade,
        semester,
        preset: action.preset,
        mode: action.mode,
        num_questions: action.numQuestions,
        region: selectedRegion,
        track: effectiveTrack,
        // 音频改为做题点击播放时按需合成（复用 L1/L2 缓存），避免出卷阶段串行等待云端 TTS
        synthesize_audio: false,
      });
      applyGeneratedPaper(data);
      toast.success(`已生成考卷：${data.paper.title}`);
    } catch (err) {
      toast.error(`出卷失败：${(err as Error).message}`);
    } finally {
      setGenerating(false);
    }
  };

  const handleCustomGenerate = async () => {
    setGenerating(true);
    try {
      const modeToSend =
        subject === "英语" &&
        !["unit_exam", "vocab_dictation", "listening_quiz", "mistake_variant"].includes(customMode)
          ? "unit_exam"
          : customMode;
      const data = await generateExam({
        subject,
        student_id: studentId,
        grade,
        semester,
        mode: modeToSend,
        difficulty: customDifficulty,
        num_questions: customCount,
        focus_favorites: subject === "数学" ? focusFavorites : false,
        region: selectedRegion,
        track: effectiveTrack,
        // 音频改为做题点击播放时按需合成（复用 L1/L2 缓存），避免出卷阶段串行等待云端 TTS
        synthesize_audio: false,
      });
      applyGeneratedPaper(data);
      toast.success(`已按自定义配置生成考卷：${data.paper.title}`);
    } catch (err) {
      toast.error(`自定义出卷失败：${(err as Error).message}`);
    } finally {
      setGenerating(false);
    }
  };

  const handleLoadBookmarkedPaper = async (mode: "original" | "variant") => {
    setGenerating(true);
    try {
      const data = await buildPaperFromMistakes({
        student_id: studentId,
        mode,
        favorites_only: true,
        subject,
        grade,
        semester,
      });
      applyGeneratedPaper(data);
      toast.success(
        mode === "original"
          ? `已加载收藏错题重做卷（${data.paper.questions.length} 题），可直接打印或在线重做！`
          : `已按收藏错题考点生成变式巩固卷（${data.paper.questions.length} 题）！`
      );
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setGenerating(false);
    }
  };

  const handleFillSample = () => {
    if (!examData?.sample_answers) return;
    setAnswers((prev) => ({ ...prev, ...examData.sample_answers }));
    toast.info("已填入典型学生作答样例，可直接提交体验批改与错题入库！");
  };

  const handleSubmitGrade = async () => {
    if (!examData?.paper) return;
    setGrading(true);
    try {
      const res = await gradeExam({
        student_id: studentId,
        paper: examData.paper,
        student_answers: answers,
        auto_save: true,
      });
      setReport(res.report);
      setReportPaper(examData.paper);
      queryClient.invalidateQueries({ queryKey: ["system-info"] });
      queryClient.invalidateQueries({ queryKey: ["mistakes"] });
      toast.success(
        `批改完成！实得 ${res.report.total_score}/${res.report.max_score} 分，自动入错题本 ${res.report.auto_recorded_mistakes} 题`
      );
      setTimeout(() => {
        reportRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 100);
    } catch (err) {
      toast.error(`批改失败：${(err as Error).message}`);
    } finally {
      setGrading(false);
    }
  };

  const audits = (examData?.verification_audit || []).filter((a) => a.verify_expr);
  const correctedCount = audits.filter((a) => a.status === "auto_corrected").length;
  const hasSamples = Boolean(
    examData?.sample_answers && Object.keys(examData.sample_answers).length > 0
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant={entryMode === "online" ? "default" : "outline"}
            onClick={() => setEntryMode("online")}
          >
            📝 出考卷 · 打印 / 在线作答
          </Button>
          <Button
            size="sm"
            variant={entryMode === "photo" ? "amber" : "outline"}
            onClick={() => setEntryMode("photo")}
          >
            📸 拍照批改纸质考卷 / 作业
          </Button>
          <Button
            size="sm"
            variant={entryMode === "exemplars" ? "teal" : "outline"}
            onClick={() => setEntryMode("exemplars")}
          >
            📚 真题母题库{exemplarCount > 0 ? ` (${exemplarCount})` : ""}
          </Button>
        </div>

        {info?.exam_llm_mode && (
          <Badge variant="secondary" className="text-[11px] font-semibold">
            <Sparkles className="h-3 w-3 mr-1 text-blue-600" />
            改题/出卷通道：{info.exam_llm_mode}
          </Badge>
        )}
      </div>

      {entryMode === "exemplars" ? (
        <ExemplarBankPanel
          defaultSubject={subject}
          defaultGrade={grade}
          defaultSemester={semester}
        />
      ) : entryMode === "photo" ? (
        <PhotoGradePanel
          studentId={studentId}
          subject={subject}
          grade={grade}
          semester={semester}
          currentPaper={examData?.paper ?? null}
          onGraded={(rep, gradedPaper) => {
            setReport(rep);
            setReportPaper(gradedPaper ?? examData?.paper ?? null);
            queryClient.invalidateQueries({ queryKey: ["system-info"] });
            queryClient.invalidateQueries({ queryKey: ["mistakes"] });
            setTimeout(() => {
              reportRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
            }, 100);
          }}
        />
      ) : (
        <Card>
          <CardHeader className="border-b border-slate-100 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle>📝 智能出考卷 · 可打印 A4 试卷 & 在线批改</CardTitle>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setShowCustom((v) => !v)}
                >
                  <SlidersHorizontal className="h-3.5 w-3.5" />
                  {showCustom ? "收起自定义组卷" : "自定义题量/难度"}
                </Button>
                <Button
                  size="sm"
                  variant="amber"
                  onClick={() => handleLoadBookmarkedPaper("original")}
                  disabled={generating}
                  title="把你在错题本或批改报告里 ⭐ 收藏的错题一键拼成可打印重做卷"
                >
                  <Star className="h-3.5 w-3.5 fill-current" />
                  收藏错题卷{favCount > 0 ? ` (${favCount})` : ""}
                </Button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200/80 bg-slate-50/70 px-3 py-2 text-xs">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-bold text-slate-600 inline-flex items-center gap-1">
                  <Trophy className="h-3.5 w-3.5 text-amber-600" />
                  训练赛道：
                </span>
                {(subject === "英语"
                  ? ([
                      ["school_sync", "📘 校内同步 (PEP)"],
                      ["olympiad_english", "🏆 竞赛英语 · KET"],
                    ] as const)
                  : ([
                      ["school_sync", "📘 校内同步 (人教版)"],
                      ["olympiad_math", "🏆 奥数培优 (竞赛思维)"],
                    ] as const)
                ).map(([val, lbl]) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() => setSelectedTrack(val)}
                    className={`rounded-lg px-2.5 py-1 font-semibold border cursor-pointer transition ${
                      effectiveTrack === val
                        ? val === "school_sync"
                          ? "border-blue-600 bg-blue-600 text-white"
                          : "border-amber-600 bg-amber-600 text-white"
                        : "border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    {lbl}
                  </button>
                ))}
              </div>

              <label className="flex items-center gap-1.5">
                <span className="font-bold text-slate-600 inline-flex items-center gap-1">
                  <MapPin className="h-3.5 w-3.5 text-teal-600" />
                  地区考风：
                </span>
                <select
                  value={selectedRegion}
                  onChange={(e) => setSelectedRegion(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-800"
                >
                  {REGION_OPTIONS.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </label>

              {effectiveTrack !== "school_sync" && (
                <span className="text-[11px] text-amber-700 font-medium">
                  {subject === "英语"
                    ? "已开启 KET / 竞赛英语真题母题检索与高阶语境设坑"
                    : "已开启奥数真题母题库（好未来/小学奥数）检索与竞赛思维解题"}
                </span>
              )}
            </div>

            <div className="flex flex-wrap gap-2">
              {cfg.examActions.map((act) => (
                <Button
                  key={act.id}
                  variant={act.variant}
                  size="sm"
                  onClick={() => handleGenerate(act)}
                  disabled={generating}
                >
                  {act.label}
                </Button>
              ))}
            </div>

            {showCustom && (
              <div className="rounded-xl border border-blue-100 bg-blue-50/50 p-3 space-y-2.5 text-xs">
                <div className="flex flex-wrap items-center gap-3">
                  <div className="flex items-center gap-1.5">
                    <span className="font-bold text-slate-600">考卷模式：</span>
                    {(subject === "英语"
                      ? [
                          ["unit_exam", "单元综合卷"],
                          ["vocab_dictation", "单词听写卷"],
                          ["listening_quiz", "纯听力专项"],
                        ]
                      : [
                          ["unit_exam", "单元综合卷 (100分)"],
                          ["micro_quiz", "随堂微测"],
                          ["calculation_sheet", "口算打印卡 (¥0)"],
                          ["deep_thinking", "思维拓展卷"],
                        ]
                    ).map(([val, label]) => (
                      <button
                        key={val}
                        type="button"
                        onClick={() => {
                          setCustomMode(val);
                          if (val === "calculation_sheet" && customCount < 12) setCustomCount(20);
                          if (val !== "calculation_sheet" && customCount > 12) setCustomCount(8);
                        }}
                        className={`rounded-lg px-2.5 py-1 font-semibold border cursor-pointer ${
                          customMode === val
                            ? "border-blue-600 bg-blue-600 text-white"
                            : "border-slate-200 bg-white text-slate-700"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>

                  <div className="flex items-center gap-1.5">
                    <span className="font-bold text-slate-600">题量：</span>
                    {(customMode === "calculation_sheet"
                      ? [12, 20, 24, 30]
                      : [4, 6, 8, 10, 12]
                    ).map((n) => (
                      <button
                        key={n}
                        type="button"
                        onClick={() => setCustomCount(n)}
                        className={`rounded-lg px-2 py-1 font-semibold border cursor-pointer ${
                          customCount === n
                            ? "border-teal-600 bg-teal-600 text-white"
                            : "border-slate-200 bg-white text-slate-700"
                        }`}
                      >
                        {n} 题
                      </button>
                    ))}
                  </div>

                  <div className="flex items-center gap-1.5">
                    <span className="font-bold text-slate-600">难度：</span>
                    {(
                      [
                        ["easy", "基础巩固"],
                        ["standard", "标准测验"],
                        ["challenge", "综合拔高"],
                      ] as const
                    ).map(([val, label]) => (
                      <button
                        key={val}
                        type="button"
                        onClick={() => setCustomDifficulty(val)}
                        className={`rounded-lg px-2 py-1 font-semibold border cursor-pointer ${
                          customDifficulty === val
                            ? "border-slate-800 bg-slate-800 text-white"
                            : "border-slate-200 bg-white text-slate-700"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  {subject === "数学" ? (
                    <label className="inline-flex items-center gap-1.5 text-slate-700 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={focusFavorites}
                        onChange={(e) => setFocusFavorites(e.target.checked)}
                      />
                      <span>优先针对我 ⭐ 收藏的错题考点出题</span>
                    </label>
                  ) : (
                    <span className="text-slate-500">按人教版 PEP 当前年级大纲防超纲出卷</span>
                  )}

                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => handleLoadBookmarkedPaper("variant")}
                      disabled={generating}
                    >
                      ✨ 按收藏错题出变式卷
                    </Button>
                    <Button
                      size="sm"
                      onClick={handleCustomGenerate}
                      disabled={generating}
                    >
                      {generating ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Sparkles className="h-3.5 w-3.5" />
                      )}
                      生成自定义考卷
                    </Button>
                  </div>
                </div>
              </div>
            )}
          </CardHeader>

          <CardContent className="pt-4 space-y-4">
            {audits.length > 0 && (
              <div className="flex items-center gap-2 rounded-xl border border-teal-200 bg-teal-50/80 px-3.5 py-2.5 text-xs text-teal-900">
                <ShieldCheck className="h-4 w-4 text-teal-600 shrink-0" />
                <span>
                  <strong>Python SymPy 确定性验算已质检 {audits.length} 道数值题</strong>
                  （自动约分/纠偏 {correctedCount} 题，防超纲拦截{" "}
                  {examData?.rejected_out_of_syllabus || 0} 题）
                </span>
              </div>
            )}

            {examData &&
              examData.personalized_checklist &&
              examData.personalized_checklist.length > 0 && (
                <div className="rounded-xl border border-amber-200 bg-amber-50/80 px-3.5 py-2.5 text-xs text-amber-950 space-y-1.5">
                  <div className="font-extrabold flex items-center gap-1.5 text-amber-900">
                    <span>🧠 结合你的 L2 长期画像 · 交卷前专属自查清单</span>
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-[11.5px] text-amber-900/90">
                    {examData.personalized_checklist.map((tip, i) => (
                      <li key={i}>{tip}</li>
                    ))}
                  </ul>
                </div>
              )}

            {examData &&
              (examData.blueprint_summary ||
                (examData.exemplars_used && examData.exemplars_used.length > 0) ||
                (examData.kb_references_used && examData.kb_references_used.length > 0)) && (
                <div className="rounded-xl border border-indigo-200/80 bg-indigo-50/60 px-3.5 py-2.5 text-xs text-indigo-950 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <strong>🎯 命题蓝图与参考依据：</strong>
                    {examData.blueprint_summary && <span>{examData.blueprint_summary}</span>}
                    {examData.exemplars_used && examData.exemplars_used.length > 0 && (
                      <Badge variant="default">
                        参考真题母题 {examData.exemplars_used.length} 道
                      </Badge>
                    )}
                    {examData.kb_references_used && examData.kb_references_used.length > 0 && (
                      <Badge variant="secondary">
                        教材/概念卡出处 {examData.kb_references_used.length} 条
                      </Badge>
                    )}
                  </div>
                  {examData.critic_notes && examData.critic_notes.length > 0 && (
                    <div className="text-[11px] text-indigo-800">
                      审题质检：{examData.critic_notes.join("；")}
                    </div>
                  )}
                </div>
              )}

            {generating ? (
              <div className="flex flex-col items-center justify-center gap-2.5 py-14 text-sm text-slate-500">
                <Loader2 className="h-6 w-6 animate-spin text-blue-600" />
                <div>
                  正在按当前年级大纲极速组卷并进行 SymPy 确定性验算
                  {genElapsedSec > 0 ? `（已耗时 ${genElapsedSec}s）` : "..."}
                </div>
              </div>
            ) : !examData ? (
              <div className="py-12 text-center text-sm text-slate-500 space-y-1.5">
                <div className="text-3xl">📝🖨️✨</div>
                <div>
                  点击上方按钮生成考卷、每日口算打印卡或加载 ⭐ 收藏错题卷，支持**仿真 A4 一键打印 / 存 PDF**！
                </div>
                <div className="text-xs text-slate-400">
                  打印给孩子纸上作答后，切到「📸 拍照批改」即可自动关联原卷批改并沉淀错题
                </div>
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200/80 bg-slate-50/60 px-3.5 py-2.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-extrabold text-slate-900">
                      📋 {examData.paper.title}
                    </h3>
                    <Badge variant="default">{examData.paper.grade}</Badge>
                    {examData.track && (
                      <Badge variant={examData.track === "school_sync" ? "secondary" : "amber"}>
                        {TRACK_LABELS[examData.track] || examData.track}
                      </Badge>
                    )}
                    {examData.region && examData.region !== "全国通用" && (
                      <Badge variant="teal">📍 {examData.region}</Badge>
                    )}
                    <Badge variant="secondary">
                      共 {examData.paper.questions.length} 题 · 满分{" "}
                      {Math.round(
                        examData.paper.questions.reduce((s, q) => s + q.max_score, 0) * 10
                      ) / 10}{" "}
                      分
                    </Badge>
                    <Badge
                      variant={examData.generation_provider === "gemini" ? "teal" : "secondary"}
                    >
                      {formatGenEngine(examData)}
                    </Badge>
                  </div>

                  <Button
                    type="button"
                    size="sm"
                    variant="teal"
                    onClick={() => setPrintOpen(true)}
                  >
                    <Printer className="h-4 w-4" />
                    打印考卷 / 存 PDF
                  </Button>
                </div>

                <div className="space-y-3">
                  {examData.paper.questions.map((q) => (
                    <QuestionCard
                      key={q.question_id}
                      question={q}
                      subject={examData.paper.subject}
                      value={answers[q.question_id] || ""}
                      onChange={(val) =>
                        setAnswers((prev) => ({ ...prev, [q.question_id]: val }))
                      }
                      ttsLive={ttsLive}
                    />
                  ))}
                </div>

                <div className="flex flex-wrap items-center gap-2.5 pt-2">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setPrintOpen(true)}
                  >
                    <Printer className="h-4 w-4" />
                    打印本卷 / 导出离线 HTML
                  </Button>
                  {hasSamples && (
                    <Button variant="amber" onClick={handleFillSample}>
                      <PencilLine className="h-4 w-4" />
                      一键填入典型错答样例
                    </Button>
                  )}
                  <Button onClick={handleSubmitGrade} disabled={grading}>
                    {grading ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <CheckCircle2 className="h-4 w-4" />
                    )}
                    {grading ? "智能批改中..." : "提交交卷并自动批改"}
                  </Button>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      )}

      {report && (
        <div ref={reportRef}>
          <GradingReportView report={report} paper={reportPaper ?? examData?.paper ?? null} />
        </div>
      )}

      <ExamPrintDialog
        open={printOpen}
        onOpenChange={setPrintOpen}
        paper={examData?.paper ?? null}
        commonPitfalls={examData?.common_pitfalls}
      />
    </div>
  );
}
