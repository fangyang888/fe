import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  BookMarked,
  Dices,
  Music,
  Play,
  Sparkles,
  Square,
  Volume2,
  Wand2,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { fetchEnglishMemoryKit } from "@/shared/api/lesson";
import type {
  EnglishGrammarChant,
  PhonicsSegment,
  UnitRhythmChant,
  WordFamilyWheel,
} from "@/shared/api/types";
import { useAudioEngine } from "@/shared/audio/AudioEngineContext";

/* ==================== Color-Coded Phonics Chips & Pictograph SVGs ==================== */

const SEGMENT_STYLE: Record<
  PhonicsSegment["kind"],
  { cls: string; badge: string }
> = {
  consonant: {
    cls: "bg-sky-50 text-sky-800 border-sky-200",
    badge: "辅音",
  },
  short_vowel: {
    cls: "bg-amber-100/90 text-amber-900 border-amber-300",
    badge: "元音",
  },
  digraph: {
    cls: "bg-emerald-100/90 text-emerald-900 border-emerald-300 font-black",
    badge: "组合音",
  },
  magic_e: {
    cls: "bg-purple-100/90 text-purple-800 border-purple-300 border-dashed",
    badge: "魔法静音e",
  },
  compound: {
    cls: "bg-indigo-100/90 text-indigo-900 border-indigo-300 font-extrabold",
    badge: "词根积木",
  },
  other: {
    cls: "bg-slate-100 text-slate-600 border-slate-200",
    badge: "分隔",
  },
};

