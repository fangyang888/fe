import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, RefreshCw, Repeat } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { fetchMistakes, startMistakeRetry } from "@/shared/api/mistakes";
import type { MistakeStatus, RetryStartResponse } from "@/shared/api/types";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import { CoachWorkbench } from "./CoachWorkbench";

const STATUS_BADGE: Record<
  MistakeStatus,
  { label: string; variant: "rose" | "amber" | "default" | "green" }
> = {
  new: { label: "NEW 待攻克", variant: "rose" },
  retrying: { label: "RETRYING 重做中", variant: "amber" },
  verifying: { label: "VERIFYING 待变式验证", variant: "default" },
  mastered: { label: "MASTERED 已掌握", variant: "green" },
};

export function MistakesPage() {
  const { studentId, grade, semester } = useProfileStore();
  const queryClient = useQueryClient();
  const coachRef = useRef<HTMLDivElement | null>(null);

  const [activeCoach, setActiveCoach] = useState<{
    mistakeId: string;
    startData: RetryStartResponse;
  } | null>(null);
  const [startingId, setStartingId] = useState<string | null>(null);

  const mistakesQuery = useQuery({
    queryKey: ["mistakes", studentId],
    queryFn: () => fetchMistakes(studentId),
  });

  const handleStartCoach = async (mistakeId: string) => {
    setStartingId(mistakeId);
    try {
      const startData = await startMistakeRetry({
        student_id: studentId,
        mistake_id: mistakeId,
        grade: `小学${grade}`,
        hint_level: 1,
      });
      setActiveCoach({ mistakeId, startData });
      setTimeout(() => {
        coachRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 100);
    } catch (err) {
      toast.error(`启动消错失败：${(err as Error).message}`);
    } finally {
      setStartingId(null);
    }
  };

  const data = mistakesQuery.data;

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[360px_minmax(0,1fr)] items-start">
      {/* Left: Mastery Profile */}
      <Card>
        <CardHeader className="border-b border-slate-100">
          <CardTitle className="text-sm">📈 知识点掌握度画像</CardTitle>
          <Button
            variant="outline"
            size="sm"
            onClick={() => mistakesQuery.refetch()}
            disabled={mistakesQuery.isFetching}
          >
            <RefreshCw className="h-3.5 w-3.5" /> 刷新
          </Button>
        </CardHeader>

        <CardContent className="pt-4 space-y-4">
          {mistakesQuery.isLoading ? (
            <div className="flex items-center justify-center gap-2 py-10 text-xs text-slate-400">
              <Loader2 className="h-4 w-4 animate-spin" /> 加载学情画像中...
            </div>
          ) : !data?.mastery.length ? (
            <div className="py-8 text-center text-xs text-slate-500">
              暂无掌握度记录，先去「在线交卷批改」做一套卷吧！
            </div>
          ) : (
            <div className="space-y-3">
              {data.mastery.map((m) => {
                const pct = Math.round(m.mastery_score * 100);
                const barColor =
                  pct >= 85
                    ? "bg-green-600"
                    : pct >= 60
                      ? "bg-amber-500"
                      : "bg-rose-500";
                const textColor =
                  pct >= 85
                    ? "text-green-700"
                    : pct >= 60
                      ? "text-amber-700"
                      : "text-rose-600";
                return (
                  <div key={m.knowledge_key} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-bold text-slate-800 truncate pr-2">
                        {m.knowledge_key}
                      </span>
                      <span className={`font-bold shrink-0 ${textColor}`}>
                        {pct}%（错 {m.wrong_count}/{m.attempt_count}）
                      </span>
                    </div>
                    <Progress value={pct} indicatorClassName={barColor} />
                  </div>
                );
              })}
            </div>
          )}

          {data && data.weak_order.length > 0 && (
            <div className="rounded-xl bg-blue-50/70 border border-blue-100 p-3 space-y-2">
              <div className="text-xs font-bold text-blue-900">
                🧭 拓扑补弱顺序（前置优先）
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                {data.weak_order.map((k, idx) => (
                  <span key={k} className="inline-flex items-center gap-1">
                    <Badge variant="default">{k}</Badge>
                    {idx < data.weak_order.length - 1 && (
                      <span className="text-slate-400">→</span>
                    )}
                  </span>
                ))}
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Right: Mistake List + Coach Workbench */}
      <div className="space-y-4 min-w-0">
        {activeCoach && (
          <div ref={coachRef}>
            <CoachWorkbench
              key={activeCoach.mistakeId}
              mistakeId={activeCoach.mistakeId}
              startData={activeCoach.startData}
              studentId={studentId}
              grade={grade}
              semester={semester}
              onClose={() => setActiveCoach(null)}
              onUpdated={() => {
                queryClient.invalidateQueries({ queryKey: ["mistakes"] });
                queryClient.invalidateQueries({ queryKey: ["system-info"] });
              }}
            />
          </div>
        )}

        <Card>
          <CardHeader className="border-b border-slate-100">
            <CardTitle className="text-sm">
              🎯 错题本清单（状态机 + 艾宾浩斯遗忘曲线）
            </CardTitle>
            {data && (
              <Badge variant={data.due_count > 0 ? "rose" : "green"}>
                到期 {data.due_count} 题 / 共 {data.mistakes.length} 题
              </Badge>
            )}
          </CardHeader>

          <CardContent className="pt-4 space-y-3">
            {mistakesQuery.isLoading ? (
              <div className="py-10 text-center text-xs text-slate-400">
                正在加载错题本...
              </div>
            ) : !data?.mistakes.length ? (
              <div className="py-10 text-center text-sm text-slate-500">
                🎉 错题本空空如也！
              </div>
            ) : (
              data.mistakes.map((mk) => {
                const sb = STATUS_BADGE[mk.status] || {
                  label: mk.status,
                  variant: "secondary" as const,
                };
                return (
                  <div
                    key={mk.mistake_id}
                    className="rounded-xl border border-slate-200/90 bg-slate-50/40 p-4 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant={sb.variant}>{sb.label}</Badge>
                        <Badge variant="secondary">{mk.knowledge_key}</Badge>
                        <Badge variant="rose">{mk.mistake_type}</Badge>
                      </div>
                      <Button
                        size="sm"
                        onClick={() => handleStartCoach(mk.mistake_id)}
                        disabled={startingId === mk.mistake_id}
                      >
                        {startingId === mk.mistake_id ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Repeat className="h-3.5 w-3.5" />
                        )}
                        开始三步消错
                      </Button>
                    </div>

                    <div className="text-[13.5px] font-semibold text-slate-800">
                      {mk.question_snapshot?.prompt || ""}
                    </div>
                    <div className="text-xs text-slate-500">
                      原错答：
                      <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-slate-700">
                        {mk.student_answer || "空"}
                      </code>{" "}
                      ｜ 复测阶段：stage {mk.review_stage} ｜ 下次复测：
                      {(mk.next_review_at || "").slice(0, 10) || "待排期"}
                    </div>

                    {mk.pitfall_note && (
                      <div className="rounded-lg bg-teal-50/80 border border-teal-200/70 px-3 py-1.5 text-xs text-teal-800">
                        💡 <strong>避坑口诀：</strong>
                        {mk.pitfall_note}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
