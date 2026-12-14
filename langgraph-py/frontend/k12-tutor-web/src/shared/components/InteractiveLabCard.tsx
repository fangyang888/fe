import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FlaskConical, Loader2, RefreshCw, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchInteractiveLab, generateInteractiveLab } from "@/shared/api/lab";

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

  const labQuery = useQuery({
    queryKey: ["interactive-lab", knowledgeKey, grade],
    queryFn: () => fetchInteractiveLab(knowledgeKey, { title, grade }),
    enabled: Boolean(knowledgeKey),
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
        <CardTitle className="flex items-center gap-2 text-xs font-extrabold text-indigo-800">
          <FlaskConical className="h-4 w-4 text-indigo-600" />
          <span>🧪 VisualLearning 互动实验沙箱 · {lab?.title || title || knowledgeKey}</span>
        </CardTitle>
        <div className="flex flex-wrap items-center gap-1.5">
          {lab?.verified && (
            <Badge variant="teal" className="text-[10.5px]">
              <ShieldCheck className="h-3 w-3 mr-1" />
              安全盲审 & 数值核验
            </Badge>
          )}
          {lab?.cached && (
            <Badge variant="secondary" className="text-[10.5px]">
              本地已缓存
            </Badge>
          )}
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
        </div>
      </CardHeader>

      <CardContent className="space-y-2">
        {labQuery.isLoading ? (
          <div className="flex items-center justify-center gap-2 py-12 text-xs text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
            正在载入可操作互动实验台...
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
