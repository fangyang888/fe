import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  Clapperboard,
  Download,
  Eye,
  EyeOff,
  FileDown,
  Play,
  SlidersHorizontal,
  Square,
  Theater,
  Volume2,
  ZoomIn,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";
import type { EnglishLessonPack, TextbookPageRef } from "@/shared/api/types";
import { seedUnitVocab } from "@/shared/api/vocab";
import { useAudioEngine } from "@/shared/audio/AudioEngineContext";
import { useDialoguePlayer } from "@/shared/audio/useDialoguePlayer";
import { MarkdownView } from "@/shared/components/MarkdownView";
import { useOverlayStore } from "@/shared/stores/useOverlayStore";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import {
  EnglishMemoryStudio,
  PhonicsWordBadges,
  PictographDoodle,
} from "./EnglishMemoryStudio";
import { MicroQuizCard } from "./MicroQuizCard";

interface EnglishLessonViewProps {
  pack: EnglishLessonPack;
  textbookPages: TextbookPageRef[];
  showAnswers: boolean;
  onToggleAnswers: () => void;
  onWatchVideo: () => void;
  onOpenClassroom?: () => void;
  onExportHtml?: () => void;
  ttsLive: boolean;
}

type EnglishSectionKey = "warmup" | "words" | "memory" | "dialogue" | "mistake" | "quiz";

const ENGLISH_SECTIONS: Array<{ key: EnglishSectionKey; label: string }> = [
  { key: "warmup", label: "热身与课本" },
  { key: "words", label: "核心单词卡" },
  { key: "memory", label: "口诀工坊" },
  { key: "dialogue", label: "多角色对话" },
  { key: "mistake", label: "纠错避坑" },
  { key: "quiz", label: "过关微测" },
];

