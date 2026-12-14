import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Loader2, PencilLine, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { generateExam, gradeExam } from "@/shared/api/exam";
import type {
  ExamGradingReport,
  GenerateExamResponse,
} from "@/shared/api/types";
import {
  type ExamPresetAction,
  getSubjectConfig,
} from "@/shared/config/subjects";
import { useSystemInfo } from "@/shared/hooks/useSystemInfo";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import { GradingReportView } from "./GradingReportView";
import { PhotoGradePanel } from "./PhotoGradePanel";
import { QuestionCard } from "./QuestionCard";

export function ExamPage() {
  const { subject, studentId, grade, semester } = useProfileStore();
  const { data: info } = useSystemInfo();
  const queryClient = useQueryClient();
  const cfg = getSubjectConfig(subject);
  const ttsLive = Boolean(info?.tts_live);

  const [examData, setExamData] = useState<GenerateExamResponse | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [report, setReport] = useState<ExamGradingReport | null>(null);
  const [generating, setGenerating] = useState(false);
  const [grading, setGrading] = useState(false);
  const [entryMode, setEntryMode] = useState<"online" | "photo">("online");
  const reportRef = useRef<HTMLDivElement | null>(null);

  const handleGenerate = async (action: ExamPresetAction) => {
    setGenerating(true);
    setReport(null);
    try {
      const data = await generateExam({
        subject,
        student_id: studentId,
        grade,
        semester,
        preset: action.preset,
        mode: action.mode,
        num_questions: action.numQuestions,
        synthesize_audio: ttsLive,
      });
      setExamData(data);
      const emptyAnswers: Record<string, string> = {};
      for (const q of data.paper.questions) {
        emptyAnswers[q.question_id] = "";
      }
      setAnswers(emptyAnswers);
      toast.success(`已生成试卷：${data.paper.title}`);
    } catch (err) {
      toast.error(`出卷失败：${(err as Error).message}`);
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
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant={entryMode === "online" ? "default" : "outline"}
          onClick={() => setEntryMode("online")}
        >
          📝 生成在线试卷作答
        </Button>
        <Button
          size="sm"
          variant={entryMode === "photo" ? "amber" : "outline"}
          onClick={() => setEntryMode("photo")}
        >
          📸 拍照批改纸质试卷 / 作业
        </Button>
      </div>

      {entryMode === "photo" ? (
        <PhotoGradePanel
          studentId={studentId}
          subject={subject}
          grade={grade}
          semester={semester}
          onGraded={(rep) => {
            setReport(rep);
            queryClient.invalidateQueries({ queryKey: ["system-info"] });
            queryClient.invalidateQueries({ queryKey: ["mistakes"] });
            setTimeout(() => {
              reportRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
            }, 100);
          }}
        />
      ) : (
      <Card>
        <CardHeader className="border-b border-slate-100">
          <CardTitle>📝 生成试卷 / 在线作答交卷</CardTitle>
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

          {generating ? (
            <div className="flex flex-col items-center justify-center gap-2.5 py-14 text-sm text-slate-500">
              <Loader2 className="h-6 w-6 animate-spin text-blue-600" />
              正在按当前年级大纲出卷并进行确定性验算...
            </div>
          ) : !examData ? (
            <div className="py-12 text-center text-sm text-slate-500 space-y-1.5">
              <div className="text-3xl">📝✨</div>
              <div>
                点击上方按钮一键加载经典演示卷，或按当前学段自动出卷开始练习！
              </div>
              <div className="text-xs text-slate-400">
                支持数学 Fraction 约分与单位校验、应用题 4 步采分、英语听力与听写批改
              </div>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-base font-extrabold text-slate-900">
                  📋 {examData.paper.title}
                </h3>
                <Badge variant="default">{examData.paper.grade}</Badge>
                <Badge variant="secondary">
                  共 {examData.paper.questions.length} 题
                </Badge>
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
          <GradingReportView report={report} />
        </div>
      )}
    </div>
  );
}
