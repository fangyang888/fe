import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  Check,
  Loader2,
  Plus,
  Sparkles,
  Volume2,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import type { GradedStoryPack, StoryWordGlossary } from "@/shared/api/types";
import {
  generateGradedStory,
  lookupStoryWord,
  quickAddVocabWord,
} from "@/shared/api/vocab";
import { useAudioEngine } from "@/shared/audio/AudioEngineContext";

interface EnglishGradedReaderPanelProps {
  studentId: string;
  grade: string;
  semester: string;
  ttsLive: boolean;
}

const PHONICS_BG: Record<string, string> = {
  consonant: "bg-slate-100 text-slate-800 border-slate-200",
  short_vowel: "bg-amber-100 text-amber-900 border-amber-300",
  digraph: "bg-indigo-100 text-indigo-900 border-indigo-300",
  magic_e: "bg-rose-100 text-rose-900 border-rose-300",
  compound: "bg-teal-100 text-teal-900 border-teal-300",
};

export function EnglishGradedReaderPanel({
  studentId,
  grade,
  semester,
  ttsLive,
}: EnglishGradedReaderPanelProps) {
  const { playSpeech } = useAudioEngine();
  const queryClient = useQueryClient();
  const [unitHint, setUnitHint] = useState("");
  const [loading, setLoading] = useState(false);
  const [showCn, setShowCn] = useState(true);
  const [story, setStory] = useState<GradedStoryPack | null>(null);
  const [selectedWord, setSelectedWord] = useState<StoryWordGlossary | null>(
    null
  );
  const [lookingUp, setLookingUp] = useState(false);
  const [addingWord, setAddingWord] = useState(false);

  const handleGenerateStory = async () => {
    setLoading(true);
    setSelectedWord(null);
    try {
      const pack = await generateGradedStory({
        student_id: studentId,
        grade,
        semester,
        unit_hint: unitHint.trim() || undefined,
      });
      setStory(pack);
      toast.success(
        `📖 已用你的易忘词生成分级伴读短文（融入 ${pack.target_words.length} 个目标词）！`
      );
    } catch (err) {
      toast.error(`生成分级阅读失败：${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleClickWord = async (rawToken: string) => {
    const clean = rawToken.replace(/[^A-Za-z'-]/g, "").toLowerCase();
    if (clean.length <= 1) return;
    void playSpeech(clean, { voice: "narrator_us", rate: 0.9, ttsLive });

    const local = story?.glossary?.[clean];
    if (local) {
      setSelectedWord(local);
      return;
    }
    setLookingUp(true);
    try {
      const info = await lookupStoryWord(studentId, clean);
      setSelectedWord(info);
    } catch (err) {
      toast.error(`查词失败：${(err as Error).message}`);
    } finally {
      setLookingUp(false);
    }
  };

  const handleQuickAdd = async (item: StoryWordGlossary) => {
    setAddingWord(true);
    try {
      await quickAddVocabWord({
        student_id: studentId,
        word: item.word,
        meaning_cn: item.meaning_cn,
        unit_key: "graded_reader",
      });
      const updated = { ...item, in_vocab_book: true };
      setSelectedWord(updated);
      if (story) {
        setStory({
          ...story,
          glossary: { ...story.glossary, [item.word.toLowerCase()]: updated },
        });
      }
      queryClient.invalidateQueries({ queryKey: ["vocab-due"] });
      queryClient.invalidateQueries({ queryKey: ["system-info"] });
      toast.success(`✅ 已将「${item.word}」收录进 SM-2 艾宾浩斯单词本！`);
    } catch (err) {
      toast.error(`加入单词本失败：${(err as Error).message}`);
    } finally {
      setAddingWord(false);
    }
  };

  const targetSet = new Set(
    (story?.target_words || []).map((w) => w.toLowerCase())
  );

  return (
    <Card>
      <CardHeader className="border-b border-slate-100">
        <div className="flex flex-wrap items-center justify-between gap-2 w-full">
          <CardTitle className="flex items-center gap-2 text-sm font-extrabold text-indigo-800">
            <BookOpen className="h-4 w-4 text-indigo-600" />
            <span>📖 错词定制分级双语伴读（点词即查 · 一键入 SM-2 词本）</span>
          </CardTitle>

          <div className="flex flex-wrap items-center gap-2">
            <Input
              value={unitHint}
              onChange={(e) => setUnitHint(e.target.value)}
              placeholder="可选主题/单元（留空自动用易忘词）"
              className="h-8 w-52 text-xs"
            />
            <Button
              size="sm"
              variant="teal"
              disabled={loading}
              onClick={handleGenerateStory}
            >
              {loading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              生成今日分级伴读
            </Button>
          </div>
        </div>
      </CardHeader>

      <CardContent className="pt-4">
        {!story ? (
          <div className="rounded-2xl border border-dashed border-slate-300 py-12 text-center space-y-2.5">
            <div className="text-3xl">📖✨🐼</div>
            <div className="text-sm font-bold text-slate-800">
              把 SM-2 到期易忘词 + 孩子兴趣偏好，自动编成 1 篇 PEP 适龄双语小故事！
            </div>
            <p className="text-xs text-slate-500 max-w-md mx-auto">
              在真实语境里复现生词记忆效率翻倍；点击故事里的任意英文单词，即可听示范发音、看自然拼读彩块并一键加入 SM-2 复习本。
            </p>
            <Button
              size="sm"
              variant="teal"
              disabled={loading}
              onClick={handleGenerateStory}
            >
              <Sparkles className="h-3.5 w-3.5" />
              立即生成我的专属分级短文
            </Button>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
            {/* Story Pane */}
            <div className="lg:col-span-7 rounded-2xl border border-slate-200 bg-slate-50/50 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 pb-2.5">
                <div>
                  <h3 className="text-sm font-extrabold text-slate-900">
                    {story.title}
                  </h3>
                  <div className="text-[11px] text-slate-500 mt-0.5">
                    {story.grade_label} · 主题：{story.theme} ·{" "}
                    <span className="text-amber-700 font-semibold">
                      黄色高亮 = 本次重点复现词
                    </span>
                  </div>
                </div>
                <div className="flex items-center gap-2 text-xs">
                  <Switch checked={showCn} onCheckedChange={setShowCn} />
                  <span className="text-slate-600 font-semibold">逐句中文</span>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 text-[11px]"
                    onClick={() =>
                      playSpeech(
                        story.sentences.map((s) => s.en).join(" "),
                        { voice: "teacher_bilingual", rate: 0.92, ttsLive }
                      )
                    }
                  >
                    <Volume2 className="h-3 w-3" />
                    整篇听读
                  </Button>
                </div>
              </div>

              <div className="space-y-3">
                {story.sentences.map((sent, idx) => (
                  <div
                    key={idx}
                    className="rounded-xl border border-slate-200/80 bg-white p-3 space-y-1.5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-sm leading-relaxed text-slate-900 font-medium">
                        {sent.en.split(/([A-Za-z']+)/).map((tok, ti) => {
                          if (!/^[A-Za-z']+$/.test(tok) || tok.length <= 1) {
                            return <span key={ti}>{tok}</span>;
                          }
                          const low = tok.toLowerCase();
                          const isTarget = targetSet.has(low);
                          const isSel = selectedWord?.word.toLowerCase() === low;
                          return (
                            <button
                              key={ti}
                              type="button"
                              onClick={() => handleClickWord(tok)}
                              className={`inline rounded px-0.5 transition-colors cursor-pointer ${
                                isSel
                                  ? "bg-blue-600 text-white font-bold"
                                  : isTarget
                                    ? "bg-amber-100 text-amber-950 font-bold border-b-2 border-amber-400 hover:bg-amber-200"
                                    : "hover:bg-blue-50 hover:text-blue-700 border-b border-dashed border-slate-300"
                              }`}
                            >
                              {tok}
                            </button>
                          );
                        })}
                      </p>
                      <button
                        type="button"
                        onClick={() =>
                          playSpeech(sent.en, {
                            voice: "narrator_us",
                            rate: 0.92,
                            ttsLive,
                          })
                        }
                        className="shrink-0 text-slate-400 hover:text-blue-600 p-1 cursor-pointer"
                        title="朗读本句"
                      >
                        <Volume2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    {showCn && (
                      <div className="text-xs text-slate-500">{sent.cn}</div>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Instant Word Inspector */}
            <div className="lg:col-span-5 rounded-2xl border border-indigo-200/80 bg-indigo-50/40 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-extrabold text-indigo-900">
                  🔍 点词即查 · 自然拼读卡片
                </span>
                <div className="flex flex-wrap gap-1">
                  {story.target_words.slice(0, 4).map((tw) => (
                    <button
                      key={tw}
                      type="button"
                      onClick={() => handleClickWord(tw)}
                      className="rounded-full bg-white border border-amber-300 px-2 py-0.5 text-[10.5px] font-bold text-amber-900 hover:bg-amber-50 cursor-pointer"
                    >
                      {tw}
                    </button>
                  ))}
                </div>
              </div>

              {lookingUp ? (
                <div className="flex items-center justify-center gap-2 py-10 text-xs text-slate-500">
                  <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
                  正在拆解自然拼读音块...
                </div>
              ) : !selectedWord ? (
                <div className="rounded-xl bg-white border border-indigo-100 p-5 text-center text-xs text-slate-500 leading-relaxed">
                  👈 点击左侧故事里的<strong>任意英文单词</strong>，立刻发声跟读、查看自然拼读彩块与记忆口诀，并可一键加入 SM-2 艾宾浩斯记忆本！
                </div>
              ) : (
                <div className="rounded-xl bg-white border border-indigo-200/80 p-3.5 space-y-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <span className="text-lg font-extrabold text-slate-900">
                        {selectedWord.word}
                      </span>
                      <Badge variant="secondary" className="ml-2 text-[10.5px]">
                        {selectedWord.memory_method || "自然拼读"}
                      </Badge>
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 text-[11px]"
                      onClick={() =>
                        playSpeech(selectedWord.word, {
                          voice: "narrator_us",
                          rate: 0.85,
                          ttsLive,
                        })
                      }
                    >
                      <Volume2 className="h-3 w-3" />
                      慢速听音
                    </Button>
                  </div>

                  {selectedWord.phonics_segments.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {selectedWord.phonics_segments.map((seg, i) => (
                        <span
                          key={i}
                          title={seg.tip}
                          className={`rounded-md border px-2 py-0.5 font-mono font-extrabold ${
                            PHONICS_BG[seg.kind] ||
                            "bg-slate-100 text-slate-800 border-slate-200"
                          }`}
                        >
                          {seg.text}
                        </span>
                      ))}
                    </div>
                  )}

                  <div className="text-slate-700">
                    <strong>中文释义：</strong>
                    {selectedWord.meaning_cn}
                  </div>

                  {selectedWord.memory_hook && (
                    <div className="rounded-lg bg-blue-50/80 border border-blue-200/70 p-2.5 text-blue-900">
                      💡 <strong>秒记钩子：</strong>
                      {selectedWord.memory_hook}
                    </div>
                  )}

                  <Button
                    size="sm"
                    variant={selectedWord.in_vocab_book ? "outline" : "teal"}
                    disabled={addingWord || selectedWord.in_vocab_book}
                    onClick={() => handleQuickAdd(selectedWord)}
                    className="w-full"
                  >
                    {addingWord ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : selectedWord.in_vocab_book ? (
                      <>
                        <Check className="h-3.5 w-3.5 text-teal-600" />
                        已在 SM-2 艾宾浩斯单词本中
                      </>
                    ) : (
                      <>
                        <Plus className="h-3.5 w-3.5" />
                        一键加入 SM-2 单词本（按遗忘曲线自动排期）
                      </>
                    )}
                  </Button>
                </div>
              )}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
