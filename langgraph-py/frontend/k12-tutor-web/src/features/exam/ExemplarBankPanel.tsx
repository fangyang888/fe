import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpenCheck,
  CheckCircle2,
  FileUp,
  Globe,
  Loader2,
  MapPin,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  deleteExemplar,
  deleteExemplarsBySource,
  getExemplarStats,
  importExemplarFile,
  listExemplars,
  syncOpenExemplars,
} from "@/shared/api/exam";
import type {
  ExemplarImportReport,
  OpenSourceSyncSummary,
  SubjectId,
} from "@/shared/api/types";

interface ExemplarBankPanelProps {
  defaultSubject: SubjectId;
  defaultGrade: string;
  defaultSemester: string;
}

const QUESTION_TYPE_LABELS: Record<string, string> = {
  choice: "选择题",
  fill_blank: "填空题",
  calculation: "计算题",
  word_problem: "应用题",
  reading_writing: "说理/读写",
  listening_choice: "听力选择",
  dictation: "听音拼写",
  sentence_order: "连词成句",
};

const TRACK_LABELS: Record<string, string> = {
  school_sync: "校内同步",
  olympiad_math: "🏆 奥数培优",
  olympiad_english: "🏆 竞赛英语·KET",
};

const REGION_PRESETS = [
  "全国通用",
  "北京海淀",
  "北京",
  "上海",
  "广东广州",
  "广东深圳",
  "广东",
  "湖北武汉",
  "浙江杭州",
  "江苏",
  "四川成都",
  "河南",
  "福建福州",
] as const;