export function EnglishLessonView({
  pack,
  textbookPages,
  showAnswers,
  onToggleAnswers,
  onWatchVideo,
  onOpenClassroom,
  onExportHtml,
  ttsLive,
}: EnglishLessonViewProps) {
  const { studentId, grade, semester } = useProfileStore();
  const openLightbox = useOverlayStore((s) => s.openLightbox);
  const focusMode = useOverlayStore((s) => s.focusMode);
  const [hiddenSections, setHiddenSections] = useState<
    Partial<Record<EnglishSectionKey, boolean>>
  >({});
  const queryClient = useQueryClient();
  const { playSpeech } = useAudioEngine();
  const {
    activeIndex,
    mutedSpeaker,
    setMutedSpeaker,
    playAll,
    stopDialogue,
    isDialoguePlaying,
  } = useDialoguePlayer(ttsLive);

  const L = pack.lesson;
  const words = pack.step2_word_cards || [];
  const turns = pack.step3_dialogue_turns || [];
  const quizzes = pack.step5_micro_quiz || [];
  const speakers = useMemo(
    () => Array.from(new Set(turns.map((t) => t.speaker))),
    [turns]
  );

  const handleSeedUnitVocab = async () => {
    const match = L.unit_title.match(/Unit\s+\d+/i);
    const unitHint = match ? match[0] : "Unit 1";
    try {
      const res = await seedUnitVocab({
        student_id: studentId,
        grade,
        semester,
        unit_hint: unitHint,
      });
      toast.success(`已导入 ${res.count} 个核心单词到艾宾浩斯听写本！`);
      queryClient.invalidateQueries({ queryKey: ["system-info"] });
      queryClient.invalidateQueries({ queryKey: ["vocab-due"] });
    } catch (err) {
      toast.error(`导入失败：${(err as Error).message}`);
    }
  };

  const toggleSection = (key: EnglishSectionKey) =>
    setHiddenSections((prev) => ({ ...prev, [key]: !prev[key] }));
  const hiddenCount = Object.values(hiddenSections).filter(Boolean).length;

  return (
    <div className="space-y-4">
      {/* Hero (auto-compact in focus mode) */}
      <div
        className={cn(
          "rounded-2xl bg-gradient-to-r from-teal-600 via-teal-600 to-blue-600 text-white shadow-md shadow-teal-600/15 transition-all",
          focusMode ? "px-4 py-3" : "p-4 lg:p-5"
        )}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className={focusMode ? "space-y-1" : "space-y-2"}>
            <h2
              className={cn(
                "font-extrabold tracking-tight",
                focusMode ? "text-base" : "text-lg"
              )}
            >
              🔤 {L.unit_title} · {L.section_title}
            </h2>
            {!focusMode && (
              <div className="flex flex-wrap gap-1.5">
                <span className="rounded-full bg-white/20 px-2.5 py-0.5 text-xs font-semibold">
                  {L.grade}
                  {L.semester} · PEP 英语
                </span>
                {L.knowledge_keys.map((k) => (
                  <span
                    key={k}
                    className="rounded-full bg-white/15 px-2.5 py-0.5 text-xs font-medium"
                  >
                    {k}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {onOpenClassroom && (
              <Button variant="default" size="sm" onClick={onOpenClassroom}>
                <Theater className="h-3.5 w-3.5" />
                费曼实况课堂
              </Button>
            )}
            <Button variant="amber" size="sm" onClick={onWatchVideo}>
              <Clapperboard className="h-3.5 w-3.5" />
              看本节动画课
            </Button>
            {onExportHtml && (
              <Button
                size="sm"
                variant="outline"
                onClick={onExportHtml}
                className="border-white/40 bg-white/15 text-white hover:bg-white/25 hover:text-white"
              >
                <FileDown className="h-3.5 w-3.5" />
                离线课件
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              onClick={onToggleAnswers}
              className="border-white/40 bg-white/15 text-white hover:bg-white/25 hover:text-white"
            >
              {showAnswers ? (
                <>
                  <EyeOff className="h-3.5 w-3.5" /> 隐藏答案与脚本
                </>
              ) : (
                <>
                  <Eye className="h-3.5 w-3.5" /> 显示答案与脚本
                </>
              )}
            </Button>
          </div>
        </div>
      </div>

      {/* Classroom Section Visibility Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200/80 bg-white/90 px-3 py-1.5 text-[11.5px]">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1 font-bold text-slate-500 mr-0.5">
            <SlidersHorizontal className="h-3 w-3" />
            模块显隐:
          </span>
          {ENGLISH_SECTIONS.map((sec) => {
            const isHidden = Boolean(hiddenSections[sec.key]);
            return (
              <button
                key={sec.key}
                type="button"
                onClick={() => toggleSection(sec.key)}
                className={cn(
                  "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold transition-colors cursor-pointer",
                  isHidden
                    ? "border-dashed border-slate-300 bg-slate-50 text-slate-400 line-through"
                    : "border-teal-200 bg-teal-50/70 text-teal-700 hover:bg-teal-100/70"
                )}
                title={isHidden ? `点击显示「${sec.label}」` : `点击隐藏「${sec.label}」`}
              >
                {isHidden ? <EyeOff className="h-2.5 w-2.5" /> : <Eye className="h-2.5 w-2.5" />}
                {sec.label}
              </button>
            );
          })}
        </div>
        {hiddenCount > 0 && (
          <button
            type="button"
            onClick={() => setHiddenSections({})}
            className="text-[11px] font-bold text-teal-700 hover:underline cursor-pointer"
          >
            恢复全部显示
          </button>
        )}
      </div>

      {/* Step 1: Warmup */}
      {!hiddenSections.warmup && (
      <Card className="border-amber-200/80 bg-gradient-to-r from-amber-50/80 to-yellow-50/40">
        <CardContent className="flex gap-3.5 p-4">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-amber-100 text-2xl">
            🦉
          </div>
          <div className="flex-1 min-w-0 space-y-1">
            <div className="text-xs font-extrabold text-amber-700">
              ① 情境听音热身
            </div>
            <MarkdownView content={pack.step1_listening_warmup} />
          </div>
        </CardContent>
      </Card>
      )}

      {/* Textbook Pages if available */}
      {!hiddenSections.warmup && textbookPages.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-extrabold text-teal-700">
              📖 PEP 英语课本原页（点击放大）
            </CardTitle>
          </CardHeader>
          <CardContent className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {textbookPages.map((p) => (
              <button
                key={p.page_no}
                type="button"
                onClick={() => openLightbox(p.url, p.label)}
                className="group overflow-hidden rounded-xl border border-slate-200 bg-white hover:border-teal-400 cursor-pointer"
              >
                <img
                  src={p.url}
                  alt={p.label}
                  loading="lazy"
                  className="h-44 w-full object-contain p-1 transition-transform group-hover:scale-[1.03]"
                />
                <div className="flex items-center justify-center gap-1 border-t py-1 text-xs font-semibold text-teal-700">
                  <ZoomIn className="h-3.5 w-3.5" />
                  {p.label}
                </div>
              </button>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Step 2: Word Cards */}
      {!hiddenSections.words && (
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">② 核心单词点读与自然拼读拆词</CardTitle>
          <Button variant="teal" size="sm" onClick={handleSeedUnitVocab}>
            <Download className="h-3.5 w-3.5" />
            一键加入单词听写本
          </Button>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {words.map((w, idx) => (
            <div
              key={`${w.word}-${idx}`}
              className="rounded-xl border border-slate-200/90 bg-slate-50/60 p-3.5 space-y-2 hover:border-teal-300 transition-colors"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-base font-extrabold text-slate-900">
                    {w.word}
                  </div>
                  {w.phonetic && (
                    <div className="text-xs font-mono text-slate-500">
                      {w.phonetic}
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-1">
                  <Button
                    size="sm"
                    onClick={() =>
                      playSpeech(w.word, {
                        voice: "teacher_bilingual",
                        rate: 1.0,
                        ttsLive,
                      })
                    }
                    title="原速点读"
                    className="h-7 px-2"
                  >
                    🔊
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      playSpeech(w.word, {
                        voice: "teacher_bilingual",
                        rate: 0.75,
                        ttsLive,
                      })
                    }
                    title="0.75x 慢速跟读"
                    className="h-7 px-2"
                  >
                    🐢
                  </Button>
                </div>
              </div>
              <div className="text-[13px] font-bold text-slate-700">
                {w.meaning_cn}
              </div>
              <div className="flex items-center justify-between gap-2">
                <PhonicsWordBadges
                  segments={w.phonics_segments}
                  fallbackSplit={w.phonics_split}
                />
                <PictographDoodle kind={w.pictograph_kind} />
              </div>
              {w.memory_hook && (
                <div className="rounded-lg border border-amber-200/80 bg-amber-50/75 px-2.5 py-1.5 text-[11.5px] leading-snug text-amber-900">
                  <span className="font-extrabold text-amber-800">
                    💡 {w.memory_method || "速记法"}：
                  </span>
                  {w.memory_hook}
                </div>
              )}
              {w.example_sentence && (
                <button
                  type="button"
                  onClick={() =>
                    playSpeech(w.example_sentence!, {
                      voice: "narrator_us",
                      rate: 1.0,
                      ttsLive,
                    })
                  }
                  className="flex items-start gap-1.5 text-left text-xs text-slate-500 hover:text-blue-600 cursor-pointer"
                >
                  <Volume2 className="h-3.5 w-3.5 shrink-0 mt-0.5 text-blue-500" />
                  <span>{w.example_sentence}</span>
                </button>
              )}
            </div>
          ))}
        </CardContent>
      </Card>
      )}

      {/* Interactive Phonics Spinner Wheel + Rhythm Chant + 3-Second Grammar Chants */}
      {!hiddenSections.memory && (
      <EnglishMemoryStudio
        wordFamilies={pack.word_families}
        grammarChants={pack.grammar_chants}
        unitRhythmChant={pack.unit_rhythm_chant}
        ttsLive={ttsLive}
      />
      )}

      {/* Step 3: Multi-Role Dialogue */}
      {!hiddenSections.dialogue && (
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">③ 课文多角色对话跟读</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            {isDialoguePlaying ? (
              <Button variant="destructive" size="sm" onClick={stopDialogue}>
                <Square className="h-3.5 w-3.5" /> 停止播放
              </Button>
            ) : (
              <>
                <Button size="sm" onClick={() => playAll(turns, 1.0)}>
                  <Play className="h-3.5 w-3.5" /> 原速连播
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => playAll(turns, 0.75)}
                >
                  🐢 慢速跟读
                </Button>
              </>
            )}

            <Select
              value={mutedSpeaker || "__all__"}
              onValueChange={(v) => setMutedSpeaker(v === "__all__" ? "" : v)}
            >
              <SelectTrigger className="h-8 w-auto min-w-[160px] text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__all__">🎭 全部角色发声</SelectItem>
                {speakers.map((s) => (
                  <SelectItem key={s} value={s}>
                    🎤 静音 {s}（我来配音）
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </CardHeader>

        <CardContent className="space-y-2">
          {turns.map((t, idx) => {
            const isMuted = Boolean(mutedSpeaker && mutedSpeaker === t.speaker);
            const isActive = activeIndex === idx;
            return (
              <div
                key={idx}
                className={cn(
                  "flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 transition-all",
                  isActive
                    ? "border-blue-500 bg-blue-50/90 ring-2 ring-blue-500/20"
                    : isMuted
                      ? "border-amber-300 bg-amber-50/60"
                      : "border-slate-200/80 bg-white"
                )}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={idx % 2 === 0 ? "default" : "green"}>
                    {t.speaker}
                  </Badge>
                  <span className="text-sm font-semibold text-slate-900">
                    {t.text}
                  </span>
                  {isMuted && (
                    <Badge variant="amber">🎤 请你来读这一句</Badge>
                  )}
                </div>
                <div className="flex items-center gap-1">
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-7 px-2"
                    onClick={() =>
                      playSpeech(t.text, {
                        voice: t.voice || "kid_girl",
                        rate: 1.0,
                        ttsLive,
                      })
                    }
                  >
                    🔊
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-7 px-2"
                    onClick={() =>
                      playSpeech(t.text, {
                        voice: t.voice || "kid_girl",
                        rate: 0.75,
                        ttsLive,
                      })
                    }
                  >
                    🐢
                  </Button>
                </div>
              </div>
            );
          })}
        </CardContent>
      </Card>
      )}

      {/* Step 4: Spot the Mistake */}
      {!hiddenSections.mistake && (
      <Card className="border-rose-200/90 bg-rose-50/60">
        <CardHeader className="pb-1">
          <CardTitle className="text-xs font-extrabold text-rose-700">
            ④ 小老师纠错（中式英语 / 拼写避坑）
          </CardTitle>
        </CardHeader>
        <CardContent>
          <MarkdownView content={pack.step4_spot_the_mistake} />
        </CardContent>
      </Card>
      )}

      {/* Step 5: Micro Quiz */}
      {!hiddenSections.quiz && quizzes.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-extrabold text-blue-700">
              ⑤ 过关微测（隐藏听力脚本与答案）
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {quizzes.map((q, idx) => (
              <MicroQuizCard
                key={`${L.lesson_id}-enmq-${q.question_id}-${idx}`}
                index={idx}
                subject="英语"
                grade={grade}
                question={q.prompt}
                expectedAnswer={q.exact_answer || ""}
                questionType={q.question_type}
                knowledgeKey={q.knowledge_keys[0]}
                audioScript={q.audio_script}
                audioVoice={q.audio_voice}
                showAnswers={showAnswers}
                ttsLive={ttsLive}
              />
            ))}
          </CardContent>
        </Card>
      )}

      {/* Chant */}
      <div className="rounded-2xl border border-amber-300/80 bg-gradient-to-r from-amber-50 via-yellow-50 to-orange-50 p-4 text-center">
        <div className="text-[11px] font-extrabold tracking-wider text-amber-700">
          🎯 英语记忆口诀
        </div>
        <div className="mt-1 text-base font-extrabold text-slate-900">
          {pack.memory_chant}
        </div>
      </div>
    </div>
  );
}
