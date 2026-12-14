import { useState } from "react";
import { CheckCircle2, Loader2, X } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { submitMistakeRetry, verifyMistakeVariant } from "@/shared/api/mistakes";
import type {
  ExamQuestion,
  RetryAttemptOutcome,
  RetryStartResponse,
  VariantVerifyResponse,
} from "@/shared/api/types";
import { MarkdownView } from "@/shared/components/MarkdownView";

interface CoachWorkbenchProps {
  mistakeId: string;
  startData: RetryStartResponse;
  studentId: string;
  grade: string;
  semester: string;
  onClose: () => void;
  onUpdated: () => void;
}

export function CoachWorkbench({
  mistakeId,
  startData,
  studentId,
  grade,
  semester,
  onClose,
  onUpdated,
}: CoachWorkbenchProps) {
  const [hintLevel, setHintLevel] = useState(startData.card.hint.hint_level || 1);
  const [retryInput, setRetryInput] = useState("");
  const [submittingRetry, setSubmittingRetry] = useState(false);
  const [retryOutcome, setRetryOutcome] = useState<RetryAttemptOutcome | null>(null);
  const [variantQuestion, setVariantQuestion] = useState<ExamQuestion | null>(null);

  const [variantInput, setVariantInput] = useState("");
  const [submittingVariant, setSubmittingVariant] = useState(false);
  const [variantResult, setVariantResult] = useState<VariantVerifyResponse | null>(
    null
  );

  const handleSubmitRetry = async () => {
    setSubmittingRetry(true);
    try {
      const res = await submitMistakeRetry({
        student_id: studentId,
        mistake_id: mistakeId,
        retry_answer: retryInput,
        current_hint_level: hintLevel,
        grade: `小学${grade}`,
        semester,
      });
      setRetryOutcome(res.outcome);
      if (res.outcome.passed) {
        setVariantQuestion(res.variant_question);
        onUpdated();
      } else {
        setHintLevel(
          res.outcome.next_hint?.hint_level ?? Math.min(3, hintLevel + 1)
        );
      }
    } catch (err) {
      toast.error(`提交重做失败：${(err as Error).message}`);
    } finally {
      setSubmittingRetry(false);
    }
  };

  const handleSubmitVariant = async () => {
    if (!variantQuestion) return;
    setSubmittingVariant(true);
    try {
      const res = await verifyMistakeVariant({
        student_id: studentId,
        mistake_id: mistakeId,
        variant_question: variantQuestion,
        student_answer: variantInput,
        grade: `小学${grade}`,
      });
      setVariantResult(res);
      onUpdated();
      toast.success(
        res.passed
          ? "🎉 变式通过！错题已晋升 MASTERED！"
          : "继续加油，对照提示再练一次！"
      );
    } catch (err) {
      toast.error(`变式验证失败：${(err as Error).message}`);
    } finally {
      setSubmittingVariant(false);
    }
  };

  return (
    <Card className="border-blue-300 shadow-md">
      <CardHeader className="border-b border-blue-100 bg-blue-50/40">
        <CardTitle className="text-sm text-blue-900">
          🔁 三步消错教练工作台
        </CardTitle>
        <Button variant="outline" size="sm" onClick={onClose}>
          <X className="h-3.5 w-3.5" /> 关闭
        </Button>
      </CardHeader>

      <CardContent className="pt-4 space-y-4">
        {/* Step 1: Retry Prompt */}
        <div className="rounded-xl border border-slate-200/80 bg-slate-50/60 p-4">
          <MarkdownView content={startData.markdown} />
        </div>

        <div className="flex flex-wrap gap-2">
          <Input
            value={retryInput}
            onChange={(e) => setRetryInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") handleSubmitRetry();
            }}
            placeholder="输入你重做原题后的答案..."
            className="flex-1 min-w-[200px]"
          />
          <Button onClick={handleSubmitRetry} disabled={submittingRetry}>
            {submittingRetry && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            提交 Step 1 重做
          </Button>
        </div>

        {/* Retry Failed Feedback */}
        {retryOutcome && !retryOutcome.passed && (
          <div className="rounded-xl border border-amber-200 bg-amber-50/80 p-4 text-xs space-y-2 text-amber-950">
            <div className="font-bold">
              还未完全对，再试一次！（{retryOutcome.grading.kid_friendly_feedback}）
            </div>
            {retryOutcome.prereq_advice && (
              <MarkdownView content={retryOutcome.prereq_advice} />
            )}
            {retryOutcome.next_hint && (
              <div className="rounded-lg bg-white/80 p-2.5 border border-amber-200/70">
                <strong>{retryOutcome.next_hint.hint_title}：</strong>
                {retryOutcome.next_hint.hint_content}
              </div>
            )}
          </div>
        )}

        {/* Step 2 & Step 3 after Retry Passes */}
        {retryOutcome?.passed && (
          <div className="space-y-3">
            <div className="rounded-xl border border-green-200 bg-green-50/80 p-4 space-y-1">
              <div className="text-xs font-extrabold text-green-800">
                ✨ Step 2 · 专属避坑口诀（已写入错题本）
              </div>
              <div className="text-sm font-bold text-slate-900">
                {retryOutcome.pitfall_note}
              </div>
            </div>

            {variantQuestion && (
              <div className="rounded-xl border border-teal-200 bg-teal-50/40 p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-extrabold text-teal-900">
                    🧩 Step 3 · 同考点换场景变式验证题
                  </span>
                  <Badge variant="default">通过即 MASTERED</Badge>
                </div>

                <div className="text-sm font-semibold text-slate-800 whitespace-pre-wrap">
                  {variantQuestion.prompt}
                </div>

                <div className="flex flex-wrap gap-2">
                  <Input
                    value={variantInput}
                    onChange={(e) => setVariantInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") handleSubmitVariant();
                    }}
                    placeholder="输入变式题答案..."
                    className="flex-1 min-w-[200px] bg-white"
                  />
                  <Button
                    variant="teal"
                    onClick={handleSubmitVariant}
                    disabled={submittingVariant}
                  >
                    {submittingVariant ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <CheckCircle2 className="h-3.5 w-3.5" />
                    )}
                    提交变式验证
                  </Button>
                </div>

                {variantResult && (
                  <div className="rounded-xl border border-slate-200 bg-white p-3.5">
                    <MarkdownView content={variantResult.summary_markdown} />
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
