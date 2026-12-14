import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, FileText, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import type { VideoExportResult, VideoStoryboard } from "@/shared/api/types";
import {
  fetchVideoJobStatus,
  fetchVideoPrerequisites,
  startVideoRender,
} from "@/shared/api/video";

interface VideoExportBarProps {
  storyboard: VideoStoryboard | null;
}

export function VideoExportBar({ storyboard }: VideoExportBarProps) {
  const [jobId, setJobId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [syncResult, setSyncResult] = useState<VideoExportResult | null>(null);
  const [errorMsg, setErrorMsg] = useState("");

  const prereqQuery = useQuery({
    queryKey: ["video-prerequisites"],
    queryFn: fetchVideoPrerequisites,
    staleTime: 60_000,
  });

  const jobQuery = useQuery({
    queryKey: ["video-job", jobId],
    queryFn: () => fetchVideoJobStatus(jobId!),
    enabled: Boolean(jobId),
    refetchInterval: (q) => {
      const st = q.state.data?.status;
      return st === "done" || st === "error" ? false : 800;
    },
  });

  // Reset export state when storyboard changes
  useEffect(() => {
    setJobId(null);
    setSyncResult(null);
    setErrorMsg("");
  }, [storyboard?.storyboard_id]);

  const handleExport = async () => {
    if (!storyboard) {
      toast.warning("请先加载一节动画微课再导出 MP4");
      return;
    }
    setSubmitting(true);
    setErrorMsg("");
    setSyncResult(null);
    setJobId(null);
    try {
      const res = await startVideoRender({
        storyboard,
        quality: "1080p",
      });
      if (res.status === "done" && res.result) {
        setSyncResult({
          ...res.result,
          download_mp4_url: res.download_mp4_url || res.result.download_mp4_url,
          download_srt_url: res.download_srt_url || res.result.download_srt_url,
        });
      } else if (res.job_id) {
        setJobId(res.job_id);
      }
    } catch (err) {
      setErrorMsg((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  const job = jobQuery.data;
  const isRunning = submitting || job?.status === "running";
  const finalResult =
    syncResult || (job?.status === "done" ? job.result : null);
  const finalError = errorMsg || (job?.status === "error" ? job.error || job.message : "");
  const pct =
    job && job.total_frames > 0
      ? Math.round((job.current_frame * 100) / job.total_frames)
      : 0;
  const prereq = prereqQuery.data;

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200/80 bg-slate-50/70 px-3.5 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          {prereq ? (
            prereq.ready ? (
              <>
                <Badge variant="green">✅ MP4 导出环境已就绪</Badge>
                <span className="text-slate-600">
                  可随时将当前分镜导出为 1080P MP4 与 SRT 字幕。
                </span>
              </>
            ) : (
              <>
                <Badge variant="amber">💡 网页动画可直接播放</Badge>
                <span className="text-slate-600">
                  导出 MP4 需先安装本机开源工具：
                  <code className="ml-1 rounded bg-white px-1.5 py-0.5 font-mono text-[11px] text-slate-800 border">
                    {prereq.install_hint}
                  </code>
                </span>
              </>
            )
          ) : (
            <span className="text-slate-400">正在检测导出环境...</span>
          )}
        </div>

        <Button
          variant="amber"
          size="sm"
          onClick={handleExport}
          disabled={isRunning || !storyboard}
        >
          {isRunning ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Download className="h-3.5 w-3.5" />
          )}
          {isRunning ? "正在渲染 1080P..." : "导出 1080P MP4"}
        </Button>
      </div>

      {isRunning && (
        <div className="rounded-xl border border-blue-200 bg-blue-50/70 p-3 space-y-1.5 text-xs text-blue-900">
          <div className="flex items-center justify-between font-semibold">
            <span>🎬 {job?.message || "正在提交 1080P MP4 渲染任务..."}</span>
            <span>{pct}%</span>
          </div>
          <Progress value={pct} />
        </div>
      )}

      {finalError && (
        <div className="rounded-xl border border-rose-200 bg-rose-50/80 px-3.5 py-2.5 text-xs text-rose-700">
          ⚠️ <strong>暂无法导出：</strong>
          {finalError}
        </div>
      )}

      {finalResult && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-green-200 bg-green-50/80 px-3.5 py-2.5 text-xs text-green-900">
          <span className="font-semibold">
            ✅ 导出完成（{finalResult.width}×{finalResult.height}）！
          </span>
          <div className="flex items-center gap-2">
            <Button size="sm" asChild>
              <a href={finalResult.download_mp4_url}>
                <Download className="h-3.5 w-3.5" /> 下载 MP4
              </a>
            </Button>
            <Button variant="outline" size="sm" asChild>
              <a href={finalResult.download_srt_url}>
                <FileText className="h-3.5 w-3.5" /> 下载 SRT 字幕
              </a>
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
