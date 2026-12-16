import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Loader2,
  MessageSquare,
  Mic,
  Send,
  Square,
  Sparkles,
  Volume2,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  evaluateSpeaking,
  fetchRoleplayScenarios,
  startRoleplay,
  submitRoleplayTurn,
} from "@/shared/api/speaking";
import type { RoleplayTurnReply, SpeakingScoreReport } from "@/shared/api/types";
import { useAudioEngine } from "@/shared/audio/AudioEngineContext";

interface EnglishSpeakingStudioProps {
  studentId: string;
  grade: string;
  semester: string;
  ttsLive: boolean;
  defaultTargetText?: string;
}

interface RoleplayLogItem {
  role: "ai" | "student";
  speaker: string;
  en: string;
  cn?: string;
  tip?: string;
}

export function EnglishSpeakingStudio({
  studentId,
  grade,
  semester,
  ttsLive,
  defaultTargetText = "Hello! My name is Sarah. I have a pencil.",
}: EnglishSpeakingStudioProps) {
  const { playSpeech } = useAudioEngine();
  const queryClient = useQueryClient();

  // Part A: Shadowing evaluation state
  const [targetText, setTargetText] = useState(defaultTargetText);
  const [spokenText, setSpokenText] = useState("");
  const [recording, setRecording] = useState(false);
  const [scoring, setScoring] = useState(false);
  const [scoreReport, setScoreReport] = useState<SpeakingScoreReport | null>(null);
  const mediaRecRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  // Part B: Roleplay state
  const [selectedScenario, setSelectedScenario] = useState("hello_friends");
  const [dynamicUnitHint, setDynamicUnitHint] = useState("Unit 1");
  const [rpTurn, setRpTurn] = useState<RoleplayTurnReply | null>(null);
  const [rpLog, setRpLog] = useState<RoleplayLogItem[]>([]);
  const [rpInput, setRpInput] = useState("");
  const [rpLoading, setRpLoading] = useState(false);
  const [rpRecording, setRpRecording] = useState(false);
  const rpRecRef = useRef<MediaRecorder | null>(null);
  const rpChunksRef = useRef<Blob[]>([]);

  const scenariosQuery = useQuery({
    queryKey: ["roleplay-scenarios"],
    queryFn: fetchRoleplayScenarios,
    staleTime: 10 * 60 * 1000,
  });

  const runScore = async (opts: { audioBase64?: string; audioFormat?: string; text?: string }) => {
    setScoring(true);
    try {
      const rep = await evaluateSpeaking({
        student_id: studentId,
        target_text: targetText.trim(),
        spoken_text: opts.text ?? spokenText.trim(),
        audio_base64: opts.audioBase64,
        audio_format: opts.audioFormat,
      });
      setScoreReport(rep);
      queryClient.invalidateQueries({ queryKey: ["system-info"] });
      toast.success(`🎙️ 口语评测完成：综合得分 ${rep.overall_score} 分！`);
    } catch (err) {
      toast.error(`评测失败：${(err as Error).message}`);
    } finally {
      setScoring(false);
    }
  };

  const toggleRecording = async () => {
    if (recording && mediaRecRef.current) {
      mediaRecRef.current.stop();
      setRecording(false);
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      toast.info("当前浏览器不支持麦克风录制，可在下方输入你朗读的句子体验评测！");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      chunksRef.current = [];
      rec.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: rec.mimeType || "audio/webm" });
        const reader = new FileReader();
        reader.onload = () => {
          runScore({ audioBase64: String(reader.result || ""), audioFormat: "webm" });
        };
        reader.readAsDataURL(blob);
      };
      rec.start();
      mediaRecRef.current = rec;
      setRecording(true);
      toast.info("🎙️ 正在录音，请大声朗读上面的英文句子，读完点击停止...");
    } catch {
      toast.error("无法访问麦克风，请检查浏览器权限或使用下方文字跟读评测");
    }
  };

  const handleStartRoleplay = async (
    scenarioId = selectedScenario,
    unitHintOverride?: string
  ) => {
    setSelectedScenario(scenarioId);
    setRpLoading(true);
    try {
      const res = await startRoleplay({
        student_id: studentId,
        scenario_id: scenarioId,
        grade,
        semester,
        unit_hint: unitHintOverride,
        synthesize_audio: ttsLive,
      });
      setRpTurn(res);
      setRpLog([
        {
          role: "ai",
          speaker: res.ai_speaker,
          en: res.ai_reply_en,
          cn: res.ai_reply_cn,
        },
      ]);
      void playSpeech(res.ai_reply_en, { voice: "kid_girl", rate: 0.95, ttsLive });
    } catch (err) {
      toast.error(`开启情景对话失败：${(err as Error).message}`);
    } finally {
      setRpLoading(false);
    }
  };

  const handleSendRoleplay = async (opts?: {
    overrideReply?: string;
    audioBase64?: string;
    audioFormat?: string;
  }) => {
    if (!rpTurn) return;
    const text = (opts?.overrideReply ?? rpInput).trim();
    const audioB64 = opts?.audioBase64 || "";
    if (!text && !audioB64) return;
    setRpLoading(true);
    const optimisticIdx = rpLog.length;
    setRpLog((prev) => [
      ...prev,
      {
        role: "student",
        speaker: audioB64 ? "🎙️ 我（语音）" : "我",
        en: text || "🎙️ 正在听写你的英语回复...",
      },
    ]);
    if (!audioB64) setRpInput("");
    try {
      const next = await submitRoleplayTurn({
        session_id: rpTurn.session_id,
        student_id: studentId,
        scenario_id: rpTurn.scenario_id,
        student_reply: text || undefined,
        audio_base64: audioB64 || undefined,
        audio_format: opts?.audioFormat,
        synthesize_audio: ttsLive,
      });
      setRpTurn(next);
      setRpLog((prev) => {
        const patched = prev.map((it, idx) =>
          idx === optimisticIdx && next.transcribed_student_reply
            ? { ...it, en: next.transcribed_student_reply }
            : it
        );
        return [
          ...patched,
          {
            role: "ai",
            speaker: next.ai_speaker,
            en: next.ai_reply_en,
            cn: next.ai_reply_cn,
            tip: next.grammar_tip_cn || next.praise_cn,
          },
        ];
      });
      void playSpeech(next.ai_reply_en, { voice: "kid_girl", rate: 0.95, ttsLive });
      queryClient.invalidateQueries({ queryKey: ["system-info"] });
      if (next.synced_weak_words && next.synced_weak_words.length > 0) {
        queryClient.invalidateQueries({ queryKey: ["vocab-due"] });
        toast.info(
          `📒 已自动将发音待加固词「${next.synced_weak_words.join("、")}」加入 SM-2 单词本！`
        );
      }
      if (next.completed) {
        toast.success("🎭 情景对话通关！获得 +20 XP & ⭐⭐");
      }
    } catch (err) {
      toast.error(`对话发送失败：${(err as Error).message}`);
    } finally {
      setRpLoading(false);
    }
  };

  const toggleRoleplayRecording = async () => {
    if (rpRecording && rpRecRef.current) {
      rpRecRef.current.stop();
      setRpRecording(false);
      return;
    }
    if (
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      toast.info("当前浏览器不支持麦克风录制，可直接输入或点选参考句子回复！");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      rpChunksRef.current = [];
      rec.ondataavailable = (e) => {
        if (e.data.size > 0) rpChunksRef.current.push(e.data);
      };
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(rpChunksRef.current, {
          type: rec.mimeType || "audio/webm",
        });
        const reader = new FileReader();
        reader.onload = () => {
          void handleSendRoleplay({
            audioBase64: String(reader.result || ""),
            audioFormat: "webm",
          });
        };
        reader.readAsDataURL(blob);
      };
      rec.start();
      rpRecRef.current = rec;
      setRpRecording(true);
    } catch {
      toast.error("无法访问麦克风，请检查浏览器权限。");
    }
  };

  const scenarios = scenariosQuery.data?.scenarios || [];

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
      {/* Left: Speaking Shadowing Scorer */}
      <Card>
        <CardHeader className="border-b border-slate-100 pb-3">
          <CardTitle className="flex items-center gap-2 text-sm font-extrabold text-blue-800">
            <Mic className="h-4 w-4 text-blue-600" />
            <span>🎙️ 英语口语跟读实时打分</span>
          </CardTitle>
        </CardHeader>
        <CardContent className="pt-4 space-y-3.5">
          <div className="space-y-1.5">
            <div className="text-xs font-semibold text-slate-600">目标朗读句子（可自由修改）</div>
            <div className="flex gap-2">
              <Input
                value={targetText}
                onChange={(e) => setTargetText(e.target.value)}
                className="flex-1 text-xs font-semibold"
              />
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  playSpeech(targetText, { voice: "narrator_us", rate: 0.9, ttsLive })
                }
              >
                <Volume2 className="h-3.5 w-3.5" />
                听示范
              </Button>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant={recording ? "destructive" : "default"}
              onClick={toggleRecording}
              disabled={scoring}
            >
              {recording ? (
                <>
                  <Square className="h-3.5 w-3.5" /> 停止录音并打分
                </>
              ) : (
                <>
                  <Mic className="h-3.5 w-3.5" /> 麦克风录音跟读
                </>
              )}
            </Button>
            <div className="flex flex-1 min-w-[180px] gap-1.5">
              <Input
                value={spokenText}
                onChange={(e) => setSpokenText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && spokenText.trim()) runScore({ text: spokenText.trim() });
                }}
                placeholder="或直接输入听写/复述英文打分..."
                className="h-8 text-xs"
              />
              <Button
                size="sm"
                variant="teal"
                disabled={scoring || !spokenText.trim()}
                onClick={() => runScore({ text: spokenText.trim() })}
              >
                {scoring ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "评分"}
              </Button>
            </div>
          </div>

          {scoreReport && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 space-y-3 text-xs">
              <div className="grid grid-cols-4 gap-2 text-center">
                {[
                  { label: "综合得分", val: scoreReport.overall_score, cls: "text-blue-700 bg-blue-50" },
                  { label: "发音准确", val: scoreReport.pronunciation_score, cls: "text-teal-700 bg-teal-50" },
                  { label: "流利自然", val: scoreReport.fluency_score, cls: "text-indigo-700 bg-indigo-50" },
                  { label: "完整度", val: scoreReport.completeness_score, cls: "text-amber-700 bg-amber-50" },
                ].map((m) => (
                  <div key={m.label} className={`rounded-lg p-2 ${m.cls}`}>
                    <div className="text-base font-extrabold">{m.val}</div>
                    <div className="text-[10.5px] opacity-80">{m.label}</div>
                  </div>
                ))}
              </div>

              {scoreReport.word_feedback.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {scoreReport.word_feedback.map((w, idx) => (
                    <span
                      key={`${w.word}-${idx}`}
                      title={w.tip}
                      className={`rounded-md px-2 py-0.5 text-xs font-bold ${
                        w.status === "good"
                          ? "bg-green-100 text-green-800"
                          : w.status === "improve"
                            ? "bg-amber-100 text-amber-800"
                            : "bg-rose-100 text-rose-800"
                      }`}
                    >
                      {w.word}
                    </span>
                  ))}
                </div>
              )}

              <div className="space-y-1 text-slate-700">
                <div className="font-bold text-teal-800">{scoreReport.encouragement_cn}</div>
                {scoreReport.stress_tip && (
                  <div className="text-[11.5px] text-slate-500">💡 {scoreReport.stress_tip}</div>
                )}
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Right: Controlled-Vocab PEP Roleplay */}
      <Card>
        <CardHeader className="border-b border-slate-100 pb-3">
          <CardTitle className="flex items-center gap-2 text-sm font-extrabold text-teal-800">
            <MessageSquare className="h-4 w-4 text-teal-600" />
            <span>🎭 PEP 情景对话陪练（严格不超纲词表）</span>
          </CardTitle>
        </CardHeader>
        <CardContent className="pt-4 space-y-3">
          {/* Dynamic unit scenario generator */}
          <div className="flex flex-wrap items-center gap-2 rounded-xl border border-teal-200/80 bg-teal-50/40 px-2.5 py-2">
            <span className="text-[11px] font-bold text-teal-800">
              📘 按当前教材单元动态生成：
            </span>
            <Input
              value={dynamicUnitHint}
              onChange={(e) => setDynamicUnitHint(e.target.value)}
              placeholder="如 Unit 3 / Weather"
              className="h-7 w-36 bg-white text-xs"
            />
            <Button
              size="sm"
              variant="teal"
              className="h-7 text-[11px]"
              disabled={rpLoading}
              onClick={() =>
                handleStartRoleplay("dynamic_unit", dynamicUnitHint.trim() || "Unit 1")
              }
            >
              <Sparkles className="h-3 w-3" />
              动态开启本单元情景
            </Button>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {scenarios.map((sc) => (
              <button
                key={sc.scenario_id}
                type="button"
                onClick={() => handleStartRoleplay(sc.scenario_id)}
                className={`rounded-full border px-2.5 py-1 text-[11.5px] font-bold transition-colors cursor-pointer ${
                  selectedScenario === sc.scenario_id && rpTurn
                    ? "border-teal-600 bg-teal-600 text-white"
                    : "border-slate-200 bg-slate-50 text-slate-700 hover:border-teal-300"
                }`}
              >
                {sc.title}
              </button>
            ))}
          </div>

          {!rpTurn ? (
            <div className="rounded-xl border border-dashed border-slate-300 py-10 text-center space-y-2">
              <div className="text-3xl">🗣️✨</div>
              <div className="text-xs font-bold text-slate-700">
                点选上方任意一个 PEP 课本情景，开始 4 轮实景英语对话！
              </div>
              <Button size="sm" variant="teal" onClick={() => handleStartRoleplay(selectedScenario)}>
                <Sparkles className="h-3.5 w-3.5" />
                立即开始情景对话
              </Button>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex items-center justify-between text-[11.5px] text-slate-500">
                <span>
                  回合进度：<strong>{Math.min(rpTurn.turn_index, rpTurn.max_turns)} / {rpTurn.max_turns}</strong>
                </span>
                {rpTurn.completed && <Badge variant="teal">🎉 本轮情景已通关！</Badge>}
              </div>

              <div className="space-y-2.5 max-h-[260px] overflow-y-auto pr-1">
                {rpLog.map((item, i) => (
                  <div
                    key={i}
                    className={`rounded-xl px-3 py-2 text-xs space-y-1 ${
                      item.role === "student"
                        ? "ml-8 bg-blue-600 text-white"
                        : "mr-6 border border-teal-200 bg-teal-50/60 text-slate-800"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-extrabold text-[11px] opacity-85">{item.speaker}</span>
                      {item.role === "ai" && (
                        <button
                          type="button"
                          onClick={() => playSpeech(item.en, { voice: "kid_girl", rate: 0.95, ttsLive })}
                          className="inline-flex items-center gap-0.5 text-[10.5px] text-teal-700 hover:underline cursor-pointer"
                        >
                          <Volume2 className="h-3 w-3" /> 听读音
                        </button>
                      )}
                    </div>
                    <div className="font-semibold">{item.en}</div>
                    {item.cn && <div className="text-[11px] text-slate-500">{item.cn}</div>}
                    {item.tip && (
                      <div className="rounded bg-white/80 px-2 py-1 text-[11px] text-amber-800">
                        💡 {item.tip}
                      </div>
                    )}
                  </div>
                ))}
              </div>

              {!rpTurn.completed && rpTurn.suggested_replies.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {rpTurn.suggested_replies.map((s) => (
                    <button
                      key={s}
                      type="button"
                      disabled={rpLoading}
                      onClick={() => handleSendRoleplay({ overrideReply: s })}
                      className="rounded-full border border-blue-200 bg-blue-50/70 px-2.5 py-1 text-[11px] font-semibold text-blue-700 hover:bg-blue-100 cursor-pointer"
                    >
                      💬 {s}
                    </button>
                  ))}
                </div>
              )}

              {!rpTurn.completed ? (
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant={rpRecording ? "destructive" : "amber"}
                    disabled={rpLoading}
                    onClick={toggleRoleplayRecording}
                    title="点击录音开口说英语，系统自动识别并把待加固词同步进 SM-2 单词本"
                  >
                    {rpRecording ? (
                      <>
                        <Square className="h-3.5 w-3.5" /> 停止并发送
                      </>
                    ) : (
                      <>
                        <Mic className="h-3.5 w-3.5" /> 语音回复
                      </>
                    )}
                  </Button>
                  <Input
                    value={rpInput}
                    onChange={(e) => setRpInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") handleSendRoleplay();
                    }}
                    placeholder="或用键盘输入英语回复、点击上方参考句子..."
                    className="flex-1 min-w-[160px] text-xs"
                  />
                  <Button
                    size="sm"
                    variant="teal"
                    disabled={rpLoading || !rpInput.trim()}
                    onClick={() => handleSendRoleplay()}
                  >
                    {rpLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                  </Button>
                </div>
              ) : (
                <Button size="sm" variant="outline" onClick={() => handleStartRoleplay(selectedScenario)}>
                  🔄 再练一轮
                </Button>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
