import { useRef, useState } from "react";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Link2,
  Loader2,
  ShieldCheck,
  Sparkles,
  Upload,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { gradeExam, recognizePhotoExam } from "@/shared/api/exam";
import type {
  ExamGradingReport,
  ExamPaper,
  PhotoRecognizeResponse,
  SubjectId,
} from "@/shared/api/types";

interface PhotoGradePanelProps {
  studentId: string;
  subject: SubjectId;
  grade: string;
  semester: string;
  currentPaper?: ExamPaper | null;
  onGraded: (report: ExamGradingReport, paper?: ExamPaper) => void;
}

export function PhotoGradePanel({
  studentId,
  subject,
  grade,
  semester,
  currentPaper,
  onGraded,
}: PhotoGradePanelProps) {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [imageData, setImageData] = useState("");
  const [imageName, setImageName] = useState("");
  const [ocrHint, setOcrHint] = useState("");
  const [bindCurrentPaper, setBindCurrentPaper] = useState(Boolean(currentPaper));
  const [recognizing, setRecognizing] = useState(false);
  const [grading, setGrading] = useState(false);
  const [rec, setRec] = useState<PhotoRecognizeResponse | null>(null);
  const [editedAnswers, setEditedAnswers] = useState<Record<string, string>>({});

  const handleFile = (file: File | undefined) => {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      setImageData(String(reader.result || ""));
      setImageName(file.name);
      setRec(null);
    };
    reader.readAsDataURL(file);
  };

  const handleRecognize = async () => {
    setRecognizing(true);
    try {
      const useRef = Boolean(bindCurrentPaper && currentPaper);
      const res = await recognizePhotoExam({
        student_id: studentId,
        subject,
        grade: `小学${grade}${semester}`,
        image_data: imageData || undefined,
        ocr_hint_text: ocrHint.trim() || undefined,
        reference_paper: useRef ? currentPaper! : undefined,
      });
      setRec(res);
      setEditedAnswers({ ...res.student_answers });
      const provText = res.recognition_provider
        ? `${res.recognition_provider === "gemini" ? "Google Gemini" : `兜底 ${res.recognition_provider}`}${res.recognition_model ? ` (${res.recognition_model})` : ""}`
        : res.recognition_source;
      toast.success(
        `已识别 ${res.paper.questions.length} 道题（引擎：${provText}），请核对手写答案后提交批改`
      );
    } catch (err) {
      toast.error(`拍照识题失败：${(err as Error).message}`);
    } finally {
      setRecognizing(false);
    }
  };

  const handleConfirmGrade = async () => {
    if (!rec) return;
    setGrading(true);
    try {
      const res = await gradeExam({
        student_id: studentId,
        paper: rec.paper,
        student_answers: editedAnswers,
        auto_save: true,
      });
      onGraded(res.report, rec.paper);
      toast.success(
        `📸 拍照作业批改完成！实得 ${res.report.total_score}/${res.report.max_score} 分，自动入错题本并更新 L2 画像`
      );
    } catch (err) {
      toast.error(`批改失败：${(err as Error).message}`);
    } finally {
      setGrading(false);
    }
  };

  return (
    <Card className="border-amber-200/80 bg-gradient-to-r from-amber-50/50 via-white to-blue-50/40">
      <CardHeader className="border-b border-slate-100 pb-3">
        <CardTitle className="flex items-center gap-2 text-sm font-extrabold text-slate-900">
          <Camera className="h-4 w-4 text-amber-600" />
          <span>📸 拍照批改纸质试卷 / 作业本（视觉识题 + SymPy 验算 + 自动入错题本）</span>
        </CardTitle>
      </CardHeader>

      <CardContent className="pt-4 space-y-4">
        {currentPaper && (
          <label className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-blue-200/80 bg-blue-50/70 px-3.5 py-2 text-xs text-blue-900 cursor-pointer">
            <span className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={bindCurrentPaper}
                onChange={(e) => setBindCurrentPaper(e.target.checked)}
              />
              <Link2 className="h-3.5 w-3.5 text-blue-600 shrink-0" />
              <span>
                <strong>关联当前打印/生成考卷：</strong>
                《{currentPaper.title}》（编号 <code>{currentPaper.paper_id}</code>，拍照自动对齐题号与标答）
              </span>
            </span>
            <Badge variant="default" className="text-[10px]">
              Google Gemini 视觉优先 → 兜底
            </Badge>
          </label>
        )}

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="space-y-2.5">
            <input
              ref={fileRef}
              type="file"
              accept="image/*"
              className="hidden"
              onChange={(e) => handleFile(e.target.files?.[0])}
            />
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="w-full rounded-xl border-2 border-dashed border-amber-300/90 bg-white/80 p-5 text-center hover:border-blue-400 hover:bg-blue-50/40 transition-colors cursor-pointer space-y-2"
            >
              {imageData ? (
                <img
                  src={imageData}
                  alt="作业照片预览"
                  className="max-h-44 mx-auto rounded-lg object-contain border border-slate-200"
                />
              ) : (
                <>
                  <Upload className="h-6 w-6 mx-auto text-amber-500" />
                  <div className="text-xs font-bold text-slate-700">
                    点击拍照或上传纸质作业照片（支持 JPG/PNG）
                  </div>
                  <div className="text-[11px] text-slate-400">
                    也可直接在右侧粘贴算式行离线体验（如 1) 1/8 + 3/8 = 4/16）
                  </div>
                </>
              )}
            </button>
            {imageName && (
              <div className="text-[11px] text-slate-500 truncate">已选文件：{imageName}</div>
            )}
          </div>

          <div className="space-y-2.5 flex flex-col justify-between">
            <div className="space-y-1.5">
              <div className="text-xs font-semibold text-slate-600">
                可选：手写补充文字 / 离线算式快录（每行一题 `题干 = 学生作答`）
              </div>
              <Textarea
                rows={4}
                value={ocrHint}
                onChange={(e) => setOcrHint(e.target.value)}
                placeholder={
                  subject === "英语"
                    ? "1) pencil = penci\n2) apple = apple"
                    : "1) 1/8 + 3/8 = 4/16\n2) (6 + 4) * 2 = 20"
                }
                className="text-xs bg-white font-mono"
              />
            </div>

            <div className="flex flex-wrap gap-2">
              <Button
                variant="amber"
                size="sm"
                onClick={handleRecognize}
                disabled={recognizing}
              >
                {recognizing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" />
                )}
                {recognizing ? "正在识题验算..." : "🔍 拍照拆题并核验"}
              </Button>
              {rec && (
                <Button
                  variant="teal"
                  size="sm"
                  onClick={handleConfirmGrade}
                  disabled={grading}
                >
                  {grading ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  )}
                  确认无误，立即批改入库
                </Button>
              )}
            </div>
          </div>
        </div>

        {rec && (
          <div className="space-y-3 border-t border-slate-200/80 pt-3">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <Badge variant="teal">
                <ShieldCheck className="h-3 w-3 mr-1" />
                已拆出 {rec.paper.questions.length} 题
              </Badge>
              {rec.recognition_provider && (
                <Badge variant={rec.recognition_provider === "gemini" ? "default" : "secondary"}>
                  <Sparkles className="h-3 w-3 mr-1" />
                  {rec.recognition_provider === "gemini"
                    ? `Google Gemini (${rec.recognition_model || "vision"})`
                    : `兜底 ${rec.recognition_provider} (${rec.recognition_model || ""})`}
                </Badge>
              )}
              {rec.needs_human_review && (
                <Badge variant="amber">
                  <AlertTriangle className="h-3 w-3 mr-1" />
                  含低置信度手写项（&lt;0.85），请家长复核确认
                </Badge>
              )}
              {rec.verification_notes.map((n, i) => (
                <span key={i} className="text-[11px] text-slate-500">
                  • {n}
                </span>
              ))}
            </div>

            <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
              {rec.paper.questions.map((q, idx) => {
                const item = rec.items[idx];
                const lowConf = Boolean(item?.needs_human_review);
                return (
                  <div
                    key={q.question_id}
                    className={`rounded-xl border p-3 space-y-2 text-xs ${
                      lowConf
                        ? "border-amber-300 bg-amber-50/70"
                        : "border-slate-200 bg-white"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="font-bold text-slate-800">
                        第 {q.seq_no} 题：{q.prompt}
                      </div>
                      <Badge variant={lowConf ? "amber" : "secondary"} className="shrink-0 text-[10px]">
                        置信 {Math.round((item?.confidence ?? 0.9) * 100)}%
                      </Badge>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-slate-500 shrink-0">手写答案：</span>
                      <Input
                        value={editedAnswers[q.question_id] ?? ""}
                        onChange={(e) =>
                          setEditedAnswers((prev) => ({
                            ...prev,
                            [q.question_id]: e.target.value,
                          }))
                        }
                        className="h-7 text-xs bg-white font-mono"
                      />
                    </div>
                    {item?.review_note && (
                      <div className="text-[11px] text-amber-800">⚠️ {item.review_note}</div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
