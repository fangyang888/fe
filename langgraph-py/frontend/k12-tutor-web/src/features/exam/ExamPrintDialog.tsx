import { useEffect, useRef, useState } from "react";
import { Download, ExternalLink, Loader2, Printer } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { exportExamPrintableHtml } from "@/shared/api/exam";
import type { ExamPaper, ExamPrintOptions } from "@/shared/api/types";

interface ExamPrintDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  paper: ExamPaper | null;
  commonPitfalls?: Record<string, string>;
}

type PrintScope = "student" | "both" | "answer_only";

function defaultLayoutForPaper(paper: ExamPaper | null): ExamPrintOptions["layout"] {
  if (!paper) return "standard";
  const isCalcDrill =
    paper.questions.length >= 8 &&
    paper.subject !== "英语" &&
    paper.questions.every((q) => q.question_type === "calculation");
  return isCalcDrill ? "drill_grid" : "standard";
}

export function ExamPrintDialog({
  open,
  onOpenChange,
  paper,
  commonPitfalls,
}: ExamPrintDialogProps) {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const [scope, setScope] = useState<PrintScope>("student");
  const [layout, setLayout] = useState<ExamPrintOptions["layout"]>("standard");
  const [workspaceSize, setWorkspaceSize] =
    useState<ExamPrintOptions["workspace_size"]>("normal");
  const [showBindingLine, setShowBindingLine] = useState(true);
  const [showStudentInfo, setShowStudentInfo] = useState(true);
  const [showAnswerLines, setShowAnswerLines] = useState(true);
  const [showDiagrams, setShowDiagrams] = useState(true);
  const [showKnowledgeTags, setShowKnowledgeTags] = useState(false);

  const [previewHtml, setPreviewHtml] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  useEffect(() => {
    if (open && paper) {
      setLayout(defaultLayoutForPaper(paper));
    }
  }, [open, paper?.paper_id]);

  useEffect(() => {
    if (!open || !paper) return;
    let cancelled = false;
    setLoading(true);
    setErrorMsg("");

    const opts: Partial<ExamPrintOptions> = {
      include_answer_key: scope === "both",
      answer_key_only: scope === "answer_only",
      layout,
      workspace_size: workspaceSize,
      show_binding_line: showBindingLine,
      show_student_info: showStudentInfo,
      show_answer_lines: showAnswerLines,
      show_diagrams: showDiagrams,
      show_knowledge_tags: showKnowledgeTags,
      auto_print: false,
    };

    exportExamPrintableHtml({
      student_id: paper.student_id,
      paper,
      options: opts,
      common_pitfalls: commonPitfalls,
    })
      .then((html) => {
        if (!cancelled) {
          setPreviewHtml(html);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setErrorMsg((err as Error).message || "生成打印预览失败");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [
    open,
    paper,
    commonPitfalls,
    scope,
    layout,
    workspaceSize,
    showBindingLine,
    showStudentInfo,
    showAnswerLines,
    showDiagrams,
    showKnowledgeTags,
  ]);

  const handleDirectPrint = () => {
    if (!previewHtml) {
      toast.error("打印预览尚未就绪，请稍候再试");
      return;
    }
    try {
      const win = iframeRef.current?.contentWindow;
      if (win) {
        win.focus();
        win.print();
        return;
      }
    } catch {
      // fallback to popup window
    }
    const popup = window.open("", "_blank");
    if (!popup) {
      toast.error("浏览器拦截了打印窗口，请使用「下载离线打印版 HTML」后双击打开打印");
      return;
    }
    popup.document.open();
    popup.document.write(previewHtml);
    popup.document.close();
    setTimeout(() => {
      popup.focus();
      popup.print();
    }, 200);
  };

  const handleOpenNewTab = () => {
    if (!previewHtml) return;
    const blob = new Blob([previewHtml], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank", "noopener,noreferrer");
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };

  const handleDownloadHtml = () => {
    if (!previewHtml || !paper) return;
    const blob = new Blob([previewHtml], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const safeName = (paper.title || paper.paper_id || "k12_exam")
      .replace(/[\\/:*?"<>|\s]+/g, "_")
      .slice(0, 48);
    a.href = url;
    a.download = `${safeName}.html`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
    toast.success("已下载离线可打印考卷 HTML（发微信/存 U 盘到打印店双击即可打印或另存 PDF）");
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[96vw] max-w-6xl h-[92vh] flex flex-col p-4 gap-3">
        <DialogHeader className="shrink-0 pr-8">
          <DialogTitle className="flex items-center gap-2 text-base">
            <Printer className="h-4 w-4 text-blue-600" />
            <span>🖨️ A4 考卷打印预览与导出 · {paper?.title || "试卷"}</span>
          </DialogTitle>
          <DialogDescription>
            所见即所得仿真 A4 试卷排版（¥0 免费）：支持直接连接打印机、在打印弹窗中选择「另存为 PDF」，或下载离线 HTML 发打印店。
          </DialogDescription>
        </DialogHeader>

        {/* Controls Bar */}
        <div className="shrink-0 rounded-xl border border-slate-200 bg-slate-50/80 p-3 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <div className="flex items-center gap-1.5">
              <span className="font-bold text-slate-600">打印内容：</span>
              {(
                [
                  ["student", "学生空白卷"],
                  ["both", "学生卷 + 答案页"],
                  ["answer_only", "仅参考答案页"],
                ] as const
              ).map(([val, label]) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => setScope(val)}
                  className={`rounded-lg px-2.5 py-1 font-semibold border transition-colors cursor-pointer ${
                    scope === val
                      ? "border-blue-600 bg-blue-600 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:border-blue-300"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1.5">
              <span className="font-bold text-slate-600">版式：</span>
              {(
                [
                  ["standard", "标准护眼 A4"],
                  ["compact", "紧凑省纸"],
                  ["drill_grid", "口算多列卡"],
                ] as const
              ).map(([val, label]) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => setLayout(val)}
                  className={`rounded-lg px-2.5 py-1 font-semibold border transition-colors cursor-pointer ${
                    layout === val
                      ? "border-teal-600 bg-teal-600 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:border-teal-300"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1.5">
              <span className="font-bold text-slate-600">手写留白：</span>
              {(
                [
                  ["compact", "紧凑"],
                  ["normal", "标准"],
                  ["spacious", "宽松"],
                ] as const
              ).map(([val, label]) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => setWorkspaceSize(val)}
                  className={`rounded-lg px-2 py-1 font-semibold border transition-colors cursor-pointer ${
                    workspaceSize === val
                      ? "border-slate-800 bg-slate-800 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:border-slate-400"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200/80 pt-2">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-slate-700">
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={showBindingLine}
                  onChange={(e) => setShowBindingLine(e.target.checked)}
                />
                <span>左侧装订密封线</span>
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={showStudentInfo}
                  onChange={(e) => setShowStudentInfo(e.target.checked)}
                />
                <span>考生信息栏与得分框</span>
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={showAnswerLines}
                  onChange={(e) => setShowAnswerLines(e.target.checked)}
                />
                <span>作答辅助线 / 英语四线三格</span>
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={showDiagrams}
                  onChange={(e) => setShowDiagrams(e.target.checked)}
                />
                <span>无剧透矢量配图</span>
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={showKnowledgeTags}
                  onChange={(e) => setShowKnowledgeTags(e.target.checked)}
                />
                <span>显示知识点标签</span>
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleOpenNewTab}
                disabled={loading || !previewHtml}
              >
                <ExternalLink className="h-3.5 w-3.5" />
                新窗口预览
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleDownloadHtml}
                disabled={loading || !previewHtml}
              >
                <Download className="h-3.5 w-3.5" />
                下载离线打印 HTML
              </Button>
              <Button
                type="button"
                size="sm"
                onClick={handleDirectPrint}
                disabled={loading || !previewHtml}
              >
                <Printer className="h-3.5 w-3.5" />
                立即打印 / 另存 PDF
              </Button>
            </div>
          </div>
        </div>

        {/* Live A4 Preview Iframe */}
        <div className="relative flex-1 min-h-0 overflow-hidden rounded-xl border border-slate-200 bg-slate-100">
          {loading && (
            <div className="absolute inset-0 z-10 flex items-center justify-center gap-2 bg-white/75 text-sm text-slate-600 backdrop-blur-[1px]">
              <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
              正在生成仿真 A4 考卷排版...
            </div>
          )}
          {errorMsg ? (
            <div className="flex h-full items-center justify-center p-6 text-sm text-rose-600">
              {errorMsg}
            </div>
          ) : (
            <iframe
              ref={iframeRef}
              title="A4 考卷打印预览"
              srcDoc={previewHtml}
              className="h-full w-full border-0 bg-slate-100"
            />
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
