import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Loader2, Sparkles } from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Card, CardContent } from "@/components/ui/card";
import { downloadLessonStandaloneHtml } from "@/shared/api/classroom";
import { fetchSyllabus, teachLesson } from "@/shared/api/lesson";
import type {
  EnglishLessonPack,
  LessonItem,
  MathLessonPack,
} from "@/shared/api/types";
import { getSubjectConfig } from "@/shared/config/subjects";
import { useSystemInfo } from "@/shared/hooks/useSystemInfo";
import { useOverlayStore } from "@/shared/stores/useOverlayStore";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import { EnglishLessonView } from "./EnglishLessonView";
import { LiveClassroomPanel } from "./LiveClassroomPanel";
import { MathLessonView } from "./MathLessonView";
import { SyllabusSidebar } from "./SyllabusSidebar";

function isEnglishPack(
  pack: MathLessonPack | EnglishLessonPack,
  respSubject?: string
): pack is EnglishLessonPack {
  return respSubject === "英语" || "step2_word_cards" in pack;
}

export function LessonsPage() {
  const { lessonId: routeLessonId } = useParams<{ lessonId?: string }>();
  const navigate = useNavigate();
  const { subject, studentId, grade, semester } = useProfileStore();
  const setAskTutorContext = useOverlayStore((s) => s.setAskTutorContext);
  const { data: info } = useSystemInfo();
  const [showAnswers, setShowAnswers] = useState(false);
  const [classroomMode, setClassroomMode] = useState(false);

  const cfg = getSubjectConfig(subject);
  const ttsLive = Boolean(info?.tts_live);

  const syllabusQuery = useQuery({
    queryKey: ["syllabus", subject, grade, semester],
    queryFn: () => fetchSyllabus({ subject, grade, semester }),
    staleTime: 5 * 60 * 1000,
  });

  const activeLessonId = routeLessonId || "";

  const lessonQuery = useQuery({
    queryKey: ["lesson-teach", subject, studentId, grade, semester, activeLessonId],
    queryFn: () =>
      teachLesson({
        subject,
        student_id: studentId,
        grade,
        semester,
        lesson_id: activeLessonId,
        show_answers: false,
      }),
    enabled: Boolean(activeLessonId),
    staleTime: 5 * 60 * 1000,
  });

  const handleSelectLesson = (lesson: LessonItem) => {
    setShowAnswers(false);
    setClassroomMode(false);
    navigate(`/lessons/${encodeURIComponent(lesson.lesson_id)}`);
  };

  useEffect(() => {
    const L = lessonQuery.data?.pack?.lesson;
    if (L) {
      setAskTutorContext({
        route: `/lessons/${L.lesson_id}`,
        lesson_id: L.lesson_id,
        lesson_title: `${L.unit_title} · ${L.section_title}`,
        knowledge_keys: L.knowledge_keys,
      });
    }
  }, [lessonQuery.data, setAskTutorContext]);

  const handleExportHtml = async () => {
    const L = lessonQuery.data?.pack?.lesson;
    try {
      await downloadLessonStandaloneHtml({
        student_id: studentId,
        subject,
        grade,
        semester,
        lesson_id: L?.lesson_id || activeLessonId,
        filename: `${L?.section_title || "k12_lesson"}_离线课件.html`,
      });
      toast.success("已导出离线独立 HTML 课件，平板/电脑双击即可离线打开！");
    } catch (err) {
      toast.error(`导出失败：${(err as Error).message}`);
    }
  };

  const handleWatchVideo = () => {
    const pack = lessonQuery.data?.pack;
    if (!pack) {
      navigate("/video");
      return;
    }
    const L = pack.lesson;
    navigate("/video", {
      state: {
        autoload: {
          subject,
          lesson_id: L.lesson_id,
          topic: L.knowledge_keys[0] || L.section_title || "",
          unit_hint: L.unit_title || "Unit 1",
          grade: L.grade || `小学${grade}`,
          semester: L.semester || semester,
        },
      },
    });
  };

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[320px_minmax(0,1fr)] items-start">
      <SyllabusSidebar
        lessons={syllabusQuery.data?.lessons || []}
        selectedLessonId={activeLessonId}
        isLoading={syllabusQuery.isLoading}
        onSelect={handleSelectLesson}
        onRefresh={() => syllabusQuery.refetch()}
      />

      <div className="min-w-0">
        {!activeLessonId ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center py-16 text-center space-y-2.5">
              <div className="text-4xl">🎨📘✨</div>
              <div className="text-base font-bold text-slate-900">
                点选左侧任意一节{cfg.label}课节
              </div>
              <p className="max-w-md text-xs leading-relaxed text-slate-500">
                {cfg.emptyLessonHint}
              </p>
            </CardContent>
          </Card>
        ) : lessonQuery.isLoading ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center gap-3 py-16 text-sm text-slate-500">
              <Loader2 className="h-6 w-6 animate-spin text-blue-600" />
              <div className="flex items-center gap-1.5 font-medium">
                <Sparkles className="h-4 w-4 text-amber-500" />
                正在生成
                {subject === "英语"
                  ? " PEP 英语点读微课"
                  : "生动图解微课并匹配人教版课本原页"}
                ...
              </div>
            </CardContent>
          </Card>
        ) : lessonQuery.error ? (
          <Card className="border-rose-200 bg-rose-50/70">
            <CardContent className="p-6 text-sm text-rose-700">
              加载课节失败：{(lessonQuery.error as Error).message}
            </CardContent>
          </Card>
        ) : lessonQuery.data ? (
          classroomMode ? (
            <LiveClassroomPanel
              studentId={studentId}
              subject={subject}
              grade={grade}
              semester={semester}
              lessonId={activeLessonId}
              ttsLive={ttsLive}
              onExit={() => setClassroomMode(false)}
            />
          ) : isEnglishPack(lessonQuery.data.pack, lessonQuery.data.subject) ? (
            <EnglishLessonView
              pack={lessonQuery.data.pack}
              textbookPages={lessonQuery.data.textbook_pages || []}
              showAnswers={showAnswers}
              onToggleAnswers={() => setShowAnswers((v) => !v)}
              onWatchVideo={handleWatchVideo}
              onOpenClassroom={() => setClassroomMode(true)}
              onExportHtml={handleExportHtml}
              ttsLive={ttsLive}
            />
          ) : (
            <MathLessonView
              pack={lessonQuery.data.pack}
              textbookPages={lessonQuery.data.textbook_pages || []}
              showAnswers={showAnswers}
              onToggleAnswers={() => setShowAnswers((v) => !v)}
              onWatchVideo={handleWatchVideo}
              onOpenClassroom={() => setClassroomMode(true)}
              onExportHtml={handleExportHtml}
              grade={grade}
              ttsLive={ttsLive}
            />
          )
        ) : null}
      </div>
    </div>
  );
}
