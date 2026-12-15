import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { LessonItem, MathLessonPack } from "@/shared/api/types";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import { LessonsPage } from "./LessonsPage";

vi.mock("@/shared/api/lesson", () => ({
  fetchSyllabus: vi.fn(),
  teachLesson: vi.fn(),
}));

vi.mock("@/shared/hooks/useSystemInfo", () => ({
  useSystemInfo: () => ({ data: { tts_live: false } }),
}));

vi.mock("./MathLessonView", () => ({
  MathLessonView: ({ pack }: { pack: MathLessonPack }) => (
    <div data-testid="math-lesson-view">{pack.lesson.section_title}</div>
  ),
}));

vi.mock("./EnglishLessonView", () => ({
  EnglishLessonView: () => <div data-testid="english-lesson-view">EN</div>,
}));

vi.mock("./LiveClassroomPanel", () => ({
  LiveClassroomPanel: () => <div data-testid="live-classroom">LIVE</div>,
}));

import { fetchSyllabus, teachLesson } from "@/shared/api/lesson";

const g3Lesson: LessonItem = {
  lesson_id: "g3_up_u07_s01",
  subject: "数学",
  grade: "小学三年级",
  semester: "上册",
  unit_index: 7,
  unit_title: "7 长方形和正方形",
  section_index: 1,
  section_title: "四边形",
  lesson_kind: "lecture",
  knowledge_keys: ["18_平面图形与周长"],
  doc_ids: [],
  source_file: "",
  breadcrumbs_path: "",
};

const g4Lesson: LessonItem = {
  lesson_id: "g4_dn_u01_s01",
  subject: "数学",
  grade: "小学四年级",
  semester: "下册",
  unit_index: 1,
  unit_title: "1. 小数的意义和读写法",
  section_index: 1,
  section_title: "小数的意义和读写法",
  lesson_kind: "lecture",
  knowledge_keys: ["10_小数的意义与运算"],
  doc_ids: [],
  source_file: "",
  breadcrumbs_path: "",
};

function makeMathPack(lesson: LessonItem): MathLessonPack {
  return {
    lesson,
    student_id: "fe_u2",
    step1_goal_and_hook: "",
    step2_core_breakdown: "",
    step3_spot_the_mistake: "",
    step4_micro_quiz: [],
    step5_memory_chant: "",
    allowed_knowledge_keys: lesson.knowledge_keys,
    evidence_paths: [],
    core_points: [],
    mistake_case: "",
    mistake_fix: "",
    visual_diagram: {
      kind: "concept_card",
      title: "",
      caption: "",
      params: {},
    },
    source_file_id: "",
    textbook_pages: [],
  };
}

function LocationProbe() {
  const loc = useLocation();
  return <div data-testid="location-path">{loc.pathname}</div>;
}

function renderLessons(initialPath: string) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>
        <LocationProbe />
        <Routes>
          <Route path="/lessons" element={<LessonsPage />} />
          <Route path="/lessons/:lessonId" element={<LessonsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("LessonsPage grade/semester/lessonId synchronization", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(fetchSyllabus).mockImplementation(async ({ grade, semester }) => {
      const lessons =
        grade === "三年级" && semester === "上册" ? [g3Lesson] : [g4Lesson];
      return {
        subject: "数学",
        grade,
        semester,
        count: lessons.length,
        allowed_knowledge_keys: [],
        lessons,
      };
    });
    vi.mocked(teachLesson).mockImplementation(async ({ lesson_id }) => ({
      pack: makeMathPack(lesson_id === g3Lesson.lesson_id ? g3Lesson : g4Lesson),
      markdown: "",
      textbook_pages: [],
    }));
  });

  it("redirects mismatched URL lessonId to /lessons without calling teachLesson", async () => {
    useProfileStore.setState({
      subject: "数学",
      studentId: "fe_u2",
      grade: "四年级",
      semester: "下册",
    });

    renderLessons("/lessons/g3_up_u07_s01");

    await waitFor(() => {
      expect(screen.getByTestId("location-path")).toHaveTextContent("/lessons");
    });
    expect(
      await screen.findByText(/快捷开课 · 四年级下册 精选正课/)
    ).toBeInTheDocument();
    expect(teachLesson).not.toHaveBeenCalled();
  });

  it("resets route to /lessons when grade/semester changes while viewing a lesson", async () => {
    useProfileStore.setState({
      subject: "数学",
      studentId: "fe_u2",
      grade: "三年级",
      semester: "上册",
    });

    renderLessons("/lessons/g3_up_u07_s01");

    expect(await screen.findByTestId("math-lesson-view")).toHaveTextContent(
      "四边形"
    );
    expect(teachLesson).toHaveBeenCalledTimes(1);
    expect(teachLesson).toHaveBeenCalledWith(
      expect.objectContaining({
        grade: "三年级",
        semester: "上册",
        lesson_id: "g3_up_u07_s01",
      })
    );

    act(() => {
      useProfileStore.getState().setGrade("四年级");
      useProfileStore.getState().setSemester("下册");
    });

    await waitFor(() => {
      expect(screen.getByTestId("location-path")).toHaveTextContent("/lessons");
    });
    expect(
      await screen.findByText(/快捷开课 · 四年级下册 精选正课/)
    ).toBeInTheDocument();
    // Never fires a mismatched teachLesson request for 四年级下册 + g3_up_u07_s01
    expect(teachLesson).toHaveBeenCalledTimes(1);
  });

  it("loads a valid lesson normally when lessonId matches the current syllabus", async () => {
    useProfileStore.setState({
      subject: "数学",
      studentId: "fe_u2",
      grade: "四年级",
      semester: "下册",
    });

    renderLessons("/lessons/g4_dn_u01_s01");

    expect(await screen.findByTestId("math-lesson-view")).toHaveTextContent(
      "小数的意义和读写法"
    );
    expect(teachLesson).toHaveBeenCalledTimes(1);
    expect(teachLesson).toHaveBeenCalledWith(
      expect.objectContaining({
        grade: "四年级",
        semester: "下册",
        lesson_id: "g4_dn_u01_s01",
      })
    );
  });
});