export function ExemplarBankPanel({
  defaultSubject,
  defaultGrade,
  defaultSemester,
}: ExemplarBankPanelProps) {
  const queryClient = useQueryClient();

  const [file, setFile] = useState<File | null>(null);
  const [uploadSubject, setUploadSubject] = useState<string>(defaultSubject);
  const [uploadGrade, setUploadGrade] = useState<string>(defaultGrade);
  const [uploadSemester, setUploadSemester] = useState<string>(defaultSemester);
  const [uploadRegion, setUploadRegion] = useState<string>("auto");
  const [uploadTrack, setUploadTrack] = useState<string>("auto");
  const [parseMode, setParseMode] = useState<"auto" | "vision" | "text">("auto");
  const [uploading, setUploading] = useState(false);
  const [syncingOpen, setSyncingOpen] = useState(false);
  const [lastReport, setLastReport] = useState<ExemplarImportReport | null>(null);
  const [lastSync, setLastSync] = useState<OpenSourceSyncSummary | null>(null);

  const [filterSubject, setFilterSubject] = useState<string>("");
  const [filterTrack, setFilterTrack] = useState<string>("");
  const [filterRegion, setFilterRegion] = useState<string>("");

  const { data: stats, isLoading: loadingStats } = useQuery({
    queryKey: ["exemplar-stats"],
    queryFn: getExemplarStats,
  });

  const { data: listRes, isLoading: loadingList } = useQuery({
    queryKey: ["exemplars-list", filterSubject, filterTrack, filterRegion],
    queryFn: () =>
      listExemplars({
        subject: filterSubject || undefined,
        track: filterTrack || undefined,
        region: filterRegion || undefined,
        limit: 40,
      }),
  });

  const refreshAll = () => {
    queryClient.invalidateQueries({ queryKey: ["exemplar-stats"] });
    queryClient.invalidateQueries({ queryKey: ["exemplars-list"] });
    queryClient.invalidateQueries({ queryKey: ["system-info"] });
  };

  const handleImport = async () => {
    if (!file) {
      toast.error("请先选择一份真题卷 PDF、试卷照片或 Markdown 题单");
      return;
    }
    setUploading(true);
    try {
      const res = await importExemplarFile({
        file,
        subject: uploadSubject === "auto" ? undefined : uploadSubject,
        grade: uploadGrade === "auto" ? undefined : uploadGrade,
        semester: uploadSemester === "auto" ? undefined : uploadSemester,
        region: uploadRegion === "auto" ? undefined : uploadRegion,
        track: uploadTrack === "auto" ? undefined : uploadTrack,
        parse_mode: parseMode,
      });
      setLastReport(res.report);
      setFile(null);
      refreshAll();
      toast.success(
        `导入完成！拆出 ${res.report.extracted_count} 题，新增入库 ${res.report.added_count} 道真题母题`
      );
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setUploading(false);
    }
  };

  const handleSyncOpen = async () => {
    setSyncingOpen(true);
    try {
      const res = await syncOpenExemplars({ max_per_source: 600 });
      setLastSync(res.summary);
      refreshAll();
      toast.success(
        `开源题库同步完成！新增 ${res.summary.total_added} 题（重复跳过 ${res.summary.total_duplicates} 题），当前累计 ${res.summary.bank_total_after} 题`
      );
    } catch (err) {
      toast.error(`开源题库同步失败：${(err as Error).message}`);
    } finally {
      setSyncingOpen(false);
    }
  };

  const handleDeleteOne = async (id: string) => {
    try {
      await deleteExemplar(id);
      refreshAll();
      toast.success("已删除该母题");
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  const handleDeleteSource = async (sourceFile: string) => {
    try {
      const res = await deleteExemplarsBySource(sourceFile);
      refreshAll();
      toast.success(`已移除《${sourceFile}》（共 ${res.deleted_count} 题）`);
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  const exemplars = listRes?.exemplars ?? [];
  const availableRegions = Object.keys(stats?.by_region ?? {});

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="border-b border-slate-100 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2">
              <BookOpenCheck className="h-5 w-5 text-indigo-600" />
              真题母题库 · 分地区 / 校内同步 / 奥数 / KET 真题参考引擎
            </CardTitle>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge variant="default">
                累计母题：{loadingStats ? "..." : (stats?.total_exemplars ?? 0)} 题
              </Badge>
              <Badge variant="secondary">
                校内 {stats?.by_track?.["school_sync"] ?? 0} · 奥数 {stats?.by_track?.["olympiad_math"] ?? 0} · KET英语{" "}
                {stats?.by_track?.["olympiad_english"] ?? 0}
              </Badge>
              {availableRegions.length > 1 && (
                <Badge variant="teal">
                  <MapPin className="h-3 w-3 mr-1" />
                  已覆盖 {availableRegions.length} 个地区
                </Badge>
              )}
              <Badge variant="teal">
                <ShieldCheck className="h-3 w-3 mr-1" />
                验算通过：{stats?.verified_exemplars ?? 0} 题
              </Badge>
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-slate-500">
              上传各区单元/期末真题、奥数杯赛卷或 KET 真题 PDF/照片后，系统会自动拆题并标注地区与赛道；也可一键冷启动同步 GitHub 开源小学数学、好未来奥数与 KET 母题（¥0 费用，自动去重）。
            </p>
            <Button
              size="sm"
              variant="outline"
              onClick={handleSyncOpen}
              disabled={syncingOpen}
              className="shrink-0"
            >
              {syncingOpen ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Globe className="h-3.5 w-3.5 text-indigo-600" />
              )}
              {syncingOpen ? "正在同步 GitHub 开源题库..." : "一键同步开源题库（CMATH / 奥数 / KET · ¥0）"}
            </Button>
          </div>
        </CardHeader>

        <CardContent className="pt-4 space-y-4">
          <div className="rounded-xl border border-indigo-100 bg-indigo-50/40 p-3.5 space-y-3 text-xs">
            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-1.5">
                <span className="font-bold text-slate-700">学科：</span>
                <select
                  value={uploadSubject}
                  onChange={(e) => setUploadSubject(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold"
                >
                  <option value="auto">按文件名自动识别</option>
                  <option value="数学">数学</option>
                  <option value="英语">英语</option>
                </select>
              </label>

              <label className="flex items-center gap-1.5">
                <span className="font-bold text-slate-700">年级：</span>
                <select
                  value={uploadGrade}
                  onChange={(e) => setUploadGrade(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold"
                >
                  <option value="auto">按文件名自动识别</option>
                  {["一年级", "二年级", "三年级", "四年级", "五年级", "六年级"].map((g) => (
                    <option key={g} value={g}>
                      小学{g}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex items-center gap-1.5">
                <span className="font-bold text-slate-700">学期：</span>
                <select
                  value={uploadSemester}
                  onChange={(e) => setUploadSemester(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold"
                >
                  <option value="auto">按文件名自动识别</option>
                  <option value="上册">上册</option>
                  <option value="下册">下册</option>
                </select>
              </label>

              <label className="flex items-center gap-1.5">
                <span className="font-bold text-slate-700">赛道：</span>
                <select
                  value={uploadTrack}
                  onChange={(e) => setUploadTrack(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold"
                >
                  <option value="auto">按文件名自动识别</option>
                  <option value="school_sync">校内同步</option>
                  <option value="olympiad_math">奥数培优</option>
                  <option value="olympiad_english">竞赛英语·KET</option>
                </select>
              </label>

              <label className="flex items-center gap-1.5">
                <span className="font-bold text-slate-700">地区：</span>
                <select
                  value={uploadRegion}
                  onChange={(e) => setUploadRegion(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold"
                >
                  <option value="auto">按文件名自动识别</option>
                  {REGION_PRESETS.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex items-center gap-1.5">
                <span className="font-bold text-slate-700">PDF 解析模式：</span>
                <select
                  value={parseMode}
                  onChange={(e) => setParseMode(e.target.value as "auto" | "vision" | "text")}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold"
                >
                  <option value="auto">智能混合（默认推荐）</option>
                  <option value="vision">全页视觉识图（扫描卷/多图形推荐）</option>
                  <option value="text">纯文字层（速度最快）</option>
                </select>
              </label>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <input
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,.webp,.md,.txt,.json,.jsonl"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="block text-xs text-slate-700 file:mr-3 file:rounded-lg file:border-0 file:bg-indigo-600 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white hover:file:bg-indigo-700 cursor-pointer"
              />
              <Button size="sm" onClick={handleImport} disabled={uploading || !file}>
                {uploading ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <FileUp className="h-3.5 w-3.5" />
                )}
                {uploading ? "正在逐页拆题与验算..." : "解析并入库真题"}
              </Button>
            </div>
          </div>

          {lastSync && (
            <div className="rounded-xl border border-blue-200 bg-blue-50/70 p-3 text-xs text-blue-950 space-y-1">
              <div className="font-bold flex items-center gap-1.5">
                <Globe className="h-4 w-4 text-blue-600" />
                开源题库同步完成：新增 {lastSync.total_added} 题 · 重复跳过 {lastSync.total_duplicates} 题 · 库内总计{" "}
                {lastSync.bank_total_after} 题
              </div>
              <div className="flex flex-wrap gap-2 text-[11px]">
                {lastSync.sources.map((s) => (
                  <span
                    key={s.source}
                    className="rounded-md border border-blue-200 bg-white px-2 py-0.5"
                  >
                    <strong>{s.source}</strong>：+{s.added_count}（重复 {s.skipped_duplicate_count}
                    {s.error ? ` · 异常: ${s.error}` : ""}）
                  </span>
                ))}
              </div>
            </div>
          )}

          {lastReport && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 text-xs text-emerald-950 space-y-1">
              <div className="flex flex-wrap items-center gap-2 font-bold">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                <span>
                  《{lastReport.source_file}》导入完成（{lastReport.subject} · {lastReport.grade_num}年级
                  {lastReport.semester} · 处理 {lastReport.pages_processed} 页）
                </span>
              </div>
              <div>
                拆出 <strong>{lastReport.extracted_count}</strong> 题 ｜ 新增入库{" "}
                <strong>{lastReport.added_count}</strong> 题 ｜ 重复跳过 {lastReport.skipped_duplicate_count} 题 ｜ 确定性验算通过{" "}
                <strong>{lastReport.verified_count}</strong> 题（自动纠偏 {lastReport.auto_corrected_count} 题）
                {lastReport.answer_pages_merged > 0
                  ? ` ｜ 自动回填参考答案页 ${lastReport.answer_pages_merged} 页`
                  : ""}
              </div>
              {lastReport.warnings.length > 0 && (
                <div className="text-amber-800">提示：{lastReport.warnings.join("；")}</div>
              )}
            </div>
          )}

          {stats && stats.sources.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-xs font-bold text-slate-600">已导入真题来源文件：</div>
              <div className="flex flex-wrap gap-2">
                {stats.sources.map((src) => (
                  <div
                    key={`${src.source_file}-${src.grade_num}-${src.semester}`}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs"
                  >
                    <span className="font-semibold text-slate-800">{src.source_file}</span>
                    <span className="text-slate-500">
                      ({src.subject}·{src.grade_num}年{src.semester} · {src.count}题)
                    </span>
                    <button
                      type="button"
                      onClick={() => handleDeleteSource(src.source_file)}
                      className="text-slate-400 hover:text-rose-600 cursor-pointer"
                      title="删除该来源的全部母题"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-2.5 pt-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
                <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                母题库预览（最新 40 题）
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                {[
                  ["", "全部学科"],
                  ["数学", "数学"],
                  ["英语", "英语"],
                ].map(([val, lbl]) => (
                  <button
                    key={val || "all"}
                    type="button"
                    onClick={() => setFilterSubject(val)}
                    className={`rounded-lg px-2.5 py-1 font-semibold border cursor-pointer ${
                      filterSubject === val
                        ? "border-indigo-600 bg-indigo-600 text-white"
                        : "border-slate-200 bg-white text-slate-700"
                    }`}
                  >
                    {lbl}
                  </button>
                ))}
                <span className="text-slate-300">|</span>
                {[
                  ["", "全部赛道"],
                  ["school_sync", "校内同步"],
                  ["olympiad_math", "奥数培优"],
                  ["olympiad_english", "竞赛英语·KET"],
                ].map(([val, lbl]) => (
                  <button
                    key={val || "all-track"}
                    type="button"
                    onClick={() => setFilterTrack(val)}
                    className={`rounded-lg px-2.5 py-1 font-semibold border cursor-pointer ${
                      filterTrack === val
                        ? "border-amber-600 bg-amber-600 text-white"
                        : "border-slate-200 bg-white text-slate-700"
                    }`}
                  >
                    {lbl}
                  </button>
                ))}
                {availableRegions.length > 0 && (
                  <select
                    value={filterRegion}
                    onChange={(e) => setFilterRegion(e.target.value)}
                    className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-semibold text-slate-700"
                  >
                    <option value="">全部地区</option>
                    {availableRegions.map((reg) => (
                      <option key={reg} value={reg}>
                        {reg} ({stats?.by_region?.[reg] ?? 0})
                      </option>
                    ))}
                  </select>
                )}
              </div>
            </div>

            {loadingList ? (
              <div className="py-8 text-center text-xs text-slate-500">正在加载母题库...</div>
            ) : exemplars.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-200 py-8 text-center text-xs text-slate-500 space-y-1">
                <div>当前真题母题库还是空的（但出题时已自动接入人教版数学 12 册 + PEP 英语全 8 册教材与概念易错卡 RAG）。</div>
                <div>上传 1～3 份你认可的区统考/期末真题 PDF，出题风格和设坑精准度会立刻跃升！</div>
              </div>
            ) : (
              <div className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
                {exemplars.map((ex) => (
                  <div
                    key={ex.exemplar_id}
                    className="rounded-xl border border-slate-200/80 bg-white p-3 text-xs space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant="default">
                          {ex.subject} · {ex.grade_num}年级{ex.semester}
                        </Badge>
                        {ex.track && (
                          <Badge variant={ex.track === "school_sync" ? "secondary" : "amber"}>
                            {TRACK_LABELS[ex.track] || ex.track}
                          </Badge>
                        )}
                        {ex.region && (
                          <Badge variant="teal">📍 {ex.region}</Badge>
                        )}
                        <Badge variant="secondary">
                          {QUESTION_TYPE_LABELS[ex.question_type] || ex.question_type}
                        </Badge>
                        {ex.knowledge_keys.map((k) => (
                          <Badge key={k} variant="secondary">
                            {k}
                          </Badge>
                        ))}
                        {ex.verified_status !== "unverified" && (
                          <Badge variant="teal">{ex.verified_status}</Badge>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteOne(ex.exemplar_id)}
                        className="text-slate-400 hover:text-rose-600 cursor-pointer"
                        title="删除此母题"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="text-slate-900 whitespace-pre-wrap leading-relaxed">{ex.prompt}</div>
                    <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                      {ex.exact_answer && (
                        <span>
                          标答：<strong className="text-slate-700">{ex.exact_answer}</strong>
                        </span>
                      )}
                      {ex.trap_type && (
                        <span className="text-amber-700">设坑点：{ex.trap_type}</span>
                      )}
                      <span>
                        来源：{ex.source_file || "手动导入"} (P{ex.source_page}) · 已引用 {ex.usage_count} 次
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
