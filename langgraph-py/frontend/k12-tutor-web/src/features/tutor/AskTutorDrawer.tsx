import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  Brain,
  Camera,
  CheckCircle2,
  Loader2,
  MessageCircleQuestion,
  Plus,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { useLocation } from "react-router-dom";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  askTutor,
  clearTutorHistory,
  deleteLearnerFact,
  fetchTutorHistory,
  upsertLearnerFact,
} from "@/shared/api/tutor";
import type { AskTutorReply } from "@/shared/api/types";
import { MarkdownView } from "@/shared/components/MarkdownView";
import { useOverlayStore } from "@/shared/stores/useOverlayStore";
import { useProfileStore } from "@/shared/stores/useProfileStore";

const CAT_LABELS: Record<string, string> = {
  error_pattern: "⚠️ 易错习惯",
  preference: "❤️ 兴趣类比",
  weakness: "🎯 重点补弱",
  strength: "🌟 优势强项",
  hint_style: "💡 提示风格",
};

export function AskTutorDrawer() {
  const { pathname } = useLocation();
  const { subject, studentId, grade, semester } = useProfileStore();
  const {
    askTutorOpen,
    askTutorContext,
    closeAskTutor,
    openDocDrawer,
  } = useOverlayStore();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState<"chat" | "memory">("chat");
  const [question, setQuestion] = useState("");
  const [sending, setSending] = useState(false);
  const [imageData, setImageData] = useState<string>("");
  const [imageName, setImageName] = useState<string>("");
  const [latestReply, setLatestReply] = useState<AskTutorReply | null>(null);

  // L2 Fact form
  const [factCategory, setFactCategory] = useState("preference");
  const [factValue, setFactValue] = useState("");
  const [savingFact, setSavingFact] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const historyQuery = useQuery({
    queryKey: ["tutor-history", studentId],
    queryFn: () => fetchTutorHistory(studentId, "default"),
    enabled: askTutorOpen,
  });

  const handlePickImage = (file: File | undefined) => {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      setImageData(String(reader.result || ""));
      setImageName(file.name);
    };
    reader.readAsDataURL(file);
  };

  const handleSend = async (overrideQ?: string) => {
    const q = (overrideQ ?? question).trim();
    if (!q && !imageData) return;
    setSending(true);
    try {
      const reply = await askTutor({
        student_id: studentId,
        question: q,
        subject,
        grade,
        semester,
        session_id: "default",
        page_context: {
          ...askTutorContext,
          route: pathname,
        },
        image_data: imageData || undefined,
      });
      setLatestReply(reply);
      setQuestion("");
      setImageData("");
      setImageName("");
      if (reply.new_facts_captured.length > 0) {
        toast.success(`🧠 已自动记住 ${reply.new_facts_captured.length} 条学习偏好/画像！`);
      }
      historyQuery.refetch();
      queryClient.invalidateQueries({ queryKey: ["system-info"] });
    } catch (err) {
      toast.error(`提问失败：${(err as Error).message}`);
    } finally {
      setSending(false);
    }
  };

  const handleClear = async () => {
    await clearTutorHistory(studentId, "default");
    setLatestReply(null);
    historyQuery.refetch();
    toast.info("已清空当前答疑记录");
  };

  const handleAddFact = async () => {
    const val = factValue.trim();
    if (!val) return;
    setSavingFact(true);
    try {
      await upsertLearnerFact({
        student_id: studentId,
        category: factCategory,
        fact_key: `manual_${Date.now().toString(36)}`,
        fact_value: val,
      });
      setFactValue("");
      toast.success("已写入孩子长期学习画像（L2 Memory）！");
      historyQuery.refetch();
      queryClient.invalidateQueries({ queryKey: ["system-info"] });
    } catch (err) {
      toast.error(`保存失败：${(err as Error).message}`);
    } finally {
      setSavingFact(false);
    }
  };

  const handleDeleteFact = async (factId: string) => {
    await deleteLearnerFact(studentId, factId);
    historyQuery.refetch();
    queryClient.invalidateQueries({ queryKey: ["system-info"] });
  };

  const messages = historyQuery.data?.messages || [];
  const facts = historyQuery.data?.facts || [];

  return (
    <Sheet open={askTutorOpen} onOpenChange={(o) => !o && closeAskTutor()}>
      <SheetContent
        side="right"
        className="w-full sm:max-w-[460px] p-0 flex flex-col bg-slate-50"
      >
        <SheetHeader className="border-b border-slate-200 bg-white px-4 py-3 space-y-2.5">
          <div className="flex items-center justify-between gap-2 pr-6">
            <SheetTitle className="flex items-center gap-2 text-base font-extrabold text-slate-900">
              <span>🦉</span>
              <span>随时问老师 · 伴学工作台</span>
            </SheetTitle>
            <Badge variant="default" className="text-[11px]">
              {grade} · {subject}
            </Badge>
          </div>

          {/* Inner tab bar */}
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setTab("chat")}
              className={`flex-1 flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-bold transition-colors cursor-pointer ${
                tab === "chat"
                  ? "bg-blue-600 text-white shadow-xs"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200/80"
              }`}
            >
              <MessageCircleQuestion className="h-3.5 w-3.5" />
              自由答疑 / 拍题
            </button>
            <button
              type="button"
              onClick={() => setTab("memory")}
              className={`flex-1 flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-bold transition-colors cursor-pointer ${
                tab === "memory"
                  ? "bg-teal-600 text-white shadow-xs"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200/80"
              }`}
            >
              <Brain className="h-3.5 w-3.5" />
              L2 学习画像 ({facts.length})
            </button>
          </div>

          {askTutorContext.lesson_title && (
            <div className="flex items-center justify-between gap-2 rounded-lg bg-blue-50/90 border border-blue-200/70 px-2.5 py-1.5 text-[11.5px] text-blue-800">
              <span className="truncate">
                📎 共享上下文：<strong>{askTutorContext.lesson_title}</strong>
              </span>
              <span className="shrink-0 text-[10.5px] text-blue-600">自动关联</span>
            </div>
          )}
        </SheetHeader>

        {tab === "chat" ? (
          <>
            <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
              {messages.length === 0 && (
                <div className="rounded-2xl border border-slate-200/80 bg-white p-4 text-center space-y-2.5">
                  <div className="text-3xl">🦉✨</div>
                  <div className="text-sm font-bold text-slate-900">
                    做题卡壳或没看懂课本？随时问我！
                  </div>
                  <p className="text-xs text-slate-500 leading-relaxed">
                    我会自动结合你的 L2 学习画像、当前课节进度与 Python SymPy 精确验算来解答，绝不超纲、绝不算错数。
                  </p>
                  <div className="flex flex-wrap justify-center gap-1.5 pt-1">
                    {(subject === "英语"
                      ? [
                          "a 和 an 到底什么时候用？",
                          "我喜欢恐龙，帮我用恐龙举个英语句子",
                          "帮我拆解一下 elephant 怎么拼读",
                        ]
                      : [
                          "为什么 1/8 + 3/8 不能等于 4/16？",
                          "我喜欢乐高，能用乐高给我讲讲周长和面积吗？",
                          "帮我验算一下 (12 + 8) * 2 等于多少",
                        ]
                    ).map((q) => (
                      <button
                        key={q}
                        type="button"
                        onClick={() => handleSend(q)}
                        className="rounded-full border border-blue-200 bg-blue-50/70 px-2.5 py-1 text-[11.5px] font-semibold text-blue-700 hover:bg-blue-100 cursor-pointer"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((m) => (
                <div
                  key={m.msg_id}
                  className={
                    m.role === "user"
                      ? "ml-8 rounded-2xl rounded-tr-sm bg-blue-600 px-3.5 py-2.5 text-xs text-white shadow-xs"
                      : "mr-4 rounded-2xl rounded-tl-sm border border-slate-200/90 bg-white px-3.5 py-2.5 text-xs text-slate-800 shadow-2xs space-y-2"
                  }
                >
                  {m.role === "user" ? (
                    <div className="whitespace-pre-wrap leading-relaxed">{m.content}</div>
                  ) : (
                    <>
                      <MarkdownView content={m.content} />
                      {m.evidence && m.evidence.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-1 border-t border-slate-100">
                          {m.evidence.map((ev) => (
                            <button
                              key={ev.doc_id}
                              type="button"
                              onClick={() => openDocDrawer(ev.doc_id)}
                              className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-[10.5px] font-semibold text-slate-700 hover:bg-blue-50 hover:text-blue-700 cursor-pointer"
                            >
                              <BookOpen className="h-3 w-3" />
                              教材出处
                            </button>
                          ))}
                        </div>
                      )}
                    </>
                  )}
                </div>
              ))}

              {latestReply && latestReply.graph_relations && latestReply.graph_relations.length > 0 && (
                <div className="rounded-xl border border-indigo-200 bg-indigo-50/75 px-3 py-2 text-[11px] text-indigo-900 space-y-1">
                  <div className="font-bold flex items-center gap-1.5">
                    <Sparkles className="h-3.5 w-3.5 text-indigo-600 shrink-0" />
                    <span>知识图谱混合召回关联：</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {latestReply.graph_relations.map((rel) => (
                      <span
                        key={rel}
                        className="rounded-md bg-white/90 border border-indigo-200/80 px-2 py-0.5 font-semibold text-indigo-800"
                      >
                        {rel}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {latestReply && latestReply.verified_calculations.length > 0 && (
                <div className="rounded-xl border border-teal-200 bg-teal-50/80 px-3 py-2 text-[11.5px] text-teal-900 flex flex-wrap items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-teal-600 shrink-0" />
                  <span className="font-bold">SymPy 已核验：</span>
                  {latestReply.verified_calculations.map((v) => (
                    <code
                      key={v.expr}
                      className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] font-bold text-teal-800"
                    >
                      {v.expr} = {v.exact_str}
                    </code>
                  ))}
                </div>
              )}

              {latestReply && latestReply.suggested_followups.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {latestReply.suggested_followups.map((f) => (
                    <button
                      key={f}
                      type="button"
                      disabled={sending}
                      onClick={() => handleSend(f)}
                      className="rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-600 hover:border-blue-300 hover:text-blue-700 cursor-pointer"
                    >
                      ✨ {f}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Bottom input bar */}
            <div className="border-t border-slate-200 bg-white p-3 space-y-2">
              {imageData && (
                <div className="flex items-center justify-between rounded-lg bg-amber-50 border border-amber-200 px-2.5 py-1.5 text-xs text-amber-900">
                  <span className="truncate">📸 已附加图片：{imageName || "题目照片"}</span>
                  <button
                    type="button"
                    onClick={() => {
                      setImageData("");
                      setImageName("");
                    }}
                    className="text-amber-700 hover:text-rose-600 cursor-pointer"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}

              <div className="flex items-center gap-1.5">
                <input
                  ref={fileRef}
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => handlePickImage(e.target.files?.[0])}
                />
                <Button
                  type="button"
                  size="icon"
                  variant="outline"
                  onClick={() => fileRef.current?.click()}
                  title="拍题或上传作业图片"
                >
                  <Camera className="h-4 w-4 text-blue-600" />
                </Button>
                <Input
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      handleSend();
                    }
                  }}
                  placeholder="输入你的问题（如：为什么分母不变？）..."
                  className="flex-1 text-xs"
                />
                <Button
                  type="button"
                  size="icon"
                  onClick={() => handleSend()}
                  disabled={sending || (!question.trim() && !imageData)}
                >
                  {sending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Send className="h-4 w-4" />
                  )}
                </Button>
              </div>
              {messages.length > 0 && (
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={handleClear}
                    className="text-[11px] text-slate-400 hover:text-rose-600 cursor-pointer"
                  >
                    清空对话记录
                  </button>
                </div>
              )}
            </div>
          </>
        ) : (
          /* L2 Learner Memory Panel */
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            <div className="rounded-xl border border-teal-200/80 bg-teal-50/70 p-3 text-xs text-teal-900 space-y-1">
              <div className="font-bold flex items-center gap-1.5">
                <Sparkles className="h-3.5 w-3.5 text-teal-600" />
                什么是 L2 长期学习画像？
              </div>
              <p className="text-teal-800/90 leading-relaxed">
                系统会在每次改卷与对话中自动总结孩子的易错习惯、薄弱项和兴趣偏好（如喜欢乐高/恐龙），并在后续讲课、答疑与费曼课堂里自然贴合！家长也可以手动添加。
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-3 space-y-2">
              <div className="text-xs font-bold text-slate-800">➕ 手动补充孩子偏好 / 习惯</div>
              <div className="flex gap-2">
                <Select value={factCategory} onValueChange={setFactCategory}>
                  <SelectTrigger className="w-32 h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="preference">❤️ 兴趣类比</SelectItem>
                    <SelectItem value="error_pattern">⚠️ 易错习惯</SelectItem>
                    <SelectItem value="hint_style">💡 提示风格</SelectItem>
                    <SelectItem value="strength">🌟 优势强项</SelectItem>
                  </SelectContent>
                </Select>
                <Input
                  value={factValue}
                  onChange={(e) => setFactValue(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") handleAddFact();
                  }}
                  placeholder="如：喜欢用乐高积木举例、容易忘写单位"
                  className="h-8 flex-1 text-xs"
                />
                <Button size="sm" onClick={handleAddFact} disabled={savingFact || !factValue.trim()}>
                  <Plus className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>

            <div className="space-y-2">
              {facts.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">
                  暂无长期画像记录。批改一份试卷、在对话里说说爱好，或直接在上方添加一条试试！
                </div>
              ) : (
                facts.map((f) => (
                  <div
                    key={f.fact_id}
                    className="flex items-start justify-between gap-2 rounded-xl border border-slate-200/90 bg-white p-3 text-xs"
                  >
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant="secondary" className="text-[10.5px]">
                          {CAT_LABELS[f.category] || f.category}
                        </Badge>
                        <span className="text-[10.5px] text-slate-400">
                          来源: {f.source} · 置信度 {Math.round(f.confidence * 100)}%
                        </span>
                      </div>
                      <div className="text-slate-700 leading-relaxed">{f.fact_value}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDeleteFact(f.fact_id)}
                      className="shrink-0 text-slate-400 hover:text-rose-600 p-1 cursor-pointer"
                      title="删除这条画像"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
