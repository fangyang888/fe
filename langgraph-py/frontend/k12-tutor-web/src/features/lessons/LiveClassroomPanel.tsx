import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  FileDown,
  FlaskConical,
  Loader2,
  Mic,
  Send,
  Sparkles,
  Square,
  Trophy,
  Volume2,
  VolumeX,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  downloadLessonPptx,
  startClassroom,
  submitClassroomTurn,
} from "@/shared/api/classroom";
import type {
  ClassroomMessage,
  ClassroomTurnResult,
  SubjectId,
} from "@/shared/api/types";
import { useAudioEngine } from "@/shared/audio/AudioEngineContext";
import { InteractiveLabCard } from "@/shared/components/InteractiveLabCard";
import { MarkdownView } from "@/shared/components/MarkdownView";

interface LiveClassroomPanelProps {
  studentId: string;
  subject: SubjectId;
  grade: string;
  semester: string;
  lessonId: string;
  ttsLive: boolean;
  onExit: () => void;
}

function CharacterAvatar({
  speakerId,
  mood,
}: {
  speakerId: string;
  mood: string;
}) {
  if (speakerId === "owl_teacher") {
    return (
      <div className="flex flex-col items-center gap-1">
        <div
          className={`flex h-13 w-13 items-center justify-center rounded-2xl border-2 text-2xl shadow-sm transition-transform ${
            mood === "cheer"
              ? "border-amber-400 bg-amber-50 scale-105"
              : "border-blue-300 bg-blue-50"
          }`}
        >
          🦉
        </div>
        <span className="text-[11px] font-bold text-blue-800">猫头鹰博士</span>
      </div>
    );
  }
  if (speakerId === "xueba_peer") {
    return (
      <div className="flex flex-col items-center gap-1">
        <div className="flex h-13 w-13 items-center justify-center rounded-2xl border-2 border-indigo-300 bg-indigo-50 text-2xl shadow-sm">
          🦊✨
        </div>
        <span className="text-[11px] font-bold text-indigo-800">学霸同桌</span>
      </div>
    );
  }
  if (speakerId === "xiaomihu") {
    const face =
      mood === "lightbulb" || mood === "cheer"
        ? "💡😄"
        : mood === "confused"
          ? "🐻🤔"
          : "🐻";
    return (
      <div className="flex flex-col items-center gap-1">
        <div
          className={`flex h-13 w-13 items-center justify-center rounded-2xl border-2 text-2xl shadow-sm transition-transform ${
            mood === "lightbulb"
              ? "border-teal-400 bg-teal-50 scale-105"
              : "border-amber-300 bg-amber-50"
          }`}
        >
          {face}
        </div>
        <span className="text-[11px] font-bold text-amber-800">小迷糊同桌</span>
      </div>
    );
  }
  return (
    <div className="flex h-9 w-9 items-center justify-center rounded-full bg-blue-600 text-sm text-white font-bold">
      我
    </div>
  );
}

