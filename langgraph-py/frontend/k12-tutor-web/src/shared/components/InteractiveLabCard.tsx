import { lazy, Suspense, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Box, FlaskConical, Loader2, RefreshCw, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchInteractiveLab, generateInteractiveLab } from "@/shared/api/lab";

// 懒加载 Three.js 3D 数学教具，避免首屏加载增加主包体积
const LazyMath3DLabStudio = lazy(() => import("./Math3DLabStudio"));

function isPrimary3DTopic(knowledgeKey: string): boolean {
  const k = (knowledgeKey || "").toLowerCase();
  return (
    k.includes("21_") ||
    k.includes("22_") ||
    k.includes("20_") ||
    k.includes("23_") ||
    k.includes("07_") ||
    k.includes("08_") ||
    k.includes("12_") ||
    k.includes("立体") ||
    k.includes("表面积") ||
    k.includes("体积") ||
    k.includes("容积") ||
    k.includes("圆柱") ||
    k.includes("圆锥") ||
    k.includes("分数") ||
    k.includes("观察物体")
  );
}

interface InteractiveLabCardProps {
  knowledgeKey: string;
  title?: string;
  grade?: string;
}

export function InteractiveLabCard({
  knowledgeKey,
  title,
  grade,
}: InteractiveLabCardProps) {
  const [generating, setGenerating] = useState(false);
  const [viewMode, setViewMode] = useState<"3d" | "2d">(() =>
    isPrimary3DTopic(knowledgeKey) ? "3d" : "2d"
  );

  useEffect(() => {
    setViewMode(isPrimary3DTopic(knowledgeKey) ? "3d" : "2d");
  }, [knowledgeKey]);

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
                ? `🧊 3D 交互数学教具台 · ${title || knowledgeKey}`
                : `🧪 2D 互动实验沙箱 · ${lab?.title || title || knowledgeKey}`}
            </span>
          </CardTitle>

          <div className="flex flex-wrap items-center gap-1.5">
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
                3D 立体模型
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

            {viewMode === "2d" && lab?.verified && (
              <Badge variant="teal" className="text-[10.5px]">
                <ShieldCheck className="h-3 w-3 mr-1" />
                安全盲审 & 数值核验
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
          </div>
        </div>
      </CardHeader>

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
            <LazyMath3DLabStudio knowledgeKey={knowledgeKey} />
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
              className="w-full h-[380px] rounded-xl border border-slate-200/90 bg-slate-50"
            />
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
    </Card>
  );
}