export function PhonicsWordBadges({
  segments,
  fallbackSplit,
}: {
  segments?: PhonicsSegment[];
  fallbackSplit?: string;
}) {
  if (!segments || segments.length === 0) {
    if (!fallbackSplit) return null;
    return (
      <div className="text-xs text-teal-700">
        拼读拆解：
        <code className="rounded bg-teal-50 px-1.5 py-0.5 font-mono font-semibold">
          {fallbackSplit}
        </code>
      </div>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-1" aria-label="自然拼读彩色音块">
      {segments.map((seg, i) => {
        const st = SEGMENT_STYLE[seg.kind] || SEGMENT_STYLE.other;
        const showPlusBefore =
          i > 0 &&
          seg.kind === "compound" &&
          segments[i - 1]?.kind === "compound";
        return (
          <span key={i} className="inline-flex items-center gap-1">
            {showPlusBefore && (
              <span className="text-xs font-extrabold text-indigo-400">+</span>
            )}
            <span
              title={seg.tip || st.badge}
              className={cn(
                "inline-flex items-center rounded-md border px-1.5 py-0.5 font-mono text-xs font-bold leading-none",
                st.cls
              )}
            >
              {seg.text}
              {seg.kind === "magic_e" && (
                <span className="ml-0.5 text-[9px] font-sans opacity-80">✨</span>
              )}
            </span>
          </span>
        );
      })}
    </div>
  );
}

export function PictographDoodle({ kind }: { kind?: string }) {
  if (!kind) return null;

  if (kind === "bed") {
    return (
      <svg
        viewBox="0 0 110 44"
        className="h-9 w-24 shrink-0 rounded-lg border border-amber-200 bg-amber-50/80 p-1"
        aria-label="bed 象形图"
      >
        <rect x="10" y="24" width="90" height="8" rx="3" fill="#f59e0b" />
        <rect x="10" y="8" width="6" height="28" rx="2" fill="#0284c7" />
        <rect x="94" y="12" width="6" height="24" rx="2" fill="#0284c7" />
        <ellipse cx="32" cy="20" rx="12" ry="5" fill="#fde68a" stroke="#d97706" strokeWidth="1.5" />
        <text x="19" y="21" fontSize="14" fontWeight="900" fill="#0369a1">b</text>
        <text x="50" y="22" fontSize="14" fontWeight="900" fill="#b45309">e</text>
        <text x="80" y="21" fontSize="14" fontWeight="900" fill="#0369a1">d</text>
      </svg>
    );
  }
  if (kind === "eye") {
    return (
      <svg
        viewBox="0 0 110 44"
        className="h-9 w-24 shrink-0 rounded-lg border border-sky-200 bg-sky-50/80 p-1"
        aria-label="eye 象形图"
      >
        <circle cx="28" cy="21" r="11" fill="#ffffff" stroke="#0284c7" strokeWidth="2" />
        <circle cx="28" cy="21" r="4" fill="#0f172a" />
        <circle cx="82" cy="21" r="11" fill="#ffffff" stroke="#0284c7" strokeWidth="2" />
        <circle cx="82" cy="21" r="4" fill="#0f172a" />
        <path d="M55 12 L55 30 L50 32" stroke="#f59e0b" strokeWidth="2.5" fill="none" strokeLinecap="round" />
        <text x="23" y="40" fontSize="10" fontWeight="800" fill="#0369a1">e</text>
        <text x="52" y="40" fontSize="10" fontWeight="800" fill="#d97706">y</text>
        <text x="77" y="40" fontSize="10" fontWeight="800" fill="#0369a1">e</text>
      </svg>
    );
  }
  if (kind === "look" || kind === "moon" || kind === "book") {
    const bg = kind === "moon" ? "#1e293b" : "#ecfeff";
    const fill = kind === "moon" ? "#fde047" : "#ffffff";
    const stroke = kind === "moon" ? "#facc15" : "#0891b2";
    return (
      <svg
        viewBox="0 0 110 44"
        className="h-9 w-24 shrink-0 rounded-lg border border-cyan-200 p-0.5"
        style={{ background: bg }}
        aria-label={`${kind} 象形图`}
      >
        <circle cx="42" cy="22" r="11" fill={fill} stroke={stroke} strokeWidth="2" />
        <circle cx="68" cy="22" r="11" fill={fill} stroke={stroke} strokeWidth="2" />
        {kind === "look" && (
          <>
            <circle cx="44" cy="22" r="4" fill="#0f172a" />
            <circle cx="70" cy="22" r="4" fill="#0f172a" />
          </>
        )}
        <text
          x="12"
          y="27"
          fontSize="14"
          fontWeight="900"
          fill={kind === "moon" ? "#f8fafc" : "#0e7490"}
        >
          {kind[0]}
        </text>
        <text
          x="87"
          y="27"
          fontSize="14"
          fontWeight="900"
          fill={kind === "moon" ? "#f8fafc" : "#0e7490"}
        >
          {kind[kind.length - 1]}
        </text>
      </svg>
    );
  }
  if (kind === "banana") {
    return (
      <svg
        viewBox="0 0 110 44"
        className="h-9 w-24 shrink-0 rounded-lg border border-yellow-200 bg-yellow-50/80 p-1"
        aria-label="banana 象形图"
      >
        <path
          d="M16 32 Q55 40 94 12 Q78 24 16 26 Z"
          fill="#facc15"
          stroke="#ca8a04"
          strokeWidth="1.5"
        />
        <text x="18" y="18" fontSize="11" fontWeight="900" fill="#854d0e">
          ba · na · na
        </text>
      </svg>
    );
  }
  return null;
}

/* ==================== Web Audio 0-Cost Metronome Hook ==================== */

function useMetronome(bpm: number) {
  const [running, setRunning] = useState(false);
  const [beatIndex, setBeatIndex] = useState(0);
  const ctxRef = useRef<AudioContext | null>(null);
  const timerRef = useRef<number | null>(null);

  const playClick = useCallback((accent: boolean) => {
    try {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext })
          .webkitAudioContext;
      if (!AudioCtx) return;
      if (!ctxRef.current) {
        ctxRef.current = new AudioCtx();
      }
      const ctx = ctxRef.current;
      if (ctx.state === "suspended") {
        void ctx.resume();
      }
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = accent ? "triangle" : "sine";
      osc.frequency.setValueAtTime(accent ? 880 : 620, ctx.currentTime);
      gain.gain.setValueAtTime(accent ? 0.16 : 0.1, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.08);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.09);
    } catch {
      // Headless/JSDOM environments without Web Audio degrade silently
    }
  }, []);

  const stop = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    setRunning(false);
    setBeatIndex(0);
  }, []);

  const start = useCallback(() => {
    stop();
    setRunning(true);
    let step = 0;
    setBeatIndex(0);
    playClick(true);
    const intervalMs = Math.max(300, Math.round((60 / Math.max(60, bpm)) * 1000));
    timerRef.current = window.setInterval(() => {
      step = (step + 1) % 4;
      setBeatIndex(step);
      playClick(step === 0);
    }, intervalMs);
  }, [bpm, playClick, stop]);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearInterval(timerRef.current);
      if (ctxRef.current) {
        void ctxRef.current.close().catch(() => {});
        ctxRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (running) {
      start();
    }
  }, [bpm]); // eslint-disable-line react-hooks/exhaustive-deps

  return { running, beatIndex, start, stop };
}

