import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, BookOpen, Music, Sparkles, Star } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchEnglishMemoryKit } from "@/shared/api/lesson";
import { toggleMistakeFavorite } from "@/shared/api/mistakes";
import type {
  EnglishGrammarChant,
  ExamGradingReport,
  ExamPaper,
  QuestionGradingResult,
} from "@/shared/api/types";
import { MarkdownView } from "@/shared/components/MarkdownView";
import { useOverlayStore } from "@/shared/stores/useOverlayStore";

interface GradingReportViewProps {
  report: ExamGradingReport;
  paper?: ExamPaper | null;
}

function formatProviderBadge(provider?: string, model?: string): string {
  if (!provider || provider === "deterministic") {
    return "⚡ Python 确定性验算";
  }
  if (provider === "gemini") {
    return `Google Gemini${model ? ` (${model})` : ""}`;
  }
  return `兜底 ${provider}${model ? ` (${model})` : ""}`;
}

export function GradingReportView({ report, paper }: GradingReportViewProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const openDocDrawer = useOverlayStore((s) => s.openDocDrawer);
  const pct = (report.accuracy_rate * 100).toFixed(1);

  const [favoritedMap, setFavoritedMap] = useState<Record<string, boolean>>({});
  const [togglingId, setTogglingId] = useState<string | null>(null);

  const isEnglishReport = useMemo(() => {
    const subj = (report.subject || "").toLowerCase();
    if (subj.includes("英语") || subj.includes("english")) return true;
    return report.question_results.some((qr) =>
      qr.knowledge_keys.some((k) => k.startsWith("en_"))
    );
  }, [report.subject, report.question_results]);

  const hasMissedEnglishQuestion = useMemo(
    () =>
      isEnglishReport &&
      report.question_results.some((qr) => !qr.is_full_score),
    [isEnglishReport, report.question_results]
  );

  const memoryKitQuery = useQuery({
    queryKey: ["english-memory-kit-all"],
    queryFn: () => fetchEnglishMemoryKit(),
    enabled: hasMissedEnglishQuestion,
    staleTime: 30 * 60 * 1000,
  });

  const chantByKey = useMemo(() => {
    const map = new Map<string, EnglishGrammarChant>();
    for (const ch of memoryKitQuery.data?.grammar_chants || []) {
      if (ch.knowledge_key && !map.has(ch.knowledge_key)) {
        map.set(ch.knowledge_key, ch);
      }
    }
    return map;
  }, [memoryKitQuery.data]);

  const handleToggleFavorite = async (qr: QuestionGradingResult) => {
    const nextFav = !favoritedMap[qr.question_id];
    setTogglingId(qr.question_id);
    try {
      const srcQ = paper?.questions.find((q) => q.question_id === qr.question_id);
      const snapshot: Record<string, unknown> = {
        seq_no: qr.seq_no,
        question_type: qr.question_type,
        prompt: qr.prompt,
        max_score: qr.max_score,
        awarded_score: qr.awarded_score,
        exact_answer: srcQ?.exact_answer ?? null,
        require_simplified: srcQ?.require_simplified ?? true,
        require_unit: srcQ?.require_unit ?? null,
        rubric_steps: srcQ?.rubric_steps ?? [],
        reference_solution: srcQ?.reference_solution || qr.rewrite_demo || "",
        audio_script: srcQ?.audio_script ?? null,
        audio_voice: srcQ?.audio_voice ?? "teacher_bilingual",
        audio_rate: srcQ?.audio_rate ?? 1.0,
        audio_repeat: srcQ?.audio_repeat ?? 2,
        accepted_answers: srcQ?.accepted_answers ?? [],
        visual_diagram: srcQ?.visual_diagram ?? {},
        knowledge_keys: qr.knowledge_keys,
        mistake_types: qr.mistake_types,
        kid_friendly_feedback: qr.kid_friendly_feedback,
        rewrite_demo: qr.rewrite_demo || "",
        evidence_doc_ids: qr.evidence_doc_ids,
        evidence_paths: qr.evidence_paths,
        subject: report.subject,
        grade: report.grade,
      };
      await toggleMistakeFavorite({
        student_id: report.student_id,
        paper_id: report.paper_id,
        question_id: qr.question_id,
        is_favorite: nextFav,
        knowledge_key: qr.knowledge_keys[0] || "综合",
        mistake_type: qr.mistake_types[0] || "concept_gap",
        student_answer: qr.student_answer,
        question_snapshot: snapshot,
      });
      setFavoritedMap((prev) => ({ ...prev, [qr.question_id]: nextFav }));
      queryClient.invalidateQueries({ queryKey: ["mistakes"] });
      queryClient.invalidateQueries({ queryKey: ["system-info"] });
      toast.success(
        nextFav
          ? `已收藏第 ${qr.seq_no} 题到错题打印夹，可在「错题本」一键打印收藏卷！`
          : `已取消收藏第 ${qr.seq_no} 题`
      );
    } catch (err) {
      toast.error(`操作收藏失败：${(err as Error).message}`);
    } finally {
      setTogglingId(null);
    }
  };

  return (
    <Card className="border-blue-200/90">
      <CardHeader className="border-b border-slate-100">
        <div className="flex flex-wrap items-center gap-2">
          <CardTitle className="text-base">📊 整卷批改与学情诊断报告</CardTitle>
          <Badge variant={report.grading_provider === "gemini" ? "teal" : "secondary"}>
            <Sparkles className="h-3 w-3 mr-1" />
            {formatProviderBadge(report.grading_provider, report.grading_model)}
          </Badge>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => navigate("/mistakes")}
          >
            🎯 去错题本 / 打印收藏卷 <ArrowRight className="h-3.5 w-3.5" />
          </Button>
          <Button variant="outline" size="sm" onClick={() => navigate("/plan")}>
            📅 生成 7 天补弱方案 <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </div>
      </CardHeader>

      <CardContent className="pt-4 space-y-4">
        {/* Top KPIs */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-xl border border-blue-100 bg-blue-50/70 p-4 text-center">
            <div className="text-2xl font-black text-blue-700">
              {report.total_score} / {report.max_score}
            </div>
            <div className="mt-1 text-xs font-semibold text-slate-500">
              整卷实得总分
            </div>
          </div>
          <div className="rounded-xl border border-teal-100 bg-teal-50/70 p-4 text-center">
            <div className="text-2xl font-black text-teal-700">{pct}%</div>
            <div className="mt-1 text-xs font-semibold text-slate-500">
              得分率
            </div>
          </div>
          <div className="rounded-xl border border-rose-100 bg-rose-50/70 p-4 text-center">
            <div className="text-2xl font-black text-rose-600">
              {report.auto_recorded_mistakes} 题
            </div>
            <div className="mt-1 text-xs font-semibold text-slate-500">
              自动沉淀进错题本（可点击 ⭐ 收藏打印）
            </div>
          </div>
        </div>

        {/* Dual summary */}
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <div className="rounded-xl border border-green-200/80 bg-green-50/70 p-4 space-y-1.5">
            <div className="text-xs font-extrabold text-green-800">
              🌟 给同学的鼓励
            </div>
            <MarkdownView content={report.summary_for_student} />
          </div>
          <div className="rounded-xl border border-amber-200/80 bg-amber-50/70 p-4 space-y-1.5">
            <div className="text-xs font-extrabold text-amber-800">
              📊 给家长 / 老师的诊断
            </div>
            <MarkdownView content={report.summary_for_parent} />
          </div>
        </div>

        {/* Per-question results */}
        <div className="space-y-3">
          {report.question_results.map((qr) => {
            const isFav = Boolean(favoritedMap[qr.question_id]);
            const matchedChant = !qr.is_full_score
              ? qr.knowledge_keys
                  .map((k) => chantByKey.get(k))
                  .find((c): c is EnglishGrammarChant => Boolean(c))
              : undefined;
            return (
              <div
                key={qr.question_id}
                className="rounded-xl border border-slate-200/90 bg-white p-4 space-y-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-sm font-extrabold text-slate-900">
                      第 {qr.seq_no} 题
                    </span>
                    {qr.is_full_score ? (
                      <Badge variant="green">✅ 满分</Badge>
                    ) : qr.awarded_score > 0 ? (
                      <Badge variant="amber">⚠️ 部分得分</Badge>
                    ) : (
                      <Badge variant="rose">❌ 需攻克</Badge>
                    )}
                    {qr.grading_provider && (
                      <Badge variant="secondary" className="text-[10px]">
                        {qr.grading_provider === "gemini"
                          ? `Gemini (${qr.grading_model || "flash"})`
                          : `兜底 ${qr.grading_provider}`}
                      </Badge>
                    )}
                    {qr.mistake_types.map((mt) => (
                      <Badge key={mt} variant="rose">
                        {mt}
                      </Badge>
                    ))}
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant={isFav ? "amber" : "outline"}
                      disabled={togglingId === qr.question_id}
                      onClick={() => handleToggleFavorite(qr)}
                      className="h-7 px-2.5 text-xs"
                      title="收藏到错题打印夹，可在错题本按收藏一键生成打印卷"
                    >
                      <Star
                        className={`h-3.5 w-3.5 ${isFav ? "fill-current" : ""}`}
                      />
                      {isFav ? "已收藏" : "收藏错题"}
                    </Button>
                    <span className="text-sm font-extrabold text-slate-800">
                      {qr.awarded_score} / {qr.max_score} 分
                    </span>
                  </div>
                </div>

                <div className="text-[13.5px] text-slate-800">{qr.prompt}</div>
                <div className="text-xs text-slate-600">
                  <strong>学生作答：</strong>
                  <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-slate-900">
                    {qr.student_answer || "（未作答）"}
                  </code>
                </div>

                {qr.step_evaluations.length > 0 && (
                  <div className="rounded-lg border border-slate-200/80 bg-slate-50 p-3 text-xs space-y-1">
                    <div className="font-bold text-slate-700">分步采分明细：</div>
                    <ul className="list-disc pl-5 space-y-1 text-slate-600">
                      {qr.step_evaluations.map((st) => (
                        <li key={st.step_id}>
                          <code className="font-mono text-blue-700">{st.step_id}</code>{" "}
                          ({st.status}):{" "}
                          <strong>
                            {st.awarded_score}/{st.max_score}
                          </strong>{" "}
                          — {st.comment}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="text-[13px] text-slate-800">
                  <strong>老师点评：</strong>
                  {qr.kid_friendly_feedback}
                </div>

                {!qr.is_full_score && qr.rewrite_demo && (
                  <div className="rounded-lg bg-green-50/80 border border-green-200/70 px-3 py-2 text-xs text-green-800 whitespace-pre-wrap">
                    <strong>规范示范：</strong>
                    {qr.rewrite_demo}
                  </div>
                )}

                {matchedChant && (
                  <div className="rounded-lg border border-amber-200/90 bg-amber-50/75 px-3 py-2 text-xs text-amber-950 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5 font-extrabold text-amber-800">
                      <Music className="h-3.5 w-3.5 text-amber-600" />
                      <span>关联 3 秒语法口诀 · {matchedChant.title}</span>
                      <Badge variant="amber" className="text-[10px]">
                        {matchedChant.formula}
                      </Badge>
                    </div>
                    <div className="font-semibold leading-relaxed">
                      {matchedChant.rhyme_lines.join("  ")}
                    </div>
                    {matchedChant.pitfall_warning && (
                      <div className="text-[11px] text-rose-700">
                        ⚠️ 避坑：{matchedChant.pitfall_warning}
                      </div>
                    )}
                  </div>
                )}

                {qr.evidence_doc_ids.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {qr.evidence_doc_ids.map((docId, idx) => (
                      <button
                        key={docId}
                        type="button"
                        onClick={() => openDocDrawer(docId)}
                        className="inline-flex items-center gap-1 rounded-full border border-blue-200 bg-blue-50/70 px-2.5 py-1 text-xs font-medium text-blue-700 hover:bg-blue-100 cursor-pointer"
                      >
                        <BookOpen className="h-3 w-3" />
                        {qr.evidence_paths[idx] || docId}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </CardContent>
    </Card>
  );
}
