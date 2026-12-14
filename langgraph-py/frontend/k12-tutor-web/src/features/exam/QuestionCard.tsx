import { Volume2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import type { ExamQuestion, K12QuestionType } from "@/shared/api/types";
import { useAudioEngine } from "@/shared/audio/AudioEngineContext";
import { DiagramRenderer } from "@/shared/components/diagrams/DiagramRenderer";

const QUESTION_TYPE_LABELS: Record<K12QuestionType, string> = {
  choice: "选择题",
  listening_choice: "🎧 听力选择",
  dictation: "🎧 听音拼写",
  sentence_order: "🧩 连词成句",
  fill_blank: "填空题",
  calculation: "计算题",
  word_problem: "应用题（4 步采分）",
  reading_writing: "阅读与写话",
};

function parseChoiceOptions(prompt: string): { key: string; text: string }[] {
  const regex = /([A-D])[.、]\s*([^\sA-D][^\n]*?)(?=\s+[A-D][.、]|$)/g;
  const matches = Array.from(String(prompt || "").matchAll(regex));
  if (matches.length < 2) return [];
  return matches.map((m) => ({ key: m[1], text: m[2].trim() }));
}

interface QuestionCardProps {
  question: ExamQuestion;
  subject: string;
  value: string;
  onChange: (value: string) => void;
  ttsLive: boolean;
}

export function QuestionCard({
  question: q,
  subject,
  value,
  onChange,
  ttsLive,
}: QuestionCardProps) {
  const { playSpeech } = useAudioEngine();
  const isMultiLine =
    q.question_type === "word_problem" || q.question_type === "reading_writing";
  const choiceOpts =
    q.question_type === "choice" || q.question_type === "listening_choice"
      ? parseChoiceOptions(q.prompt)
      : [];
  const hasDiagram = Boolean(q.visual_diagram && q.visual_diagram.kind);

  return (
    <div className="rounded-xl border border-slate-200/90 bg-slate-50/40 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-sm font-extrabold text-slate-900">
            第 {q.seq_no} 题
          </span>
          <Badge variant="default">
            {QUESTION_TYPE_LABELS[q.question_type] || q.question_type}
          </Badge>
          {q.require_unit && (
            <Badge variant="amber">需带单位：{q.require_unit}</Badge>
          )}
          {q.knowledge_keys.map((k) => (
            <Badge key={k} variant="secondary">
              {k}
            </Badge>
          ))}
        </div>
        <span className="text-xs font-extrabold text-blue-600">
          {q.max_score} 分
        </span>
      </div>

      <div
        className={cn(
          "grid grid-cols-1 gap-4 items-start",
          hasDiagram && "md:grid-cols-[minmax(0,1fr)_270px]"
        )}
      >
        <div className="space-y-3 min-w-0">
          {q.audio_script && (
            <div className="flex flex-wrap items-center gap-2 rounded-lg border border-teal-200/80 bg-teal-50/70 px-3 py-2 text-xs">
              <span className="font-semibold text-teal-800 flex items-center gap-1">
                <Volume2 className="h-3.5 w-3.5" />
                听力/听写音频（作答前隐藏原文）
              </span>
              <Button
                type="button"
                size="sm"
                onClick={() =>
                  playSpeech(q.audio_script!, {
                    voice: q.audio_voice || "teacher_bilingual",
                    rate: 1.0,
                    repeat: q.audio_repeat || 2,
                    ttsLive,
                  })
                }
              >
                🔊 常速播放
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() =>
                  playSpeech(q.audio_script!, {
                    voice: q.audio_voice || "teacher_bilingual",
                    rate: 0.75,
                    repeat: 1,
                    ttsLive,
                  })
                }
              >
                🐢 0.75x 慢速
              </Button>
            </div>
          )}

          <div className="text-[14px] font-semibold leading-relaxed text-slate-900 whitespace-pre-wrap">
            {q.prompt}
          </div>

          {choiceOpts.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {choiceOpts.map((opt) => {
                const selected = value.trim().toUpperCase() === opt.key;
                return (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => onChange(opt.key)}
                    className={cn(
                      "rounded-xl border px-3.5 py-2 text-xs font-bold transition-all cursor-pointer",
                      selected
                        ? "border-blue-600 bg-blue-600 text-white shadow-xs"
                        : "border-slate-200 bg-white text-slate-700 hover:border-blue-300 hover:bg-blue-50"
                    )}
                  >
                    {opt.key}. {opt.text}
                  </button>
                );
              })}
            </div>
          )}

          {isMultiLine ? (
            <Textarea
              value={value}
              onChange={(e) => onChange(e.target.value)}
              rows={3}
              className="bg-white"
              placeholder={
                subject === "英语"
                  ? "请用 1~2 句规范英文作答（注意句首大写和标点）"
                  : "请写出完整算式、计算过程、单位与“答：……”"
              }
            />
          ) : (
            <Input
              value={value}
              onChange={(e) => onChange(e.target.value)}
              className="bg-white"
              placeholder={
                choiceOpts.length
                  ? "点击上方选项按钮，或直接输入 A / B / C"
                  : subject === "英语"
                    ? "输入英文单词或完整句子"
                    : "输入你的答案（如 1/2、20厘米）"
              }
            />
          )}
        </div>

        {hasDiagram && (
          <div className="flex flex-col items-center rounded-xl border border-slate-200/80 bg-white p-2.5">
            <DiagramRenderer spec={q.visual_diagram} mode="question" />
            <div className="mt-1 text-[11px] font-medium text-slate-400">
              🎨 题目示意图（不泄露答案）
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
