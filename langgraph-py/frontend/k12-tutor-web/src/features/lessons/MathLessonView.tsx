import { Clapperboard, Download, Eye, EyeOff, Theater, ZoomIn } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { MathLessonPack, TextbookPageRef } from "@/shared/api/types";
import { DiagramRenderer } from "@/shared/components/diagrams/DiagramRenderer";
import { InteractiveLabCard } from "@/shared/components/InteractiveLabCard";
import { MarkdownView } from "@/shared/components/MarkdownView";
import { useOverlayStore } from "@/shared/stores/useOverlayStore";
import { MicroQuizCard } from "./MicroQuizCard";

const KIND_MAP: Record<string, string> = {
  lecture: "正课精讲",
  exercise: "闯关练习",
  enrichment: "趣味拓展",
};

interface MathLessonViewProps {
  pack: MathLessonPack;
  textbookPages: TextbookPageRef[];
  showAnswers: boolean;
  onToggleAnswers: () => void;
  onWatchVideo: () => void;
  onOpenClassroom?: () => void;
  onExportHtml?: () => void;
  grade: string;
  ttsLive: boolean;
}

export function MathLessonView({
  pack,
  textbookPages,
  showAnswers,
  onToggleAnswers,
  onWatchVideo,
  onOpenClassroom,
  onExportHtml,
  grade,
  ttsLive,
}: MathLessonViewProps) {
  const openLightbox = useOverlayStore((s) => s.openLightbox);
  const openDocDrawer = useOverlayStore((s) => s.openDocDrawer);
  const L = pack.lesson;

  return (
    <div className="space-y-4">
      {/* Hero Banner */}
      <div className="rounded-2xl bg-gradient-to-r from-blue-600 via-blue-600 to-teal-600 p-5 text-white shadow-md shadow-blue-600/15">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-2">
            <h2 className="text-lg font-extrabold tracking-tight">
              📘 {L.unit_title} · {L.section_title}
            </h2>
            <div className="flex flex-wrap gap-1.5">
              <span className="rounded-full bg-white/20 px-2.5 py-0.5 text-xs font-semibold">
                {L.grade}
                {L.semester} · {KIND_MAP[L.lesson_kind] || "互动课"}
              </span>
              {L.knowledge_keys.map((k) => (
                <span
                  key={k}
                  className="rounded-full bg-white/15 px-2.5 py-0.5 text-xs font-medium"
                >
                  {k}
                </span>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {onOpenClassroom && (
              <Button variant="teal" size="sm" onClick={onOpenClassroom}>
                <Theater className="h-3.5 w-3.5" />
                费曼实况课堂
              </Button>
            )}
            <Button variant="amber" size="sm" onClick={onWatchVideo}>
              <Clapperboard className="h-3.5 w-3.5" />
              看本节动画课
            </Button>
            {onExportHtml && (
              <Button
                size="sm"
                variant="outline"
                onClick={onExportHtml}
                className="border-white/40 bg-white/15 text-white hover:bg-white/25 hover:text-white"
              >
                <Download className="h-3.5 w-3.5" />
                离线课件
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              onClick={onToggleAnswers}
              className="border-white/40 bg-white/15 text-white hover:bg-white/25 hover:text-white"
            >
              {showAnswers ? (
                <>
                  <EyeOff className="h-3.5 w-3.5" /> 隐藏微测答案
                </>
              ) : (
                <>
                  <Eye className="h-3.5 w-3.5" /> 查看微测答案
                </>
              )}
            </Button>
          </div>
        </div>
      </div>

      {/* Step 1: Life Hook */}
      <Card className="border-amber-200/80 bg-gradient-to-r from-amber-50/80 to-orange-50/40">
        <CardContent className="flex gap-3.5 p-4">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-amber-100 text-2xl shadow-2xs">
            🧑‍🏫
          </div>
          <div className="flex-1 min-w-0 space-y-1">
            <div className="text-xs font-extrabold tracking-wide text-amber-700">
              🌟 STEP 1 · 今日目标与生活小剧场
            </div>
            <MarkdownView content={pack.step1_goal_and_hook} />
          </div>
        </CardContent>
      </Card>

      {/* Interactive HTML5+SVG Math Lab Sandbox (VisualLearning Skill) */}
      {L.knowledge_keys[0] && (
        <InteractiveLabCard
          knowledgeKey={L.knowledge_keys[0]}
          title={L.section_title}
          grade={`小学${grade}`}
        />
      )}

      {/* Visual Split: Math SVG + Textbook Original Pages */}
      <div
        className={
          textbookPages.length > 0
            ? "grid grid-cols-1 gap-4 xl:grid-cols-2"
            : "grid grid-cols-1"
        }
      >
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-extrabold text-blue-700">
              🎨 互动数学图解 · {pack.visual_diagram?.title || L.section_title}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2.5">
            <div className="flex items-center justify-center rounded-xl border border-slate-100 bg-slate-50/70 p-3">
              <DiagramRenderer spec={pack.visual_diagram} mode="lesson" />
            </div>
            {pack.visual_diagram?.caption && (
              <div className="rounded-lg bg-blue-50/80 px-3 py-2 text-xs font-medium text-blue-800">
                💡 {pack.visual_diagram.caption}
              </div>
            )}
          </CardContent>
        </Card>

        {textbookPages.length > 0 && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-xs font-extrabold text-teal-700">
                📖 人教版课本原页（点击放大）
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-2 gap-3">
                {textbookPages.map((p) => (
                  <button
                    key={p.page_no}
                    type="button"
                    onClick={() => openLightbox(p.url, p.label)}
                    className="group overflow-hidden rounded-xl border border-slate-200 bg-slate-50 text-left transition-all hover:border-teal-400 hover:shadow-md cursor-pointer"
                  >
                    <div className="relative aspect-[3/4] max-h-56 w-full overflow-hidden bg-white">
                      <img
                        src={p.url}
                        alt={p.label}
                        loading="lazy"
                        className="h-full w-full object-contain transition-transform duration-200 group-hover:scale-[1.03]"
                      />
                    </div>
                    <div className="flex items-center justify-center gap-1 border-t border-slate-100 py-1.5 text-[11.5px] font-semibold text-teal-700">
                      <ZoomIn className="h-3.5 w-3.5" />
                      {p.label}
                    </div>
                  </button>
                ))}
              </div>
            </CardContent>
          </Card>
        )}
      </div>

      {/* Step 2: Core Points */}
      {pack.core_points.length > 0 ? (
        <div className="space-y-2.5">
          <div className="px-1 text-xs font-extrabold text-blue-900">
            🧩 STEP 2 · 课本核心拆解（{pack.core_points.length} 张要点卡）
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
            {pack.core_points.map((cp, idx) => (
              <Card key={idx} className="hover:border-blue-200 transition-colors">
                <CardContent className="p-4 space-y-2">
                  <div className="flex items-center gap-2 font-bold text-sm text-slate-900">
                    <span className="inline-flex h-6 w-6 items-center justify-center rounded-lg bg-blue-100 text-xs font-extrabold text-blue-700">
                      0{idx + 1}
                    </span>
                    <span>{cp.title}</span>
                  </div>
                  <p className="text-[13px] leading-relaxed text-slate-600">
                    {cp.summary}
                  </p>
                  {cp.example && (
                    <div className="rounded-lg bg-slate-50 border border-slate-200/70 px-2.5 py-1.5 text-xs text-slate-700">
                      ✏️ 例：{cp.example}
                    </div>
                  )}
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      ) : (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-extrabold text-blue-900">
              🧩 STEP 2 · 课本核心拆解
            </CardTitle>
          </CardHeader>
          <CardContent>
            <MarkdownView content={pack.step2_core_breakdown} />
          </CardContent>
        </Card>
      )}

      {/* Step 3: Spot the Mistake */}
      {pack.mistake_case || pack.mistake_fix ? (
        <div className="space-y-2">
          <div className="px-1 text-xs font-extrabold text-rose-700">
            🕵️ STEP 3 · 小老师找茬（避坑大作战）
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <Card className="border-rose-200/90 bg-rose-50/60">
              <CardContent className="p-4 space-y-1.5">
                <div className="text-xs font-extrabold text-rose-700">
                  ❌ 小迷糊踩坑现场
                </div>
                <MarkdownView content={pack.mistake_case || pack.step3_spot_the_mistake} />
              </CardContent>
            </Card>
            <Card className="border-green-200/90 bg-green-50/60">
              <CardContent className="p-4 space-y-1.5">
                <div className="text-xs font-extrabold text-green-700">
                  ✅ 名师火眼金睛纠错
                </div>
                <MarkdownView
                  content={pack.mistake_fix || "先圈条件、再验算、最后查单位和化简！"}
                />
              </CardContent>
            </Card>
          </div>
        </div>
      ) : (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-extrabold text-rose-700">
              🕵️ STEP 3 · 小老师找茬
            </CardTitle>
          </CardHeader>
          <CardContent>
            <MarkdownView content={pack.step3_spot_the_mistake} />
          </CardContent>
        </Card>
      )}

      {/* Step 4: Micro Quiz */}
      {pack.step4_micro_quiz.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-extrabold text-blue-700">
              ⚡ STEP 4 · 过关微测（动笔试一试）
            </CardTitle>
            <Badge variant="default">提交立判 · 卡壳可要三阶提示</Badge>
          </CardHeader>
          <CardContent className="space-y-3">
            {pack.step4_micro_quiz.map((q, idx) => (
              <MicroQuizCard
                key={`${L.lesson_id}-mq-${idx}`}
                index={idx}
                subject="数学"
                grade={grade}
                question={q.question}
                expectedAnswer={q.answer}
                explanation={q.explanation}
                knowledgeKey={q.knowledge_key}
                showAnswers={showAnswers}
                ttsLive={ttsLive}
              />
            ))}
          </CardContent>
        </Card>
      )}

      {/* Step 5: Memory Chant */}
      <div className="rounded-2xl border border-amber-300/80 bg-gradient-to-r from-amber-50 via-yellow-50 to-orange-50 p-4 text-center shadow-2xs">
        <div className="text-[11px] font-extrabold tracking-wider text-amber-700">
          🎯 STEP 5 · 1 句黄金记忆口诀
        </div>
        <div className="mt-1 text-base font-extrabold text-slate-900">
          {pack.step5_memory_chant}
        </div>
      </div>

      {/* Textbook Source Doc Links */}
      {L.doc_ids.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 px-1 text-xs text-slate-500">
          <span className="font-semibold">📖 教材卡片原文：</span>
          {L.doc_ids.slice(0, 4).map((id) => (
            <button
              key={id}
              type="button"
              onClick={() => openDocDrawer(id)}
              className="rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-xs font-medium text-blue-700 hover:border-blue-300 hover:bg-blue-50 cursor-pointer"
            >
              📄 {id}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