/* ==================== Main English Memory Studio Component ==================== */

interface EnglishMemoryStudioProps {
  wordFamilies?: WordFamilyWheel[];
  grammarChants?: EnglishGrammarChant[];
  unitRhythmChant?: UnitRhythmChant | null;
  ttsLive: boolean;
}

export function EnglishMemoryStudio({
  wordFamilies = [],
  grammarChants = [],
  unitRhythmChant,
  ttsLive,
}: EnglishMemoryStudioProps) {
  const { playSpeech } = useAudioEngine();
  const [activeTab, setActiveTab] = useState<"wheel" | "rhythm" | "chants">(
    "wheel"
  );
  const [selectedFamilyIdx, setSelectedFamilyIdx] = useState(0);
  const [selectedItemIdx, setSelectedItemIdx] = useState(0);
  const [showAllChants, setShowAllChants] = useState(false);
  const [bpm, setBpm] = useState(unitRhythmChant?.bpm || 92);

  const metronome = useMetronome(bpm);

  // Stop metronome when leaving rhythm tab
  useEffect(() => {
    if (activeTab !== "rhythm" && metronome.running) {
      metronome.stop();
    }
  }, [activeTab, metronome]);

  const fullKitQuery = useQuery({
    queryKey: ["english-memory-kit-all"],
    queryFn: () => fetchEnglishMemoryKit(),
    enabled: showAllChants || (wordFamilies.length === 0 && grammarChants.length === 0),
    staleTime: 30 * 60 * 1000,
  });

  const effectiveFamilies =
    wordFamilies.length > 0
      ? wordFamilies
      : fullKitQuery.data?.word_families || [];
  const effectiveChants = showAllChants
    ? fullKitQuery.data?.grammar_chants || grammarChants
    : grammarChants.length > 0
      ? grammarChants
      : fullKitQuery.data?.grammar_chants || [];

  const activeFamily = effectiveFamilies[selectedFamilyIdx] || effectiveFamilies[0];
  const activeWordItem =
    activeFamily?.items[selectedItemIdx] || activeFamily?.items[0];

  const handleSpinRandom = () => {
    if (!activeFamily || activeFamily.items.length === 0) return;
    const nextIdx =
      activeFamily.items.length > 1
        ? (selectedItemIdx + 1 + Math.floor(Math.random() * (activeFamily.items.length - 1))) %
          activeFamily.items.length
        : 0;
    setSelectedItemIdx(nextIdx);
    const chosen = activeFamily.items[nextIdx];
    playSpeech(chosen.word, {
      voice: "teacher_bilingual",
      rate: 0.95,
      ttsLive,
    });
  };

  return (
    <Card
      className="border-emerald-200/80 bg-gradient-to-b from-emerald-50/40 via-white to-white"
      data-testid="english-memory-studio"
    >
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2 w-full">
          <CardTitle className="flex items-center gap-2 text-sm font-extrabold text-emerald-900">
            <Wand2 className="h-4 w-4 text-emerald-600" />
            <span>🎵 英语秒记口诀工坊（自然拼读转盘 · 拍手童谣 · 3秒语法顺口溜）</span>
          </CardTitle>

          <div className="inline-flex rounded-xl border border-emerald-200 bg-white p-0.5">
            <button
              type="button"
              onClick={() => setActiveTab("wheel")}
              className={cn(
                "rounded-lg px-2.5 py-1 text-xs font-bold transition-colors cursor-pointer",
                activeTab === "wheel"
                  ? "bg-emerald-600 text-white shadow-2xs"
                  : "text-slate-600 hover:text-emerald-700"
              )}
            >
              🎡 词族转盘
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("rhythm")}
              className={cn(
                "rounded-lg px-2.5 py-1 text-xs font-bold transition-colors cursor-pointer",
                activeTab === "rhythm"
                  ? "bg-teal-600 text-white shadow-2xs"
                  : "text-slate-600 hover:text-teal-700"
              )}
            >
              🥁 拍手节奏谣
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("chants")}
              className={cn(
                "rounded-lg px-2.5 py-1 text-xs font-bold transition-colors cursor-pointer",
                activeTab === "chants"
                  ? "bg-amber-500 text-white shadow-2xs"
                  : "text-slate-600 hover:text-amber-700"
              )}
            >
              ⚡ 3秒语法口诀 ({effectiveChants.length})
            </button>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {/* TAB 1: Word Family Spinner Wheel */}
        {activeTab === "wheel" && activeFamily && (
          <div className="space-y-3">
            {/* Family selector chips */}
            <div className="flex flex-wrap items-center gap-1.5">
              {effectiveFamilies.map((fam, idx) => (
                <button
                  key={fam.family_id}
                  type="button"
                  onClick={() => {
                    setSelectedFamilyIdx(idx);
                    setSelectedItemIdx(0);
                  }}
                  className={cn(
                    "rounded-full border px-3 py-1 text-xs font-extrabold transition-all cursor-pointer",
                    idx === selectedFamilyIdx
                      ? "border-emerald-500 bg-emerald-600 text-white shadow-xs"
                      : "border-slate-200 bg-white text-slate-700 hover:border-emerald-300 hover:bg-emerald-50"
                  )}
                >
                  {fam.rime} 家族
                </button>
              ))}
              <Badge variant="secondary" className="text-[11px]">
                {activeFamily.sound_hint}
              </Badge>
            </div>

            {/* Interactive Spinner Board */}
            <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
              <div className="md:col-span-5 rounded-2xl border border-emerald-200 bg-gradient-to-br from-emerald-50 to-teal-50/70 p-4 flex flex-col items-center justify-center text-center gap-2.5">
                <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-700">
                  点首字母转盘 · 一招记一串
                </div>
                {activeWordItem && (
                  <div className="flex items-center justify-center gap-1.5 text-3xl font-black tracking-tight">
                    <span className="rounded-xl bg-sky-600 px-3 py-1.5 text-white shadow-sm">
                      {activeWordItem.onset}
                    </span>
                    <span className="text-slate-400 text-xl">+</span>
                    <span className="rounded-xl bg-amber-400 px-3 py-1.5 text-slate-900 shadow-sm">
                      {activeFamily.rime.replace(/^-/, "")}
                    </span>
                  </div>
                )}
                {activeWordItem && (
                  <div className="text-sm font-extrabold text-slate-800">
                    = <span className="text-emerald-700 text-base">{activeWordItem.word}</span>{" "}
                    （{activeWordItem.meaning_cn}）
                  </div>
                )}
                <div className="flex flex-wrap justify-center gap-2 pt-1">
                  <Button
                    size="sm"
                    variant="teal"
                    onClick={handleSpinRandom}
                    className="h-8 text-xs"
                  >
                    <Dices className="h-3.5 w-3.5" />
                    转一下并朗读
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      playSpeech(
                        activeFamily.items.map((it) => it.word).join(", "),
                        { voice: "teacher_bilingual", rate: 0.88, ttsLive }
                      )
                    }
                    className="h-8 text-xs"
                  >
                    <Volume2 className="h-3.5 w-3.5" />
                    押韵连读全家
                  </Button>
                </div>
              </div>

              {/* Onset Tiles */}
              <div className="md:col-span-7 space-y-2.5">
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {activeFamily.items.map((it, i) => {
                    const active = i === selectedItemIdx;
                    return (
                      <button
                        key={it.word}
                        type="button"
                        onClick={() => {
                          setSelectedItemIdx(i);
                          playSpeech(it.word, {
                            voice: "teacher_bilingual",
                            rate: 0.95,
                            ttsLive,
                          });
                        }}
                        className={cn(
                          "rounded-xl border p-2.5 text-left transition-all cursor-pointer",
                          active
                            ? "border-emerald-500 bg-emerald-50 ring-2 ring-emerald-400/30"
                            : "border-slate-200 bg-white hover:border-emerald-300"
                        )}
                      >
                        <div className="flex items-center justify-between">
                          <span className="text-sm font-extrabold text-slate-900">
                            <span className="text-sky-600">{it.onset}</span>
                            <span className="text-amber-600">
                              {activeFamily.rime.replace(/^-/, "")}
                            </span>
                          </span>
                          <Volume2 className="h-3.5 w-3.5 text-emerald-600" />
                        </div>
                        <div className="mt-0.5 text-xs text-slate-600">{it.meaning_cn}</div>
                      </button>
                    );
                  })}
                </div>
                <div className="rounded-xl border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-amber-900">
                  🎵 <strong>押韵串联口诀：</strong> {activeFamily.chant}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: Unit Bilingual Rhythm Chant + Web Audio Metronome */}
        {activeTab === "rhythm" && unitRhythmChant && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-teal-200 bg-teal-50/60 px-3.5 py-2.5">
              <div className="flex items-center gap-2">
                <Music className="h-4 w-4 text-teal-700" />
                <span className="text-xs font-extrabold text-teal-900">
                  {unitRhythmChant.title}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {/* 4-Beat visual indicator */}
                <div className="flex items-center gap-1 mr-1" aria-label="节拍指示灯">
                  {[0, 1, 2, 3].map((b) => (
                    <span
                      key={b}
                      className={cn(
                        "h-2.5 w-2.5 rounded-full transition-transform",
                        metronome.running && metronome.beatIndex === b
                          ? b === 0
                            ? "bg-rose-500 scale-125"
                            : "bg-teal-500 scale-125"
                          : "bg-slate-300"
                      )}
                    />
                  ))}
                </div>

                {[80, 92, 105].map((speed) => (
                  <button
                    key={speed}
                    type="button"
                    onClick={() => setBpm(speed)}
                    className={cn(
                      "rounded-md border px-2 py-0.5 text-[11px] font-bold cursor-pointer",
                      bpm === speed
                        ? "border-teal-600 bg-teal-600 text-white"
                        : "border-slate-200 bg-white text-slate-600"
                    )}
                  >
                    {speed} BPM
                  </button>
                ))}

                <Button
                  size="sm"
                  variant={metronome.running ? "destructive" : "teal"}
                  onClick={metronome.running ? metronome.stop : metronome.start}
                  className="h-7 text-xs"
                >
                  {metronome.running ? (
                    <>
                      <Square className="h-3 w-3" /> 停节拍
                    </>
                  ) : (
                    <>
                      <Play className="h-3 w-3" /> 开拍手节拍器
                    </>
                  )}
                </Button>

                <Button
                  size="sm"
                  variant="default"
                  onClick={() =>
                    playSpeech(unitRhythmChant.full_tts_text, {
                      voice: "kid_girl",
                      rate: 0.95,
                      ttsLive,
                    })
                  }
                  className="h-7 text-xs"
                >
                  <Volume2 className="h-3 w-3" /> 整首领读
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    playSpeech(unitRhythmChant.full_tts_text, {
                      voice: "kid_girl",
                      rate: 0.75,
                      ttsLive,
                    })
                  }
                  className="h-7 text-xs"
                >
                  🐢 慢速跟读
                </Button>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {unitRhythmChant.lines.map((line, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() =>
                    playSpeech(line.en, {
                      voice: "kid_girl",
                      rate: 0.92,
                      ttsLive,
                    })
                  }
                  className={cn(
                    "rounded-xl border p-3 text-left transition-all cursor-pointer",
                    metronome.running && metronome.beatIndex === idx
                      ? "border-teal-500 bg-teal-50/90 shadow-xs"
                      : "border-slate-200 bg-white hover:border-teal-300"
                  )}
                >
                  <div className="flex items-center justify-between text-[11px] font-bold text-teal-700">
                    <span>第 {idx + 1} 拍 · {line.beats}</span>
                    <Volume2 className="h-3.5 w-3.5 text-teal-600" />
                  </div>
                  <div className="mt-1 text-sm font-extrabold text-slate-900">
                    {line.en}
                  </div>
                  <div className="mt-0.5 text-xs text-slate-600">{line.cn}</div>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* TAB 3: Elementary 3-Second Grammar Chants */}
        {activeTab === "chants" && (
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="text-slate-600">
                ✨ 精选人教版 PEP 小学高频语法顺口溜，3 秒记住易错考点！
              </span>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setShowAllChants((v) => !v)}
                className="h-7 text-xs"
              >
                <BookMarked className="h-3.5 w-3.5" />
                {showAllChants ? "仅看本课匹配口诀" : "展开小学全部 12 首语法口诀"}
              </Button>
            </div>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {effectiveChants.map((ch) => (
                <div
                  key={ch.chant_id}
                  className="rounded-xl border border-amber-200/90 bg-gradient-to-br from-amber-50/60 to-white p-3.5 space-y-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-sm font-extrabold text-slate-900">
                        {ch.title}
                      </div>
                      <Badge variant="amber" className="mt-1 text-[10.5px]">
                        <Sparkles className="h-2.5 w-2.5 mr-1" />
                        公式：{ch.formula}
                      </Badge>
                    </div>
                    {ch.tts_text && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          playSpeech(ch.tts_text, {
                            voice: "teacher_bilingual",
                            rate: 0.9,
                            ttsLive,
                          })
                        }
                        className="h-7 px-2 text-xs shrink-0"
                        title="听例句读音"
                      >
                        <Volume2 className="h-3.5 w-3.5 text-blue-600" />
                        听例句
                      </Button>
                    )}
                  </div>

                  <div className="rounded-lg bg-white/90 border border-amber-100 p-2.5 space-y-1">
                    {ch.rhyme_lines.map((ln, i) => (
                      <div key={i} className="text-xs font-bold text-slate-800 leading-relaxed">
                        🎵 {ln}
                      </div>
                    ))}
                  </div>

                  {ch.examples.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {ch.examples.map((ex, i) => (
                        <span
                          key={i}
                          className="rounded-md bg-blue-50 border border-blue-100 px-2 py-0.5 text-[11px] font-medium text-blue-800"
                        >
                          {ex}
                        </span>
                      ))}
                    </div>
                  )}

                  {ch.pitfall_warning && (
                    <div className="flex items-start gap-1.5 rounded-lg bg-rose-50/80 border border-rose-200/70 px-2.5 py-1.5 text-[11px] text-rose-800">
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-rose-600" />
                      <span>
                        <strong>避坑：</strong>
                        {ch.pitfall_warning}
                      </span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
