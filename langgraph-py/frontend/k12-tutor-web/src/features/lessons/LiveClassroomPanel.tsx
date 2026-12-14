import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Loader2,
  Send,
  Sparkles,
  Trophy,
  Volume2,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { startClassroom, submitClassroomTurn } from "@/shared/api/classroom";
import type {
  ClassroomMessage,
  ClassroomTurnResult,
  SubjectId,
} from "@/shared/api/types";
import { useAudioEngine } from "@/shared/audio/AudioEngineContext";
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
          className={`flex h-14 w-14 items-center justify-center rounded-2xl border-2 text-3xl shadow-sm transition-transform ${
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
          className={`flex h-14 w-14 items-center justify-center rounded-2xl border-2 text-2xl shadow-sm transition-transform ${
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
  const { playSpeech } = useAudioEngine();
  const queryClient = useQueryClient();
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [state, setState] = useState<ClassroomTurnResult | null>(null);
  const [timeline, setTimeline] = useState<ClassroomMessage[]>([]);
  const [explanation, setExplanation] = useState("");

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
    };
  }, [studentId, subject, grade, semester, lessonId, ttsLive]);

  const handleTeachXiaoMiHu = async (overrideText?: string) => {
    if (!state) return;
    const text = (overrideText ?? explanation).trim();
    if (!text) return;
    setSubmitting(true);
    const studentMsg: ClassroomMessage = {
      msg_id: `stu_${Date.now()}`,
      speaker_id: "student",
      speaker_name: "我（小老师）",
      mood: "explain",
      text,
      spotlight: "",
      audio_cache_key: "",
    };
    setTimeline((prev) => [...prev, studentMsg]);
    setExplanation("");
    try {
      const next = await submitClassroomTurn({
        session_id: state.session_id,
        student_id: studentId,
        explanation: text,
        synthesize_audio: ttsLive,
      });
      setState(next);
      setTimeline((prev) => [...prev, ...next.messages]);
      if (next.resolved) {
        toast.success("🎉 恭喜通关费曼小老师挑战！+20 XP & ⭐⭐");
        queryClient.invalidateQueries({ queryKey: ["system-info"] });
      }
    } catch (err) {
      toast.error(`互动提交失败：${(err as Error).message}`);
    } finally {
      setSubmitting(false);
    }
  };

  const latestOwlMood =
    [...timeline].reverse().find((m) => m.speaker_id === "owl_teacher")?.mood ||
    "happy";
  const latestXmhMood =
    [...timeline].reverse().find((m) => m.speaker_id === "xiaomihu")?.mood ||
    "confused";
  const latestSpotlight =
    [...timeline].reverse().find((m) => m.spotlight)?.spotlight ||
    state?.misconception_board ||
    "";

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
                你来当「小老师」，帮爱犯错的 AI 同桌小迷糊讲懂这道题！
              </div>
            </div>
          </div>

          {state?.resolved && (
            <Badge className="bg-amber-400 text-slate-900 font-extrabold">
              <Trophy className="h-3 w-3 mr-1" />
              费曼小老师已通关！
            </Badge>
          )}
        </div>
      </CardHeader>

      <CardContent className="p-4 space-y-4">
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500">
            <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
            猫头鹰博士和小迷糊同学正在走上讲台...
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
              <CharacterAvatar speakerId="xiaomihu" mood={latestXmhMood} />
            </div>

            {/* Classroom dialogue stream */}
            <div className="space-y-3 max-h-[380px] overflow-y-auto pr-1">
              {timeline.map((msg) => {
                const isStudent = msg.speaker_id === "student";
                const isXmh = msg.speaker_id === "xiaomihu";
                return (
                  <div
                    key={msg.msg_id}
                    className={`flex gap-2.5 ${isStudent ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs space-y-1.5 ${
                        isStudent
                          ? "bg-blue-600 text-white rounded-tr-sm"
                          : isXmh
                            ? "border border-amber-200 bg-amber-50/80 text-slate-800 rounded-tl-sm"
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
                                : "text-blue-800"
                          }`}
                        >
                          {msg.speaker_name}
                        </span>
                        {!isStudent && (
                          <button
                            type="button"
                            onClick={() =>
                              playSpeech(msg.text, {
                                voice: isXmh ? "kid_boy" : "teacher_bilingual",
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
            {state && !state.resolved && state.quick_help_chips.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-semibold text-slate-500">
                  💡 启发词参考（可点选或自己写）：
                </span>
                {state.quick_help_chips.map((c) => (
                  <button
                    key={c}
                    type="button"
                    disabled={submitting}
                    onClick={() => handleTeachXiaoMiHu(c)}
                    className="rounded-full border border-teal-200 bg-teal-50/80 px-2.5 py-1 text-[11px] font-semibold text-teal-800 hover:bg-teal-100 cursor-pointer"
                  >
                    {c}
                  </button>
                ))}
              </div>
            )}

            {/* Student teacher input */}
            {!state?.resolved ? (
              <div className="flex gap-2 pt-1">
                <Input
                  value={explanation}
                  onChange={(e) => setExplanation(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") handleTeachXiaoMiHu();
                  }}
                  placeholder="用你自己的大白话，告诉小迷糊他错在哪、应该怎么想..."
                  className="flex-1 text-xs"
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
          </>
        )}
      </CardContent>
    </Card>
  );
}
