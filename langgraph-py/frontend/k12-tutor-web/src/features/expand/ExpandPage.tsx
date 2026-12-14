import { useEffect, useState } from "react";
import { Compass, Loader2, Microscope, Scale } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { runKnowledgeExpand } from "@/shared/api/expand";
import type { DeepDiveReport, ExpansionReport } from "@/shared/api/types";
import { DiagramRenderer } from "@/shared/components/diagrams/DiagramRenderer";
import { KnowledgeGraphSvg } from "@/shared/components/diagrams/KnowledgeGraphSvg";
import { InteractiveLabCard } from "@/shared/components/InteractiveLabCard";
import { MarkdownView } from "@/shared/components/MarkdownView";
import { getSubjectConfig } from "@/shared/config/subjects";
import { useSystemInfo } from "@/shared/hooks/useSystemInfo";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import { FlashcardDeck } from "./FlashcardDeck";

function isDeepDive(
  rep: ExpansionReport | DeepDiveReport
): rep is DeepDiveReport {
  return "dim1_underlying_principle" in rep;
}

export function ExpandPage() {
  const { subject, grade, semester } = useProfileStore();
  const { data: info } = useSystemInfo();
  const cfg = getSubjectConfig(subject);
  const topics = subject === "英语" ? info?.english_topics || [] : info?.topics || [];

  const [selectedTopic, setSelectedTopic] = useState(cfg.defaultExpandTopic);
  const [freeTopic, setFreeTopic] = useState("");
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<ExpansionReport | DeepDiveReport | null>(
    null
  );

  useEffect(() => {
    setSelectedTopic(cfg.defaultExpandTopic);
    setFreeTopic("");
  }, [cfg.defaultExpandTopic]);

  const executeExpand = async (
    mode: "expand" | "deep_dive",
    direction: "all" | "contrast" = "all",
    overrideTopic?: string
  ) => {
    const topic = (overrideTopic ?? (freeTopic.trim() || selectedTopic)).trim();
    if (!topic) return;
    setLoading(true);
    try {
      const res = await runKnowledgeExpand({
        subject,
        topic,
        mode,
        direction,
        grade: `小学${grade}`,
        semester,
      });
      setReport(res.report);
    } catch (err) {
      toast.error(`探究失败：${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleJumpTopic = (topicKey: string) => {
    setFreeTopic("");
    if (topics.some((t) => t.key === topicKey)) {
      setSelectedTopic(topicKey);
    }
    toast.info(`已切换探究知识点：${topicKey}`);
    executeExpand("expand", "all", topicKey);
  };

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader className="pb-2">
          <CardTitle>🔬 知识点三维拓展 & 四维深入研究</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-[1fr_1fr_auto] items-end">
            <div>
              <span className="mb-1 block text-xs font-semibold text-slate-500">
                从知识图谱选择（{topics.length} 课）
              </span>
              <Select value={selectedTopic} onValueChange={setSelectedTopic}>
                <SelectTrigger className="text-xs">
                  <SelectValue placeholder="选择一个知识点" />
                </SelectTrigger>
                <SelectContent>
                  {topics.map((t) => (
                    <SelectItem key={t.key} value={t.key}>
                      {t.key} · {t.title}（{t.intro_grade}年级{t.intro_semester} ·{" "}
                      {t.domain}）
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div>
              <span className="mb-1 block text-xs font-semibold text-slate-500">
                或输入自由探究主题（优先于下拉框）
              </span>
              <Input
                value={freeTopic}
                onChange={(e) => setFreeTopic(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") executeExpand("expand", "all");
                }}
                placeholder={
                  subject === "英语"
                    ? "如：There be 句型、一般过去时"
                    : "如：同分母分数加减、长方形周长"
                }
                className="text-xs"
              />
            </div>

            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                onClick={() => executeExpand("expand", "all")}
                disabled={loading}
              >
                <Compass className="h-3.5 w-3.5" /> 三维全景拓展
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => executeExpand("expand", "contrast")}
                disabled={loading}
              >
                <Scale className="h-3.5 w-3.5" /> 易混对比表
              </Button>
              <Button
                variant="teal"
                size="sm"
                onClick={() => executeExpand("deep_dive", "all")}
                disabled={loading}
              >
                <Microscope className="h-3.5 w-3.5" /> 4 维深入研究
              </Button>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 pt-1">
            <span className="text-xs font-semibold text-slate-500">
              🔥 热门一键探究：
            </span>
            {cfg.quickExpandChips.map((chip) => (
              <button
                key={`${chip.mode}-${chip.topicKey}`}
                type="button"
                onClick={() => {
                  setFreeTopic("");
                  setSelectedTopic(chip.topicKey);
                  executeExpand(chip.mode, "all", chip.topicKey);
                }}
                className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-semibold text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 transition-colors cursor-pointer"
              >
                {chip.label}
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      {loading ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center gap-2.5 py-16 text-sm text-slate-500">
            <Loader2 className="h-6 w-6 animate-spin text-blue-600" />
            正在绘制知识星图、原理图解与翻转记忆卡...
          </CardContent>
        </Card>
      ) : !report ? (
        <Card>
          <CardContent className="py-16 text-center space-y-2">
            <div className="text-4xl">🕸️🎨🃏✨</div>
            <div className="text-base font-bold text-slate-900">
              点击上方任一知识点或「热门一键探究」
            </div>
            <p className="text-xs text-slate-500">
              自动生成可点击知识关系星图、彩色原理图解、翻转记忆自测卡与黄金口诀！
            </p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-4">
          {/* Hero */}
          <div
            className={
              isDeepDive(report)
                ? "rounded-2xl bg-gradient-to-r from-indigo-600 to-purple-600 p-5 text-white shadow-md"
                : "rounded-2xl bg-gradient-to-r from-blue-600 to-teal-600 p-5 text-white shadow-md"
            }
          >
            <h2 className="text-lg font-extrabold">
              {isDeepDive(report)
                ? `🔬 四维深入研究：${report.topic}`
                : `🧭 知识点三维拓展：${report.topic_title}`}
            </h2>
            <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
              <span className="rounded-full bg-white/20 px-2.5 py-0.5 font-semibold">
                {report.grade}
              </span>
              <span className="rounded-full bg-white/15 px-2.5 py-0.5">
                {isDeepDive(report)
                  ? report.resolved_knowledge_key
                  : report.knowledge_key}
              </span>
              <span className="rounded-full bg-white/15 px-2.5 py-0.5">
                {isDeepDive(report)
                  ? "底层原理 · 一题多解 · 反例 · 陷阱"
                  : `模式：${report.direction}`}
              </span>
            </div>
          </div>

          {/* Visual Pair: Star Map + Math Diagram */}
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-extrabold text-indigo-700">
                  🕸️ 知识关系星图（点击任意相邻节点一键跳转）
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <div className="flex items-center justify-center rounded-xl border border-indigo-100 bg-indigo-50/40 p-3">
                  <KnowledgeGraphSvg
                    centerTitle={
                      isDeepDive(report) ? report.topic : report.topic_title
                    }
                    neighbors={report.graph_neighbors}
                    onSelectTopic={handleJumpTopic}
                  />
                </div>
                <div className="rounded-lg bg-indigo-50 px-3 py-1.5 text-[11.5px] font-medium text-indigo-800">
                  🧱 左侧是前置基础 → ⭐ 当前主题 → 🚀 右侧是拔高迁移 ｜ ⚖️ 下方是易混对比
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-extrabold text-blue-700">
                  🎨 直观原理图解 ·{" "}
                  {report.visual_diagram?.title ||
                    (isDeepDive(report) ? report.topic : report.topic_title)}
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <div className="flex items-center justify-center rounded-xl border border-slate-100 bg-slate-50/70 p-3">
                  <DiagramRenderer spec={report.visual_diagram} mode="lesson" />
                </div>
                {report.visual_diagram?.caption && (
                  <div className="rounded-lg bg-blue-50 px-3 py-1.5 text-[11.5px] font-medium text-blue-800">
                    💡 {report.visual_diagram.caption}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Interactive Lab Sandbox for Math topics */}
          {subject === "数学" && (
            <InteractiveLabCard
              knowledgeKey={
                isDeepDive(report)
                  ? report.resolved_knowledge_key
                  : report.knowledge_key
              }
              title={isDeepDive(report) ? report.topic : report.topic_title}
              grade={report.grade}
            />
          )}

          {/* Flashcards */}
          <FlashcardDeck flashcards={report.flashcards || []} />

          {/* Detailed Sections */}
          {isDeepDive(report) ? (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <Card className="border-l-4 border-l-blue-500">
                <CardHeader className="pb-1">
                  <CardTitle className="text-xs font-extrabold text-blue-700">
                    ① 底层原理 · 为什么这样算
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <MarkdownView content={report.dim1_underlying_principle} />
                </CardContent>
              </Card>
              <Card className="border-l-4 border-l-teal-500">
                <CardHeader className="pb-1">
                  <CardTitle className="text-xs font-extrabold text-teal-700">
                    ② 一题多解 · 横向对比
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <MarkdownView content={report.dim2_multi_solutions} />
                </CardContent>
              </Card>
              <Card className="border-l-4 border-l-purple-500">
                <CardHeader className="pb-1">
                  <CardTitle className="text-xs font-extrabold text-purple-700">
                    ③ 边界与反例实验室 🧪
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <MarkdownView
                    content={report.dim3_boundary_and_counterexamples}
                  />
                </CardContent>
              </Card>
              <Card className="border-l-4 border-l-rose-500">
                <CardHeader className="pb-1">
                  <CardTitle className="text-xs font-extrabold text-rose-700">
                    ④ 出题陷阱与自查清单 ⚠️
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <MarkdownView content={report.dim4_traps_and_checklist} />
                </CardContent>
              </Card>
            </div>
          ) : (
            <div className="space-y-3">
              {report.prereq_section && (
                <Card className="border-l-4 border-l-blue-500">
                  <CardHeader className="pb-1">
                    <CardTitle className="text-xs font-extrabold text-blue-700">
                      🧱 一、前置补基加油站（先打牢地基）
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <MarkdownView content={report.prereq_section} />
                  </CardContent>
                </Card>
              )}
              {report.contrast_section && (
                <Card className="border-l-4 border-l-amber-500">
                  <CardHeader className="pb-1">
                    <CardTitle className="text-xs font-extrabold text-amber-700">
                      ⚖️ 二、横向易混 PK 对比表（一眼分清不踩坑）
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <MarkdownView content={report.contrast_section} />
                  </CardContent>
                </Card>
              )}
              {report.extension_section && (
                <Card className="border-l-4 border-l-teal-500">
                  <CardHeader className="pb-1">
                    <CardTitle className="text-xs font-extrabold text-teal-700">
                      🚀 三、向上拔高生活挑战
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <MarkdownView content={report.extension_section} />
                  </CardContent>
                </Card>
              )}
            </div>
          )}

          {report.memory_chant && (
            <div className="rounded-2xl border border-amber-300/80 bg-gradient-to-r from-amber-50 via-yellow-50 to-orange-50 p-4 text-center">
              <div className="text-[11px] font-extrabold tracking-wider text-amber-700">
                🎯 黄金记忆金句
              </div>
              <div className="mt-1 text-base font-extrabold text-slate-900">
                {report.memory_chant}
              </div>
            </div>
          )}

          {report.evidence_paths?.length > 0 && (
            <div className="px-1 text-xs text-slate-500">
              📖 <strong>参考教材与概念卡出处：</strong>
              {report.evidence_paths.join("；")}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
