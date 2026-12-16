import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Box,
  ChevronDown,
  ChevronUp,
  FlaskConical,
  Loader2,
  Maximize2,
  Minimize2,
  RefreshCw,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchInteractiveLab, generateInteractiveLab } from "@/shared/api/lab";
import { matchLessonTo3DLab } from "./math3dMatcher";

// 懒加载 Three.js 3D 数学教具，避免首屏加载增加主包体积
const LazyMath3DLabStudio = lazy(() => import("./Math3DLabStudio"));

interface InteractiveLabCardProps {
  knowledgeKey: string;
  knowledgeKeys?: string[];
  unitTitle?: string;
  title?: string;
  grade?: string;
}

export function InteractiveLabCard({
  knowledgeKey,
  knowledgeKeys,
  unitTitle,
  title,
  grade,
}: InteractiveLabCardProps) {
  const match = useMemo(
    () =>
      matchLessonTo3DLab({
        knowledgeKey,
        knowledgeKeys,
        unitTitle,
        sectionTitle: title,
      }),
    [knowledgeKey, knowledgeKeys, unitTitle, title]
  );

  const [generating, setGenerating] = useState(false);
  const [expandedCanvas, setExpandedCanvas] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [viewMode, setViewMode] = useState<"3d" | "2d">(() =>
    match.matched ? "3d" : "2d"
  );

  // 切换课节时严格同步到该课节最匹配的视图（有专属 3D 进 3D，无专属 3D 进 2D）
  useEffect(() => {
    setViewMode(match.matched ? "3d" : "2d");
  }, [match.matched, knowledgeKey, unitTitle, title]);

  const labQuery = useQuery({
    queryKey: ["interactive-lab", knowledgeKey, grade],
    queryFn: () => fetchInteractiveLab(knowledgeKey, { title, grade }),
    enabled: Boolean(knowledgeKey) && viewMode === "2d",
    staleTime: 10 * 60 * 1000,
  });

  const handleRegenerate = async () => {
    setGenerating(true);
    try {
      await generateInteractiveLab({
        knowledge_key: knowledgeKey,
        title,
        grade,
        force: true,
      });
      await labQuery.refetch();
      toast.success("✨ 已重新生成并缓存互动数学实验台！");
    } catch (err) {
      toast.error(`生成实验失败：${(err as Error).message}`);
    } finally {
      setGenerating(false);
    }
  };

  if (!knowledgeKey) return null;

  const lab = labQuery.data;

  return (
    <Card className="border-indigo-200/80 bg-gradient-to-b from-indigo-50/40 to-white">
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2 w-full">
          <CardTitle className="flex items-center gap-2 text-xs font-extrabold text-indigo-800">
            {viewMode === "3d" ? (
              <Box className="h-4 w-4 text-blue-600" />
            ) : (
              <FlaskConical className="h-4 w-4 text-indigo-600" />
            )}
            <span>
              {viewMode === "3d"
                ? match.matched
                  ? `🧊 本课专属 3D 教具 · ${match.matchLabel}`
                  : "🧰 通用 3D 数学教具箱（自由探索）"
                : `🧪 2D 互动实验台 · ${lab?.title || title || knowledgeKey}`}
            </span>
          </CardTitle>

          <div className="flex flex-wrap items-center gap-1.5">
            {match.matched ? (
              <div className="inline-flex rounded-lg border border-indigo-200 bg-white p-0.5">
                <button
                  type="button"
                  onClick={() => setViewMode("3d")}
                  className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-bold transition-colors cursor-pointer ${
                    viewMode === "3d"
                      ? "bg-blue-600 text-white shadow-2xs"
                      : "text-slate-600 hover:text-blue-700"
                  }`}
                >
                  <Box className="h-3 w-3" />
                  3D 专属教具
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode("2d")}
                  className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-bold transition-colors cursor-pointer ${
                    viewMode === "2d"
                      ? "bg-indigo-600 text-white shadow-2xs"
                      : "text-slate-600 hover:text-indigo-700"
                  }`}
                >
                  <FlaskConical className="h-3 w-3" />
                  2D 实验台
                </button>
              </div>
            ) : (
              <Button
                size="sm"
                variant={viewMode === "3d" ? "default" : "ghost"}
                onClick={() => setViewMode((m) => (m === "2d" ? "3d" : "2d"))}
                className="h-7 px-2 text-[11px] text-slate-600"
                title={
                  viewMode === "2d"
                    ? "本节默认使用 2D 专属实验台；点击可临时打开通用 3D 教具箱"
                    : "返回本节专属 2D 互动实验台"
                }
              >
                {viewMode === "2d" ? (
                  <>
                    <Wrench className="h-3 w-3" />
                    通用 3D 教具箱
                  </>
                ) : (
                  <>
                    <FlaskConical className="h-3 w-3" />
                    返回本课 2D 实验台
                  </>
                )}
              </Button>
            )}

            {viewMode === "2d" && lab?.supports_dual_mode && (
              <Badge variant="default" className="text-[10.5px]">
                🎬 分步讲解 + 探索双模式
              </Badge>
            )}
            {viewMode === "2d" && lab?.verified && (
              <Badge variant="teal" className="text-[10.5px]">
                <ShieldCheck className="h-3 w-3 mr-1" />
                {lab.qa_report?.browser_checked
                  ? "Playwright 实测 + 盲审核验"
                  : "安全盲审 & 数值核验"}
              </Badge>
            )}
            {viewMode === "2d" && lab?.cached && (
              <Badge variant="secondary" className="text-[10.5px]">
                本地已缓存
              </Badge>
            )}
            {viewMode === "2d" && (
              <Button
                size="sm"
                variant="outline"
                onClick={handleRegenerate}
                disabled={generating || labQuery.isLoading}
                className="h-7 text-[11px]"
              >
                {generating ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <RefreshCw className="h-3 w-3" />
                )}
                AI 定制/刷新
              </Button>
            )}
            {!collapsed && (
              <Button
                size="sm"
                variant={expandedCanvas ? "amber" : "outline"}
                onClick={() => setExpandedCanvas((v) => !v)}
                className="h-7 px-2 text-[11px]"
                title={expandedCanvas ? "还原画布高度" : "放大互动实验画布"}
              >
                {expandedCanvas ? (
                  <>
                    <Minimize2 className="h-3 w-3" />
                    还原画布
                  </>
                ) : (
                  <>
                    <Maximize2 className="h-3 w-3" />
                    放大画布
                  </>
                )}
              </Button>
            )}
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setCollapsed((v) => !v)}
              className="h-7 px-2 text-[11px] text-slate-500"
              title={collapsed ? "展开互动实验台" : "临时收起实验台"}
            >
              {collapsed ? (
                <>
                  <ChevronDown className="h-3.5 w-3.5" />
                  展开
                </>
              ) : (
                <>
                  <ChevronUp className="h-3.5 w-3.5" />
                  收起
                </>
              )}
            </Button>
          </div>
        </div>
      </CardHeader>

      {!collapsed && (
        <CardContent className="space-y-2">
          {viewMode === "3d" ? (
            <Suspense
              fallback={
                <div className="flex items-center justify-center gap-2 py-14 text-xs text-slate-500">
                  <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                  正在加载 Three.js 3D 互动数学模型...
                </div>
              }
            >
              <LazyMath3DLabStudio
                knowledgeKey={knowledgeKey}
                knowledgeKeys={knowledgeKeys}
                unitTitle={unitTitle}
                sectionTitle={title}
                expanded={expandedCanvas}
              />
            </Suspense>
          ) : labQuery.isLoading ? (
            <div className="flex items-center justify-center gap-2 py-12 text-xs text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
              正在载入可操作 2D 互动实验台...
            </div>
          ) : lab ? (
            <>
              <iframe
                title={lab.title}
                sandbox="allow-scripts"
                srcDoc={lab.html}
                className={`w-full rounded-xl border border-slate-200/90 bg-slate-50 transition-[height] duration-200 ${
                  expandedCanvas
                    ? "h-[580px]"
                    : lab.supports_dual_mode
                      ? "h-[435px]"
                      : "h-[380px]"
                }`}
              />
              {lab.qa_report?.browser_checked && (
                <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-teal-800">
                  <span className="rounded-md bg-teal-50 border border-teal-200 px-2 py-0.5 font-semibold">
                    ✓ {lab.qa_report.console_errors.length === 0 ? "0 JS 报错" : `${lab.qa_report.console_errors.length} 处异常`}
                  </span>
                  {lab.qa_report.slider_mutated_dom !== null && (
                    <span className="rounded-md bg-teal-50 border border-teal-200 px-2 py-0.5 font-semibold">
                      {lab.qa_report.slider_mutated_dom ? "✓ 滑块联动已验" : "⚠ 滑块未联动"}
                    </span>
                  )}
                  <span className="rounded-md bg-teal-50 border border-teal-200 px-2 py-0.5 font-semibold">
                    {lab.qa_report.svg_overlap_warnings.length === 0 ? "✓ SVG 无重叠" : "⚠ 有重叠提醒"}
                  </span>
                </div>
              )}
              {lab.review_notes.length > 0 && (
                <div className="text-[11px] text-slate-500 flex flex-wrap gap-2">
                  {lab.review_notes.slice(0, 2).map((n, i) => (
                    <span key={i}>• {n}</span>
                  ))}
                </div>
              )}
            </>
          ) : null}
        </CardContent>
      )}
    </Card>
  );
}
