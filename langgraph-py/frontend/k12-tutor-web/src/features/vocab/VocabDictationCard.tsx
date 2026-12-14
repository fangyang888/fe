import { useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { VocabDictationItem, VocabReviewResponse } from "@/shared/api/types";
import { submitVocabReview } from "@/shared/api/vocab";
import { useAudioEngine } from "@/shared/audio/AudioEngineContext";

interface VocabDictationCardProps {
  index: number;
  item: VocabDictationItem;
  studentId: string;
  ttsLive: boolean;
  onReviewed: () => void;
}

const MODE_LABELS: Record<string, string> = {
  dictation: "✍️ 听音全拼",
  audio_to_meaning: "🔊 听音选义",
  phonics_fill: "🧩 拼读骨架",
  context_cloze: "📝 语境填空",
};

export function VocabDictationCard({
  index,
  item,
  studentId,
  ttsLive,
  onReviewed,
}: VocabDictationCardProps) {
  const { playSpeech } = useAudioEngine();
  const [spelling, setSpelling] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<VocabReviewResponse | null>(null);
  const quizMode = item.quiz_mode || "dictation";

  const handleSubmit = async (overrideAns?: string, quality?: number) => {
    const answerVal = overrideAns ?? spelling;
    setSubmitting(true);
    try {
      const out = await submitVocabReview({
        student_id: studentId,
        word: item.word,
        student_spelling: answerVal,
        meaning_cn: item.meaning_cn,
        unit_key: item.unit_key,
        quiz_mode: quizMode,
        quality,
      });
      setResult(out);
      onReviewed();
    } catch (err) {
      toast.error(`检查失败：${(err as Error).message}`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="rounded-xl border border-slate-200/90 bg-slate-50/50 p-4 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-sm font-extrabold text-slate-900">
            单词 #{index + 1}
          </span>
          <Badge variant="teal">{MODE_LABELS[quizMode] || "✍️ 听写"}</Badge>
          {quizMode !== "audio_to_meaning" && (
            <Badge variant="default">{item.meaning_cn || "听音拼写"}</Badge>
          )}
          <Badge variant="secondary">
            SM-2 阶段 {item.review_stage} · EF {(item.ease_factor ?? 2.5).toFixed(2)}
          </Badge>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            size="sm"
            onClick={() =>
              playSpeech(item.word, {
                voice: "teacher_bilingual",
                rate: 1.0,
                repeat: 2,
                ttsLive,
              })
            }
          >
            🔊 常速读两遍
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() =>
              playSpeech(item.word, {
                voice: "teacher_bilingual",
                rate: 0.75,
                repeat: 1,
                ttsLive,
              })
            }
          >
            🐢 慢速听
          </Button>
        </div>
      </div>

      {item.prompt_hint && (
        <div className="rounded-lg bg-blue-50/80 border border-blue-200/70 px-3 py-1.5 text-xs font-semibold text-blue-900">
          💡 {item.prompt_hint}
        </div>
      )}

      {item.last_wrong_spelling && (
        <div className="text-xs text-rose-600">
          上次错拼：
          <code className="rounded bg-rose-50 px-1.5 py-0.5 font-mono">
            {item.last_wrong_spelling}
          </code>
        </div>
      )}

      {quizMode === "audio_to_meaning" && item.options && item.options.length > 0 ? (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {item.options.map((opt) => (
            <Button
              key={opt}
              variant="outline"
              size="sm"
              disabled={submitting}
              onClick={() => handleSubmit(opt, 4)}
              className="bg-white hover:border-blue-400 hover:bg-blue-50 text-xs font-bold"
            >
              {opt}
            </Button>
          ))}
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Input
            value={spelling}
            onChange={(e) => setSpelling(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") handleSubmit();
            }}
            placeholder={
              quizMode === "phonics_fill"
                ? "根据上方骨架拼出完整英文单词..."
                : quizMode === "context_cloze"
                  ? "填入例句空白处的英文单词..."
                  : "听录音拼写出英文单词..."
            }
            className="flex-1 min-w-[180px] bg-white"
          />
          <Button
            variant="teal"
            size="sm"
            onClick={() => handleSubmit(undefined, 4)}
            disabled={submitting}
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            {submitting ? "检查中..." : "检查拼写"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => handleSubmit(undefined, 5)}
            disabled={submitting}
            title="觉得非常简单？点此按 SM-2 轻松档拉长下次复习间隔"
          >
            ⚡ 秒记提交
          </Button>
        </div>
      )}

      {result && (
        <div
          className={
            result.passed
              ? "rounded-xl border border-green-200 bg-green-50/90 px-3.5 py-2.5 text-xs text-green-900"
              : "rounded-xl border border-amber-200 bg-amber-50/90 px-3.5 py-2.5 text-xs text-amber-900"
          }
        >
          {result.passed ? (
            <>
              🎉 <strong>过关啦！</strong> SM-2 阶段升至{" "}
              <code className="font-mono font-bold">stage={result.review_stage}</code>
              （间隔{" "}
              <code className="font-mono font-bold">
                +{Math.round(result.interval_days ?? 1)}天
              </code>
              ，EF {(result.ease_factor ?? 2.5).toFixed(2)}），下次复测：
              <code className="font-mono font-bold">
                {result.next_review_at.slice(0, 10)}
              </code>
            </>
          ) : (
            <>💪 {result.verify.feedback}</>
          )}
        </div>
      )}
    </div>
  );
}
