import { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink, Loader2, Play } from "lucide-react";
import { useLocation } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import type { VideoStoryboard } from "@/shared/api/types";
import { generateVideoStoryboard } from "@/shared/api/video";
import { useSystemInfo } from "@/shared/hooks/useSystemInfo";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import { StageFrame } from "./StageFrame";
import { VideoExportBar } from "./VideoExportBar";

const PRESETS = [
  { value: "math:08_分数加减法", label: "🥧 数学 · 同分母分数加法（切月饼）" },
  { value: "math:18_平面图形与周长", label: "📐 数学 · 长方形周长（红点绕边）" },
  { value: "math:02_加法和减法", label: "🔢 数学 · 万以内竖式加法（进位）" },
  { value: "en:Unit 1", label: "🎭 英语 · PEP Unit 1 双人纸偶剧场" },
  { value: "en:Unit 2", label: "🎨 英语 · PEP Unit 2 情景对话" },
];

interface AutoloadState {
  autoload?: {
    subject: string;
    lesson_id?: string;
    topic?: string;
    unit_hint?: string;
    grade: string;
    semester: string;
  };
}

export function VideoTheaterPage() {
  const location = useLocation();
  const { subject, studentId, grade, semester } = useProfileStore();
  const { data: info } = useSystemInfo();

  const [preset, setPreset] = useState("math:08_分数加减法");
  const [customTopic, setCustomTopic] = useState("");
  const [aspectRatio, setAspectRatio] = useState<"16:9" | "9:16">("16:9");
  const [characterId, setCharacterId] = useState("owl_teacher");
  const [bindTts, setBindTts] = useState(Boolean(info?.tts_live));

  const [loading, setLoading] = useState(false);
  const [storyboard, setStoryboard] = useState<VideoStoryboard | null>(null);
  const initedRef = useRef(false);

  const loadStoryboard = useCallback(
    async (payload: Parameters<typeof generateVideoStoryboard>[0]) => {
      setLoading(true);
      try {
        const res = await generateVideoStoryboard(payload);
        setStoryboard(res.storyboard);
        toast.success(`🎬 动画分镜已加载：${res.storyboard.title}`);
      } catch (err) {
        toast.error(`加载动画分镜失败：${(err as Error).message}`);
      } finally {
        setLoading(false);
      }
    },
    []
  );

  const loadFromControls = useCallback(() => {
    const trimmed = customTopic.trim();
    let subj: string = "数学";
    let topic = "";
    let unitHint = "Unit 1";

    if (trimmed) {
      subj = subject;
      topic = trimmed;
      unitHint = trimmed;
    } else if (preset.startsWith("en:")) {
      subj = "英语";
      unitHint = preset.slice(3);
    } else {
      subj = "数学";
      topic = preset.replace(/^math:/, "");
    }

    return loadStoryboard({
      subject: subj,
      student_id: studentId,
      topic,
      unit_hint: unitHint,
      grade: `小学${grade}`,
      semester,
      aspect_ratio: aspectRatio,
      character_id: characterId,
      bind_tts: bindTts,
    });
  }, [
    aspectRatio,
    bindTts,
    characterId,
    customTopic,
    grade,
    loadStoryboard,
    preset,
    semester,
    studentId,
    subject,
  ]);

  useEffect(() => {
    if (initedRef.current) return;
    initedRef.current = true;
    const navState = location.state as AutoloadState | null;
    if (navState?.autoload) {
      const a = navState.autoload;
      loadStoryboard({
        subject: a.subject,
        student_id: studentId,
        lesson_id: a.lesson_id,
        topic: a.topic,
        unit_hint: a.unit_hint,
        grade: a.grade,
        semester: a.semester,
        aspect_ratio: aspectRatio,
        character_id: characterId,
        bind_tts: Boolean(info?.tts_live),
      });
    } else {
      loadFromControls();
    }
  }, [
    aspectRatio,
    characterId,
    info?.tts_live,
    loadFromControls,
    loadStoryboard,
    location.state,
    studentId,
  ]);

  return (
    <Card>
      <CardHeader className="border-b border-slate-100">
        <CardTitle>🎬 卡通动画微课剧场（数学黑板 & 英语双人情景剧）</CardTitle>
        <Button variant="outline" size="sm" asChild>
          <a href="/video/stage" target="_blank" rel="noreferrer">
            <ExternalLink className="h-3.5 w-3.5" /> 全屏独立舞台
          </a>
        </Button>
      </CardHeader>

      <CardContent className="pt-4 space-y-4">
        {/* Controls */}
        <div className="flex flex-wrap items-center gap-2.5">
          <Select value={preset} onValueChange={setPreset}>
            <SelectTrigger className="w-auto min-w-[230px] text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {PRESETS.map((p) => (
                <SelectItem key={p.value} value={p.value}>
                  {p.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Input
            value={customTopic}
            onChange={(e) => setCustomTopic(e.target.value)}
            placeholder="或输入任意知识点 / Unit"
            className="w-48 text-xs"
          />

          <Select
            value={aspectRatio}
            onValueChange={(v) => setAspectRatio(v as "16:9" | "9:16")}
          >
            <SelectTrigger className="w-auto text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="16:9">16:9 横屏微课</SelectItem>
              <SelectItem value="9:16">9:16 竖屏短视频</SelectItem>
            </SelectContent>
          </Select>

          <Select value={characterId} onValueChange={setCharacterId}>
            <SelectTrigger className="w-auto text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="owl_teacher">🦉 猫头鹰博士</SelectItem>
              <SelectItem value="bear_teacher">🐻 暖心熊老师</SelectItem>
            </SelectContent>
          </Select>

          <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
            <Switch checked={bindTts} onCheckedChange={setBindTts} />
            启用后端配音
          </label>

          <Button size="sm" onClick={loadFromControls} disabled={loading}>
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            加载动画微课
          </Button>
        </div>

        {/* MP4 Export Bar */}
        <VideoExportBar storyboard={storyboard} />

        {/* Embedded Stage Iframe */}
        <StageFrame storyboard={storyboard} />

        {/* Storyboard Meta Summary */}
        {storyboard && (
          <div className="rounded-xl bg-slate-50 border border-slate-200/70 px-3.5 py-2.5 text-xs text-slate-600 space-y-1">
            <div>
              ✅ 已加载 <strong>{storyboard.title}</strong>（
              {storyboard.scenes.length} 幕 · 约{" "}
              {(storyboard.total_duration_ms / 1000).toFixed(1)} 秒 · 画幅{" "}
              {storyboard.aspect_ratio}）
            </div>
            {storyboard.math_verification_notes?.length > 0 && (
              <div className="text-teal-700">
                {storyboard.math_verification_notes.join(" ｜ ")}
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
