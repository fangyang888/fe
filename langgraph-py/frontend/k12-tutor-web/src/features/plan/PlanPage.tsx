import { useState } from "react";
import {
  CheckSquare,
  Clock,
  Copy,
  FileText,
  Loader2,
  Sparkles,
  Users,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { generateStudyPlan } from "@/shared/api/plan";
import type { PlanGenerateResponse } from "@/shared/api/types";
import { MarkdownView } from "@/shared/components/MarkdownView";
import { useProfileStore } from "@/shared/stores/useProfileStore";

export function PlanPage() {
  const { subject, studentId, grade, semester } = useProfileStore();
  const [horizonDays, setHorizonDays] = useState("7");
  const [dailyMinutes, setDailyMinutes] = useState("25");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<PlanGenerateResponse | null>(null);
  const [showRawMd, setShowRawMd] = useState(false);

  const handleGenerate = async () => {
    setLoading(true);
    try {
      const data = await generateStudyPlan({
        subject,
        student_id: studentId,
        horizon_days: Number(horizonDays),
        daily_minutes: Number(dailyMinutes),
        grade: `小学${grade}`,
        semester,
      });
      setResult(data);
      toast.success("个性化学习方案已生成并保存至 k12_study.db！");
    } catch (err) {
      toast.error(`生成失败：${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleCopyMd = async () => {
    if (!result?.markdown) return;
    try {
      await navigator.clipboard.writeText(result.markdown);
      toast.success("已复制 Markdown 方案，可直接发到微信/飞书！");
    } catch {
      toast.error("复制失败");
    }
  };

  const plan = result?.plan;

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader className="border-b border-slate-100">
          <CardTitle>📅 前置拓扑补弱 · 个性化学习方案</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <Select value={horizonDays} onValueChange={setHorizonDays}>
              <SelectTrigger className="h-8 w-36 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="7">7 天冲刺计划</SelectItem>
                <SelectItem value="14">14 天巩固计划</SelectItem>
              </SelectContent>
            </Select>

            <Select value={dailyMinutes} onValueChange={setDailyMinutes}>
              <SelectTrigger className="h-8 w-36 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="15">每日 15 分钟</SelectItem>
                <SelectItem value="25">每日 25 分钟</SelectItem>
                <SelectItem value="35">每日 35 分钟</SelectItem>
              </SelectContent>
            </Select>

            <Button size="sm" onClick={handleGenerate} disabled={loading}>
              {loading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              生成个性化学习方案
            </Button>

            {result && (
              <>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setShowRawMd((v) => !v)}
                >
                  <FileText className="h-3.5 w-3.5" />
                  {showRawMd ? "卡片视图" : "Markdown 原文"}
                </Button>
                <Button variant="outline" size="sm" onClick={handleCopyMd}>
                  <Copy className="h-3.5 w-3.5" /> 复制方案
                </Button>
              </>
            )}
          </div>
        </CardHeader>

        <CardContent className="pt-4">
          {loading ? (
            <div className="flex flex-col items-center justify-center gap-2 py-14 text-sm text-slate-500">
              <Loader2 className="h-6 w-6 animate-spin text-blue-600" />
              正在按知识图谱前置依赖编排学习方案...
            </div>
          ) : !plan ? (
            <div className="py-14 text-center text-sm text-slate-500 space-y-1.5">
              <div className="text-3xl">📅🧭✨</div>
              <div>
                系统将自动读取当前学生的掌握度档案、近期错因分布与到期错题
              </div>
              <div className="text-xs text-slate-400">
                按知识图谱前置依赖生成每日清单与家长在家 3 分钟抽查话术
              </div>
            </div>
          ) : showRawMd ? (
            <MarkdownView content={result.markdown} />
          ) : (
            <div className="space-y-5">
              {/* Summary + Priority Order */}
              <div className="rounded-xl border border-blue-200/80 bg-blue-50/60 p-4 space-y-2.5">
                <div className="text-sm font-extrabold text-blue-900">
                  🧭 学情诊断摘要（{plan.horizon_days} 天 · {result.subject}）
                </div>
                <p className="text-sm text-slate-700 leading-relaxed">
                  {plan.diagnosis_summary}
                </p>
                {plan.priority_knowledge_order.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 pt-1">
                    <span className="text-xs font-bold text-slate-600">
                      攻克顺序：
                    </span>
                    {plan.priority_knowledge_order.map((k, idx) => (
                      <span key={k} className="inline-flex items-center gap-1">
                        <Badge variant="default">{k}</Badge>
                        {idx < plan.priority_knowledge_order.length - 1 && (
                          <span className="text-slate-400 text-xs">→</span>
                        )}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              {/* Daily Schedule Grid */}
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                {plan.daily_schedule.map((day) => (
                  <Card
                    key={day.day_index}
                    className="border-slate-200/90 hover:border-blue-300 transition-colors"
                  >
                    <CardContent className="p-4 space-y-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <Badge variant="default" className="text-xs">
                          Day {day.day_index}
                        </Badge>
                        <span className="inline-flex items-center gap-1 text-xs font-semibold text-slate-500">
                          <Clock className="h-3.5 w-3.5 text-teal-600" />
                          约 {day.estimated_minutes} 分钟
                        </span>
                      </div>

                      <div className="text-sm font-extrabold text-slate-900">
                        {day.focus_knowledge_key}
                      </div>

                      <ul className="space-y-1.5 text-xs text-slate-700">
                        {day.tasks.map((t, idx) => (
                          <li key={idx} className="flex items-start gap-1.5">
                            <CheckSquare className="h-3.5 w-3.5 shrink-0 text-blue-500 mt-0.5" />
                            <span>{t}</span>
                          </li>
                        ))}
                      </ul>

                      {day.goal_check && (
                        <div className="rounded-lg bg-teal-50/80 border border-teal-200/70 px-2.5 py-1.5 text-xs text-teal-800">
                          🎯 过关检验：{day.goal_check}
                        </div>
                      )}
                    </CardContent>
                  </Card>
                ))}
              </div>

              {/* Parent 3-min Guidance */}
              {plan.parent_guidance.length > 0 && (
                <Card className="border-amber-200/90 bg-amber-50/60">
                  <CardHeader className="pb-2">
                    <CardTitle className="flex items-center gap-2 text-sm text-amber-900">
                      <Users className="h-4 w-4 text-amber-700" />
                      家长在家 3 分钟抽查话术与陪伴建议
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ul className="list-disc pl-5 space-y-1.5 text-sm text-amber-950">
                      {plan.parent_guidance.map((g, idx) => (
                        <li key={idx}>{g}</li>
                      ))}
                    </ul>
                  </CardContent>
                </Card>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
