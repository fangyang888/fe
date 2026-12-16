import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Award,
  BookOpen,
  Cloud,
  Download,
  Flame,
  Headphones,
  Loader2,
  Mic,
  RefreshCw,
  Star,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { EnglishSpeakingStudio } from "@/features/speaking/EnglishSpeakingStudio";
import { fetchAudioStats, syncAudioCloud } from "@/shared/api/tts";
import { fetchDueVocab, seedUnitVocab } from "@/shared/api/vocab";
import { useSystemInfo } from "@/shared/hooks/useSystemInfo";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import { EnglishGradedReaderPanel } from "./EnglishGradedReaderPanel";
import { VocabDictationCard } from "./VocabDictationCard";

const QUIZ_MODES = [
  { id: "auto", label: "🎲 智能轮换" },
  { id: "audio_to_meaning", label: "🔊 听音选义" },
  { id: "phonics_fill", label: "🧩 拼读骨架" },
  { id: "context_cloze", label: "📝 语境填空" },
  { id: "dictation", label: "✍️ 全拼听写" },
];

export function VocabPage() {
  const { studentId, grade, semester } = useProfileStore();
  const { data: info } = useSystemInfo();
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<"vocab" | "reader" | "speaking">("vocab");
  const [quizMode, setQuizMode] = useState("auto");
  const [unitHint, setUnitHint] = useState("Unit 1");
  const [seeding, setSeeding] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const ttsLive = Boolean(info?.tts_live);

  const dueQuery = useQuery({
    queryKey: ["vocab-due", studentId, quizMode],
    queryFn: () => fetchDueVocab(studentId, 10, false, quizMode),
  });

  const statsQuery = useQuery({
    queryKey: ["audio-stats"],
    queryFn: fetchAudioStats,
  });

  const handleSeed = async () => {
    setSeeding(true);
    try {
      const res = await seedUnitVocab({
        student_id: studentId,
        grade,
        semester,
        unit_hint: unitHint.trim() || "Unit 1",
      });
      toast.success(`已导入 ${res.count} 个核心单词到 SM-2 记忆本！`);
      queryClient.invalidateQueries({ queryKey: ["system-info"] });
      queryClient.invalidateQueries({ queryKey: ["vocab-due"] });
    } catch (err) {
      toast.error(`导入失败：${(err as Error).message}`);
    } finally {
      setSeeding(false);
    }
  };

  const handleSync = async () => {
    setSyncing(true);
    try {
      const rep = await syncAudioCloud();
      toast.success(
        `同步完成：上传 ${rep.uploaded} / 拉取 ${rep.downloaded} / 跳过 ${rep.skipped}`
      );
      statsQuery.refetch();
    } catch (err) {
      toast.error(`同步失败：${(err as Error).message}`);
    } finally {
      setSyncing(false);
    }
  };

  const stats = statsQuery.data;
  const items = dueQuery.data?.items || [];
  const gamif = dueQuery.data?.gamification || info?.gamification;

  return (
    <div className="space-y-4">
      {/* Gamification & Tab Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200/80 bg-gradient-to-r from-amber-50/80 via-white to-teal-50/70 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant={activeTab === "vocab" ? "default" : "outline"}
            onClick={() => setActiveTab("vocab")}
          >
            <Headphones className="h-3.5 w-3.5" />
            SM-2 多题型词汇闯关
          </Button>
          <Button
            size="sm"
            variant={activeTab === "reader" ? "amber" : "outline"}
            onClick={() => setActiveTab("reader")}
          >
            <BookOpen className="h-3.5 w-3.5" />
            错词定制分级伴读
          </Button>
          <Button
            size="sm"
            variant={activeTab === "speaking" ? "teal" : "outline"}
            onClick={() => setActiveTab("speaking")}
          >
            <Mic className="h-3.5 w-3.5" />
            口语跟读打分 & PEP 情景陪练
          </Button>
        </div>

        {gamif && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge variant="amber" className="font-bold">
              <Flame className="h-3 w-3 mr-1" />
              连胜 {gamif.streak_days} 天
            </Badge>
            <Badge variant="default" className="font-bold">
              <Star className="h-3 w-3 mr-1" />
              {gamif.stars_count} 颗星 · Lv.{gamif.level} ({gamif.total_xp} XP)
            </Badge>
            {gamif.badges.slice(0, 2).map((b) => (
              <Badge key={b} variant="teal" className="text-[11px]">
                <Award className="h-3 w-3 mr-1" />
                {b}
              </Badge>
            ))}
          </div>
        )}
      </div>

      {activeTab === "speaking" ? (
        <EnglishSpeakingStudio
          studentId={studentId}
          grade={grade}
          semester={semester}
          ttsLive={ttsLive}
        />
      ) : activeTab === "reader" ? (
        <EnglishGradedReaderPanel
          studentId={studentId}
          grade={grade}
          semester={semester}
          ttsLive={ttsLive}
        />
      ) : (
        <Card>
          <CardHeader className="border-b border-slate-100">
            <CardTitle>🎧 英语单词 SM-2 艾宾浩斯多题型闯关本</CardTitle>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                value={unitHint}
                onChange={(e) => setUnitHint(e.target.value)}
                className="h-8 w-32 text-xs"
                placeholder="如 Unit 1"
              />
              <Button
                variant="teal"
                size="sm"
                onClick={handleSeed}
                disabled={seeding}
              >
                <Download className="h-3.5 w-3.5" />
                {seeding ? "导入中..." : "导入本单元核心词"}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => dueQuery.refetch()}
                disabled={dueQuery.isFetching}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                刷新今日到期词
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={handleSync}
                disabled={syncing}
              >
                <Cloud className="h-3.5 w-3.5" />
                {syncing ? "同步中..." : "同步飞书音频缓存"}
              </Button>
            </div>
          </CardHeader>

          <CardContent className="pt-4 space-y-4">
            {/* Multi-mode quiz switcher */}
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs font-semibold text-slate-500 mr-1">
                闯关题型：
              </span>
              {QUIZ_MODES.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setQuizMode(m.id)}
                  className={`rounded-full border px-3 py-1 text-xs font-bold transition-colors cursor-pointer ${
                    quizMode === m.id
                      ? "border-blue-600 bg-blue-600 text-white"
                      : "border-slate-200 bg-slate-50 text-slate-600 hover:border-blue-300"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            {stats && (
              <div className="rounded-xl bg-slate-50 border border-slate-200/70 px-3.5 py-2 text-xs text-slate-600">
                🎧 音频缓存：已缓存 <strong>{stats.total_entries}</strong> 条（累计命中{" "}
                <strong>{stats.total_hits}</strong> 次 · 估算费用 ¥
                {stats.estimated_cost_rmb} · 云端备份：
                {stats.remote_enabled
                  ? `${stats.remote_provider} 已就绪`
                  : "仅本地 L1"}
                ）
              </div>
            )}

            {dueQuery.isLoading ? (
              <div className="flex items-center justify-center gap-2 py-12 text-sm text-slate-500">
                <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                正在加载今日到期复习单词...
              </div>
            ) : items.length === 0 ? (
              <div className="py-12 text-center text-sm text-slate-500">
                🎉 今日到期单词已全部复习完成！点击上方「导入本单元核心词」即可加入新词按
                SM-2 动态遗忘曲线排期。
              </div>
            ) : (
              <div className="space-y-3">
                {items.map((item, idx) => (
                  <VocabDictationCard
                    key={`${quizMode}-${item.unit_key}-${item.word}`}
                    index={idx}
                    item={item}
                    studentId={studentId}
                    ttsLive={ttsLive}
                    onReviewed={() => {
                      queryClient.invalidateQueries({ queryKey: ["system-info"] });
                      queryClient.invalidateQueries({ queryKey: ["vocab-due"] });
                    }}
                  />
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