export function LiveClassroomPanel({
  studentId,
  subject,
  grade,
  semester,
  lessonId,
  ttsLive,
  onExit,
}: LiveClassroomPanelProps) {
  const { playSpeech, stopAll } = useAudioEngine();
  const queryClient = useQueryClient();
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [exportingPptx, setExportingPptx] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [showStageLab, setShowStageLab] = useState(true);
  const [recording, setRecording] = useState(false);
  const [state, setState] = useState<ClassroomTurnResult | null>(null);
  const [timeline, setTimeline] = useState<ClassroomMessage[]>([]);
  const [explanation, setExplanation] = useState("");
  const mediaRecRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const playSeqRef = useRef(0);

  const voiceForSpeaker = (speakerId: string): string => {
    if (speakerId === "xiaomihu") return "kid_boy";
    if (speakerId === "xueba_peer") return "kid_girl";
    return "teacher_bilingual";
  };

  const playMessagesInSequence = useCallback(
    async (msgs: ClassroomMessage[]) => {
      if (!autoSpeak || msgs.length === 0) return;
      const mySeq = ++playSeqRef.current;
      for (const m of msgs) {
        if (playSeqRef.current !== mySeq) break;
        if (m.speaker_id === "student" || !m.text.trim()) continue;
        await playSpeech(m.text.replace(/\*\*/g, ""), {
          voice: voiceForSpeaker(m.speaker_id),
          rate: 1.0,
          ttsLive,
        });
      }
    },
    [autoSpeak, playSpeech, ttsLive]
  );

  useEffect(() => {
    let active = true;
    setLoading(true);
    startClassroom({
      student_id: studentId,
      subject,
      grade,
      semester,
      lesson_id: lessonId,
      synthesize_audio: ttsLive,
    })
      .then((res) => {
        if (!active) return;
        setState(res);
        setTimeline(res.messages);
        if (res.auto_play_queue !== false) {
          void playMessagesInSequence(res.messages);
        }
      })
      .catch((err) => {
        if (!active) return;
        toast.error(`开启费曼实况课堂失败：${(err as Error).message}`);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      playSeqRef.current += 1;
      stopAll();
    };
  }, [studentId, subject, grade, semester, lessonId, ttsLive, stopAll]);

  const handleTeachXiaoMiHu = async (opts?: {
    overrideText?: string;
    audioBase64?: string;
    audioFormat?: string;
  }) => {
    if (!state) return;
    const text = (opts?.overrideText ?? explanation).trim();
    const audioB64 = opts?.audioBase64 || "";
    if (!text && !audioB64) return;
    setSubmitting(true);
    stopAll();

    const optimisticId = `stu_${Date.now()}`;
    const studentMsg: ClassroomMessage = {
      msg_id: optimisticId,
      speaker_id: "student",
      speaker_name: audioB64 ? "🎙️ 我（语音小老师）" : "我（小老师）",
      mood: "explain",
      text: text || "🎙️ 正在识别你的语音讲解...",
      spotlight: "",
      audio_cache_key: "",
    };
    setTimeline((prev) => [...prev, studentMsg]);
    if (!audioB64) setExplanation("");

    try {
      const next = await submitClassroomTurn({
        session_id: state.session_id,
        student_id: studentId,
        explanation: text || undefined,
        audio_base64: audioB64 || undefined,
        audio_format: opts?.audioFormat,
        synthesize_audio: ttsLive,
      });
      setState(next);
      setTimeline((prev) => {
        const updated = prev.map((m) =>
          m.msg_id === optimisticId && next.transcribed_explanation
            ? { ...m, text: next.transcribed_explanation }
            : m
        );
        return [...updated, ...next.messages];
      });
      if (next.resolved) {
        toast.success("🎉 恭喜通关费曼小老师挑战！+20 XP & ⭐⭐");
        queryClient.invalidateQueries({ queryKey: ["system-info"] });
      }
      void playMessagesInSequence(next.messages);
    } catch (err) {
      toast.error(`互动提交失败：${(err as Error).message}`);
    } finally {
      setSubmitting(false);
    }
  };

  const toggleVoiceExplain = async () => {
    if (recording && mediaRecRef.current) {
      mediaRecRef.current.stop();
      setRecording(false);
      return;
    }
    if (
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      toast.info("当前浏览器不支持麦克风录音，可直接输入文字或点击启发词教小迷糊！");
      return;
    }
    try {
      stopAll();
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      chunksRef.current = [];
      rec.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, {
          type: rec.mimeType || "audio/webm",
        });
        const reader = new FileReader();
        reader.onload = () => {
          void handleTeachXiaoMiHu({
            audioBase64: String(reader.result || ""),
            audioFormat: "webm",
          });
        };
        reader.readAsDataURL(blob);
      };
      rec.start();
      mediaRecRef.current = rec;
      setRecording(true);
    } catch {
      toast.error("无法访问麦克风，请允许浏览器麦克风权限后重试。");
    }
  };

  const handleExportPptx = async () => {
    setExportingPptx(true);
    try {
      await downloadLessonPptx({
        student_id: studentId,
        subject,
        grade,
        semester,
        lesson_id: state?.lesson_id || lessonId,
        filename: `${state?.section_title || "k12_lesson"}_互动课件.pptx`,
      });
      toast.success("📊 已导出可编辑 PPTX 课件（PowerPoint / WPS / Keynote 均可打开）！");
    } catch (err) {
      toast.error(`导出 PPTX 失败：${(err as Error).message}`);
    } finally {
      setExportingPptx(false);
    }
  };

  const latestOwlMood =
    [...timeline].reverse().find((m) => m.speaker_id === "owl_teacher")?.mood ||
    "happy";
  const latestXmhMood =
    [...timeline].reverse().find((m) => m.speaker_id === "xiaomihu")?.mood ||
    "confused";
  const hasXuebaSpoken = timeline.some((m) => m.speaker_id === "xueba_peer");
  const latestSpotlight =
    [...timeline].reverse().find((m) => m.spotlight)?.spotlight ||
    state?.misconception_board ||
    "";
  const hasStageLab = Boolean(state?.stage_lab_key && subject !== "英语");

  return (
    <Card className="border-blue-200/90 shadow-sm overflow-hidden">
      <CardHeader className="bg-gradient-to-r from-indigo-600 via-blue-600 to-teal-600 text-white py-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2 w-full">
          <div className="flex items-center gap-2.5">
            <Button
              size="sm"
              variant="outline"
              onClick={onExit}
              className="border-white/40 bg-white/15 text-white hover:bg-white/25 hover:text-white h-8"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              返回标准微课
            </Button>
            <div>
              <CardTitle className="text-sm font-extrabold text-white">
                🎭 费曼实况课堂：{state?.lesson_title || "加载中..."}
              </CardTitle>
              <div className="text-[11px] text-white/85">
                开口说话或边拖实验边讲，帮爱犯错的小迷糊把这道题彻底搞懂！
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setAutoSpeak((v) => {
                  if (v) stopAll();
                  return !v;
                });
              }}
              className="border-white/40 bg-white/15 text-white hover:bg-white/25 hover:text-white h-7 text-[11px]"
              title="开启后 AI 老师与同桌的新发言将自动依次播报"
            >
              {autoSpeak ? (
                <>
                  <Volume2 className="h-3.5 w-3.5" />
                  自动语音接力：开
                </>
              ) : (
                <>
                  <VolumeX className="h-3.5 w-3.5" />
                  自动语音接力：关
                </>
              )}
            </Button>

            {hasStageLab && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => setShowStageLab((v) => !v)}
                className="border-white/40 bg-white/15 text-white hover:bg-white/25 hover:text-white h-7 text-[11px]"
              >
                <FlaskConical className="h-3.5 w-3.5" />
                {showStageLab ? "收起联动实验台" : "展开联动实验台"}
              </Button>
            )}

            <Button
              size="sm"
              variant="outline"
              disabled={exportingPptx}
              onClick={handleExportPptx}
              className="border-white/40 bg-white/15 text-white hover:bg-white/25 hover:text-white h-7 text-[11px]"
            >
              {exportingPptx ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <FileDown className="h-3.5 w-3.5" />
              )}
              导出 PPTX
            </Button>

            {state?.resolved && (
              <Badge className="bg-amber-400 text-slate-900 font-extrabold">
                <Trophy className="h-3 w-3 mr-1" />
                费曼小老师已通关！
              </Badge>
            )}
          </div>
        </div>
      </CardHeader>

      <CardContent className="p-4 space-y-4">
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500">
            <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
            猫头鹰博士、小迷糊与学霸同桌正在走上讲台...
          </div>
        ) : (
          <>
            {/* Multi-agent Stage Spotlight */}
            <div className="rounded-2xl border border-slate-200 bg-gradient-to-r from-blue-50/70 via-white to-amber-50/70 p-4 flex flex-col sm:flex-row items-center justify-between gap-4">
              <CharacterAvatar speakerId="owl_teacher" mood={latestOwlMood} />
              <div className="flex-1 text-center space-y-1.5 px-2">
                <div className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-extrabold text-amber-800">
                  <Sparkles className="h-3 w-3" />
                  黑板聚光灯 · 小迷糊的错解现场
                </div>
                <div className="rounded-xl border border-dashed border-amber-300 bg-white px-3.5 py-2.5 text-xs font-bold text-slate-800 shadow-2xs">
                  {latestSpotlight}
                </div>
              </div>
              <div className="flex items-center gap-3">
                <CharacterAvatar speakerId="xiaomihu" mood={latestXmhMood} />
                {hasXuebaSpoken && (
                  <CharacterAvatar speakerId="xueba_peer" mood="lightbulb" />
                )}
              </div>
            </div>

            {/* Stage + Dialogue unified layout when math interactive lab is active */}
            <div
              className={
                hasStageLab && showStageLab
                  ? "grid grid-cols-1 xl:grid-cols-12 gap-4 items-start"
                  : "space-y-4"
              }
            >
              {hasStageLab && showStageLab && state?.stage_lab_key && (
                <div className="xl:col-span-6">
                  <InteractiveLabCard
                    knowledgeKey={state.stage_lab_key}
                    knowledgeKeys={state.knowledge_keys}
                    unitTitle={state.unit_title}
                    title={state.section_title || state.lesson_title}
                    grade={grade}
                  />
                </div>
              )}

              <div
                className={
                  hasStageLab && showStageLab
                    ? "xl:col-span-6 space-y-3"
                    : "space-y-3"
                }
              >
                {/* Classroom dialogue stream */}
                <div className="space-y-3 max-h-[400px] overflow-y-auto pr-1">
                  {timeline.map((msg) => {
                    const isStudent = msg.speaker_id === "student";
                    const isXmh = msg.speaker_id === "xiaomihu";
                    const isXueba = msg.speaker_id === "xueba_peer";
                    return (
                      <div
                        key={msg.msg_id}
                        className={`flex gap-2.5 ${isStudent ? "justify-end" : "justify-start"}`}
                      >
                        <div
                          className={`max-w-[88%] rounded-2xl px-3.5 py-2.5 text-xs space-y-1.5 ${
                            isStudent
                              ? "bg-blue-600 text-white rounded-tr-sm"
                              : isXmh
                                ? "border border-amber-200 bg-amber-50/80 text-slate-800 rounded-tl-sm"
                                : isXueba
                                  ? "border border-indigo-200 bg-indigo-50/80 text-slate-800 rounded-tl-sm"
                                  : "border border-blue-200 bg-blue-50/70 text-slate-800 rounded-tl-sm"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span
                              className={`text-[11px] font-extrabold ${
                                isStudent
                                  ? "text-blue-100"
                                  : isXmh
                                    ? "text-amber-800"
                                    : isXueba
                                      ? "text-indigo-800"
                                      : "text-blue-800"
                              }`}
                            >
                              {isXueba ? "🦊 " : ""}
                              {msg.speaker_name}
                            </span>
                            {!isStudent && (
                              <button
                                type="button"
                                onClick={() =>
                                  playSpeech(msg.text.replace(/\*\*/g, ""), {
                                    voice: voiceForSpeaker(msg.speaker_id),
                                    rate: 1.0,
                                    ttsLive,
                                  })
                                }
                                className="inline-flex items-center gap-0.5 text-[10.5px] text-slate-500 hover:text-blue-700 cursor-pointer"
                              >
                                <Volume2 className="h-3 w-3" />
                                朗读
                              </button>
                            )}
                          </div>
                          {isStudent ? (
                            <div>{msg.text}</div>
                          ) : (
                            <MarkdownView content={msg.text} />
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Quick help chips */}
                {state &&
                  !state.resolved &&
                  state.quick_help_chips.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] font-semibold text-slate-500">
                        💡 启发词参考（可点选或直接开口说）：
                      </span>
                      {state.quick_help_chips.map((c) => (
                        <button
                          key={c}
                          type="button"
                          disabled={submitting}
                          onClick={() =>
                            handleTeachXiaoMiHu({ overrideText: c })
                          }
                          className="rounded-full border border-teal-200 bg-teal-50/80 px-2.5 py-1 text-[11px] font-semibold text-teal-800 hover:bg-teal-100 cursor-pointer"
                        >
                          {c}
                        </button>
                      ))}
                    </div>
                  )}

                {/* Student teacher input: Voice PTT + Text */}
                {!state?.resolved ? (
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button
                      size="sm"
                      variant={recording ? "destructive" : "amber"}
                      disabled={submitting}
                      onClick={toggleVoiceExplain}
                      title="点击开始录音，讲完再点一次自动转写提交（小学生免打字）"
                    >
                      {recording ? (
                        <>
                          <Square className="h-3.5 w-3.5" /> 停止并讲解
                        </>
                      ) : (
                        <>
                          <Mic className="h-3.5 w-3.5" /> 语音当小老师
                        </>
                      )}
                    </Button>
                    <Input
                      value={explanation}
                      onChange={(e) => setExplanation(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") handleTeachXiaoMiHu();
                      }}
                      placeholder="或者打字用大白话教小迷糊：他错在哪、应该怎么想..."
                      className="flex-1 min-w-[180px] text-xs"
                    />
                    <Button
                      variant="teal"
                      size="sm"
                      onClick={() => handleTeachXiaoMiHu()}
                      disabled={submitting || !explanation.trim()}
                    >
                      {submitting ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Send className="h-3.5 w-3.5" />
                      )}
                      教教小迷糊
                    </Button>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-teal-200 bg-teal-50/80 px-4 py-3 text-xs text-teal-900">
                    <span>
                      🌟 太棒了！你成功把这道易错题讲通了——能教懂别人，才算真正掌握！
                    </span>
                    <Button size="sm" variant="outline" onClick={onExit}>
                      返回微课继续过关微测
                    </Button>
                  </div>
                )}
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
