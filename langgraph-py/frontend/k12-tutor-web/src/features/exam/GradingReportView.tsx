import { ArrowRight, BookOpen } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { ExamGradingReport } from "@/shared/api/types";
import { MarkdownView } from "@/shared/components/MarkdownView";
import { useOverlayStore } from "@/shared/stores/useOverlayStore";

interface GradingReportViewProps {
  report: ExamGradingReport;
}

export function GradingReportView({ report }: GradingReportViewProps) {
  const navigate = useNavigate();
  const openDocDrawer = useOverlayStore((s) => s.openDocDrawer);
  const pct = (report.accuracy_rate * 100).toFixed(1);

  return (
    <Card className="border-blue-200/90">
      <CardHeader className="border-b border-slate-100">
        <CardTitle className="text-base">📊 整卷批改与学情诊断报告</CardTitle>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => navigate("/mistakes")}
          >
            🎯 去错题本消错 <ArrowRight className="h-3.5 w-3.5" />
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
              自动沉淀进错题本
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
          {report.question_results.map((qr) => (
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
                  {qr.mistake_types.map((mt) => (
                    <Badge key={mt} variant="rose">
                      {mt}
                    </Badge>
                  ))}
                </div>
                <span className="text-sm font-extrabold text-slate-800">
                  {qr.awarded_score} / {qr.max_score} 分
                </span>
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
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
