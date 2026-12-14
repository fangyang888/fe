import { useState } from "react";
import { CheckCircle2, Lightbulb, Sparkles, Volume2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { checkLessonQuiz, requestLessonHint } from "@/shared/api/lesson";
import type { CheckQuizResponse, HintResponse, SubjectId } from "@/shared/api/types";
import { useAudioEngine } from "@/shared/audio/AudioEngineContext";
import { MarkdownView } from "@/shared/components/MarkdownView";

interface MicroQuizCardProps {
  index: number;
  subject: SubjectId;
  grade: string;
  question: string;
  expectedAnswer: string;
  explanation?: string;
  questionType?: string;
  knowledgeKey?: string;
  audioScript?: string | null;
  audioVoice?: string;
  showAnswers: boolean;
  ttsLive: boolean;
}

export function MicroQuizCard({
  index,
  subject,
  grade,
  question,
  expectedAnswer,
  explanation,
  questionType,
  knowledgeKey,
  audioScript,
  audioVoice,
  showAnswers,
  ttsLive,
}: MicroQuizCardProps) {
  const { playSpeech } = useAudioEngine();
  const [answer, setAnswer] = useState("");
  const [checking, setChecking] = useState(false);
  const [hintLoading, setHintLoading] = useState<number | null>(null);
  const [checkResult, setCheckResult] = useState<CheckQuizResponse | null>(null);
  const [hintResult, setHintResult] = useState<HintResponse | null>(null);

  const handleCheck = async () => {
    setChecking(true);
    try {
      const res = await checkLessonQuiz({
        subject,
        question_type: questionType,
        question,
        student_answer: answer,
        expected_answer: expectedAnswer,
      });
      setCheckResult(res);
    } catch (err) {
      toast.error(`检查失败：${(err as Error).message}`);
    } finally {
      setChecking(false);
    }
  };

  const handleHint = async (level: number) => {
    setHintLoading(level);
    try {
      const res = await requestLessonHint({
        subject,
        question_type: questionType,
        question,
        student_attempt: answer,
        hint_level: level,
        grade: `小学${grade}`,
        expected_answer: expectedAnswer,
        knowledge_key: knowledgeKey,
      });
      setHintResult(res);
    } catch (err) {
      toast.error(`获取提示失败：${(err as Error).message}`);
    } finally {
      setHintLoading(null);
    }
  };

  return (
    <div className="rounded-xl border border-slate-200/90 bg-slate-50/50 p-3.5 space-y-2.5">
      <div className="flex items-start gap-2 text-sm font-bold text-slate-900">
        <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-blue-600 text-[11px] text-white mt-0.5">
          {index + 1}
        </span>
        <div className="flex-1 min-w-0">
          <MarkdownView content={question} className="font-semibold text-slate-900" />
        </div>
      </div>

      {audioScript && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-teal-200/70 bg-teal-50/70 px-3 py-2 text-xs">
          <span className="font-semibold text-teal-800 flex items-center gap-1">
            <Volume2 className="h-3.5 w-3.5" /> 听力/听写音频
          </span>
          <Button
            size="sm"
            onClick={() =>
              playSpeech(audioScript, {
                voice: audioVoice || "teacher_bilingual",
                rate: 1.0,
                repeat: 2,
                ttsLive,
              })
            }
          >
            🔊 常速播两遍
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() =>
              playSpeech(audioScript, {
                voice: audioVoice || "teacher_bilingual",
                rate: 0.75,
                repeat: 1,
                ttsLive,
              })
            }
          >
            🐢 慢速听一遍
          </Button>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Input
          value={answer}
          onChange={(e) => setAnswer(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") handleCheck();
          }}
          placeholder={
            subject === "英语" ? "输入拼写或选项 A / B / C" : "输入你的答案..."
          }
          className="flex-1 min-w-[160px] bg-white"
        />
        <Button size="sm" onClick={handleCheck} disabled={checking}>
          <CheckCircle2 className="h-3.5 w-3.5" />
          {checking ? "判题中..." : "检查答案"}
        </Button>
        <Button
          variant="amber"
          size="sm"
          onClick={() => handleHint(1)}
          disabled={hintLoading !== null}
        >
          <Lightbulb className="h-3.5 w-3.5" />
          提示 1
        </Button>
        <Button
          variant="outline"
          size="sm"
          onClick={() => handleHint(2)}
          disabled={hintLoading !== null}
        >
          {subject === "英语" ? "骨架 2" : "🎨 提示 2"}
        </Button>
        <Button
          variant="teal"
          size="sm"
          onClick={() => handleHint(3)}
          disabled={hintLoading !== null}
        >
          <Sparkles className="h-3.5 w-3.5" />
          精讲 3
        </Button>
      </div>

      {showAnswers && (
        <div className="rounded-lg bg-teal-50 border border-teal-200/80 px-3 py-2 text-xs text-teal-900">
          {audioScript && (
            <span className="mr-3">
              🔑 听力原文：<code className="font-mono font-bold">{audioScript}</code>
            </span>
          )}
          <span>
            ✅ 参考答案：<code className="font-mono font-bold">{expectedAnswer}</code>
          </span>
          {explanation && <span className="ml-2 text-teal-700">｜ {explanation}</span>}
        </div>
      )}

      {checkResult && (
        <div
          className={
            checkResult.passed
              ? "rounded-xl border border-green-200 bg-green-50/90 px-3.5 py-2.5 text-xs text-green-900"
              : "rounded-xl border border-amber-200 bg-amber-50/90 px-3.5 py-2.5 text-xs text-amber-900"
          }
        >
          <strong>{checkResult.passed ? "🎉 回答正确！" : "💪 再试一下！"}</strong>{" "}
          {checkResult.feedback}
        </div>
      )}

      {hintResult && (
        <div className="rounded-xl border border-blue-200 bg-blue-50/80 px-3.5 py-2.5 text-xs">
          <MarkdownView
            content={`**${hintResult.hint_title}**：${hintResult.hint_content}${
              hintResult.follow_up_check ? `\n\n> 👉 ${hintResult.follow_up_check}` : ""
            }`}
          />
        </div>
      )}
    </div>
  );
}
