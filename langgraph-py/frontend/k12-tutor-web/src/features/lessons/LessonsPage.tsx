import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Loader2,
  Maximize2,
  Minimize2,
  PanelLeftOpen,
  Pin,
  PinOff,
  Play,
  Sparkles,
} from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";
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
import { cleanKnowledgeLabel, SyllabusSidebar } from "./SyllabusSidebar";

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
  const syllabusPinned = useOverlayStore((s) => s.syllabusPinned);
  const setSyllabusPinned = useOverlayStore((s) => s.setSyllabusPinned);
  const focusMode = useOverlayStore((s) => s.focusMode);
  const toggleFocusMode = useOverlayStore((s) => s.toggleFocusMode);

  const { data: info } = useSystemInfo();
  const [showAnswers, setShowAnswers] = useState(false);
  const [classroomMode, setClassroomMode] = useState(false);
  const [syllabusDrawerOpen, setSyllabusDrawerOpen] = useState(false);
  const prevScopeRef = useRef({ subject, grade, semester });

  const cfg = getSubjectConfig(subject);
  const ttsLive = Boolean(info?.tts_live);

  const syllabusQuery = useQuery({
    queryKey: ["syllabus", subject, grade, semester],
    queryFn: () => fetchSyllabus({ subject, grade, semester }),
    staleTime: 30 * 60 * 1000,
    gcTime: 60 * 60 * 1000,
  });

  const lessons = syllabusQuery.data?.lessons || [];
  const activeLessonId = routeLessonId || "";

  const { activeIdx, prevLesson, nextLesson, currentLessonMeta, quickStartLessons } =
    useMemo(() => {
      const idx = activeLessonId
        ? lessons.findIndex((l) => l.lesson_id === activeLessonId)
        : -1;
      const lectures = lessons.filter((l) => l.lesson_kind === "lecture");
      const quick = (lectures.length > 0 ? lectures : lessons).slice(0, 6);
      return {
        activeIdx: idx,
        prevLesson: idx > 0 ? lessons[idx - 1] : null,
        nextLesson: idx >= 0 && idx < lessons.length - 1 ? lessons[idx + 1] : null,
        currentLessonMeta: idx >= 0 ? lessons[idx] : null,
        quickStartLessons: quick,
      };
    }, [lessons, activeLessonId]);

  const hasMatchingLesson =
    Boolean(activeLessonId) && syllabusQuery.isSuccess && activeIdx >= 0;
  const isMismatchedLesson =
    Boolean(activeLessonId) && syllabusQuery.isSuccess && activeIdx < 0;

  // 切换学科 / 年级 / 学期时，退出当前课节与实景课堂，避免拿旧 lesson_id 请求新学期课表
  useEffect(() => {
    const prev = prevScopeRef.current;
    if (
      prev.subject !== subject ||
      prev.grade !== grade ||
      prev.semester !== semester
    ) {
      prevScopeRef.current = { subject, grade, semester };
      setShowAnswers(false);
      setClassroomMode(false);
      setSyllabusDrawerOpen(false);
      if (activeLessonId) {
        navigate("/lessons", { replace: true });
      }
    }
  }, [subject, grade, semester, activeLessonId, navigate]);

  // 直接刷新/访问不属于当前学期课表的 lessonId（例如本地缓存学段与 URL 不一致）时自动回退至本学期课表
  useEffect(() => {
    if (isMismatchedLesson) {
      setShowAnswers(false);
      setClassroomMode(false);
      setSyllabusDrawerOpen(false);
      navigate("/lessons", { replace: true });
    }
  }, [isMismatchedLesson, navigate]);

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
    enabled: hasMatchingLesson,
    staleTime: 30 * 60 * 1000,
    gcTime: 60 * 60 * 1000,
  });

  const handleSelectLesson = (lesson: LessonItem) => {
    setShowAnswers(false);
    setClassroomMode(false);
    setSyllabusDrawerOpen(false);
    navigate(`/lessons/${encodeURIComponent(lesson.lesson_id)}`);
  };

  useEffect(() => {
    if (!activeLessonId) {
      setAskTutorContext({
        route: "/lessons",
        lesson_id: undefined,
        lesson_title: undefined,
        knowledge_keys: undefined,
      });
      return;
    }
    const L = lessonQuery.data?.pack?.lesson;
    if (L && L.lesson_id === activeLessonId) {
      setAskTutorContext({
        route: `/lessons/${L.lesson_id}`,
        lesson_id: L.lesson_id,
        lesson_title: `${L.unit_title} · ${L.section_title}`,
        knowledge_keys: L.knowledge_keys,
      });
    }
  }, [activeLessonId, lessonQuery.data, setAskTutorContext]);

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

  // 未选课时展示左侧课表便于挑课；选课进入课堂后默认收起课表释放全宽，除非用户手动固定停靠且未开专注大屏
  const showDockedSyllabus =
    !focusMode && !classroomMode && (!activeLessonId || syllabusPinned);

  return (
    <div
      className={cn(
        "grid grid-cols-1 gap-4 items-start",
        showDockedSyllabus && "lg:grid-cols-[276px_minmax(0,1fr)]"
      )}
    >
      {showDockedSyllabus && (
        <SyllabusSidebar
          lessons={lessons}
          selectedLessonId={activeLessonId}
          isLoading={syllabusQuery.isLoading}
          onSelect={handleSelectLesson}
          onRefresh={() => syllabusQuery.refetch()}
          variant="docked"
          onCollapse={
            activeLessonId
              ? () => setSyllabusPinned(false)
              : undefined
          }
        />
      )}

      {/* Slide-over Syllabus Drawer when syllabus is hidden */}
      <Sheet open={syllabusDrawerOpen} onOpenChange={setSyllabusDrawerOpen}>
        <SheetContent side="left" className="w-[310px] sm:w-[340px] p-0 flex flex-col">
          <SheetHeader className="sr-only">
            <SheetTitle>本学期课表目录</SheetTitle>
          </SheetHeader>
          <SyllabusSidebar
            lessons={lessons}
            selectedLessonId={activeLessonId}
            isLoading={syllabusQuery.isLoading}
            onSelect={handleSelectLesson}
            onRefresh={() => syllabusQuery.refetch()}
            variant="drawer"
            onPinToSide={
              !focusMode && !classroomMode
                ? () => {
                    setSyllabusPinned(true);
                    setSyllabusDrawerOpen(false);
                  }
                : undefined
            }
          />
        </SheetContent>
      </Sheet>

      <div className="min-w-0 space-y-3">
        {/* Compact Classroom Navigation & Workspace Bar (shown whenever a lesson is active) */}
        {activeLessonId && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200/80 bg-white/95 px-3 py-2 shadow-2xs">
            <div className="flex items-center gap-2 min-w-0">
              {!showDockedSyllabus && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setSyllabusDrawerOpen(true)}
                  className="h-7.5 px-2.5 text-xs font-bold text-blue-700 border-blue-200 bg-blue-50/60 hover:bg-blue-100/70 shrink-0"
                >
                  <PanelLeftOpen className="h-3.5 w-3.5" />
                  课表目录 ({lessons.length})
                </Button>
              )}

              {currentLessonMeta && (
                <div className="flex items-center gap-1.5 text-xs text-slate-500 min-w-0">
                  <BookOpen className="h-3.5 w-3.5 shrink-0 text-slate-400 hidden sm:block" />
                  <span className="truncate hidden md:inline">
                    {currentLessonMeta.unit_title}
                  </span>
                  <span className="text-slate-300 hidden md:inline">/</span>
                  <span className="truncate font-bold text-slate-800">
                    {currentLessonMeta.section_title}
                  </span>
                  {activeIdx >= 0 && (
                    <span className="hidden sm:inline shrink-0 rounded-full bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-500">
                      {activeIdx + 1}/{lessons.length}
                    </span>
                  )}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-1.5 shrink-0">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!prevLesson}
                onClick={() => prevLesson && handleSelectLesson(prevLesson)}
                className="h-7 px-2 text-xs"
                title={prevLesson ? `上一节：${prevLesson.section_title}` : "已是第一节"}
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">上一节</span>
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!nextLesson}
                onClick={() => nextLesson && handleSelectLesson(nextLesson)}
                className="h-7 px-2 text-xs"
                title={nextLesson ? `下一节：${nextLesson.section_title}` : "已是最后一节"}
              >
                <span className="hidden sm:inline">下一节</span>
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>

              {!focusMode && !classroomMode && (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setSyllabusPinned(!syllabusPinned)}
                  className="hidden lg:inline-flex h-7 px-2 text-xs text-slate-600"
                  title={syllabusPinned ? "隐藏左侧课表，扩展课堂宽度" : "固定课表到左侧双栏"}
                >
                  {syllabusPinned ? (
                    <>
                      <PinOff className="h-3.5 w-3.5" />
                      隐藏课表
                    </>
                  ) : (
                    <>
                      <Pin className="h-3.5 w-3.5" />
                      固定课表
                    </>
                  )}
                </Button>
              )}

              <Button
                type="button"
                size="sm"
                variant={focusMode ? "amber" : "outline"}
                onClick={toggleFocusMode}
                className="h-7 px-2.5 text-xs"
                title={focusMode ? "退出全宽专注课堂 (Esc)" : "隐藏所有侧边栏，最大化课堂区域"}
              >
                {focusMode ? (
                  <>
                    <Minimize2 className="h-3.5 w-3.5" />
                    退出大屏
                  </>
                ) : (
                  <>
                    <Maximize2 className="h-3.5 w-3.5 text-blue-600" />
                    大屏上课
                  </>
                )}
              </Button>
            </div>
          </div>
        )}

        {!activeLessonId ? (
          <Card className="border-slate-200/90">
            <CardContent className="p-6 lg:p-8 space-y-5">
              <div className="flex flex-col items-center text-center space-y-2">
                <div className="text-4xl">🎨📘✨</div>
                <div className="text-base font-extrabold text-slate-900">
                  点选左侧任意一节{cfg.label}课节开始上课
                </div>
                <p className="max-w-lg text-xs leading-relaxed text-slate-500">
                  {cfg.emptyLessonHint} 进入课堂后课表会自动收起，把整块大屏留给 3D 互动模型、课本原页与口诀工坊。
                </p>
              </div>

              {quickStartLessons.length > 0 && (
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between text-xs font-bold text-slate-600">
                    <span>⚡ 快捷开课 · {grade}{semester} 精选正课</span>
                    <span className="text-[11px] font-normal text-slate-400">
                      点击即刻进入全宽互动微课
                    </span>
                  </div>
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
                    {quickStartLessons.map((item) => (
                      <button
                        key={item.lesson_id}
                        type="button"
                        onClick={() => handleSelectLesson(item)}
                        className="group rounded-xl border border-slate-200/90 bg-slate-50/50 p-3 text-left transition-all hover:border-blue-400 hover:bg-blue-50/50 hover:shadow-xs cursor-pointer"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-[11px] font-semibold text-blue-600">
                            {item.unit_title}
                          </span>
                          <Play className="h-3.5 w-3.5 shrink-0 text-slate-400 group-hover:text-blue-600 transition-colors" />
                        </div>
                        <div className="mt-1 truncate text-[13.5px] font-bold text-slate-900">
                          {item.section_title}
                        </div>
                        {item.knowledge_keys.length > 0 && (
                          <div className="mt-1 truncate text-[11px] text-slate-500">
                            {item.knowledge_keys
                              .slice(0, 2)
                              .map(cleanKnowledgeLabel)
                              .join(" · ")}
                          </div>
                        )}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        ) : syllabusQuery.error ? (
          <Card className="border-rose-200 bg-rose-50/70">
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-6 text-sm text-rose-700">
              <span>加载课表失败：{(syllabusQuery.error as Error).message}</span>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => syllabusQuery.refetch()}
                >
                  重试
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => navigate("/lessons", { replace: true })}
                >
                  返回本学期课表
                </Button>
              </div>
            </CardContent>
          </Card>
        ) : syllabusQuery.isLoading || isMismatchedLesson || lessonQuery.isLoading ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center gap-3 py-16 text-sm text-slate-500">
              <Loader2 className="h-6 w-6 animate-spin text-blue-600" />
              <div className="flex items-center gap-1.5 font-medium">
                <Sparkles className="h-4 w-4 text-amber-500" />
                {syllabusQuery.isLoading || isMismatchedLesson
                  ? `正在切换至 ${grade}${semester} 课表...`
                  : `正在生成${
                      subject === "英语"
                        ? " PEP 英语点读微课"
                        : "生动图解微课并匹配人教版课本原页"
                    }...`}
              </div>
            </CardContent>
          </Card>
        ) : lessonQuery.error ? (
          <Card className="border-rose-200 bg-rose-50/70">
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-6 text-sm text-rose-700">
              <span>加载课节失败：{(lessonQuery.error as Error).message}</span>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => lessonQuery.refetch()}
                >
                  重试
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => navigate("/lessons", { replace: true })}
                >
                  返回本学期课表
                </Button>
              </div>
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
