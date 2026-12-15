import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { LessonItem } from "@/shared/api/types";
import { cleanKnowledgeLabel, SyllabusSidebar } from "./SyllabusSidebar";

const sampleLessons: LessonItem[] = [
  {
    lesson_id: "g3_u8_l1",
    subject: "数学",
    grade: "三年级",
    semester: "上册",
    unit_index: 8,
    unit_title: "8 分数的初步认识",
    section_index: 1,
    section_title: "分数的简单应用",
    lesson_kind: "lecture",
    knowledge_keys: ["07_分数的意义与大小", "08_分数加减法"],
    doc_ids: [],
    source_file: "",
    breadcrumbs_path: "",
  },
  {
    lesson_id: "g3_u8_e1",
    subject: "数学",
    grade: "三年级",
    semester: "上册",
    unit_index: 8,
    unit_title: "8 分数的初步认识",
    section_index: 2,
    section_title: "练习二十二",
    lesson_kind: "exercise",
    knowledge_keys: ["08_分数加减法"],
    doc_ids: [],
    source_file: "",
    breadcrumbs_path: "",
  },
  {
    lesson_id: "g3_u9_l1",
    subject: "数学",
    grade: "三年级",
    semester: "上册",
    unit_index: 9,
    unit_title: "9 数学广角-集合",
    section_index: 1,
    section_title: "集合思想",
    lesson_kind: "lecture",
    knowledge_keys: ["26_应用题常见数量关系"],
    doc_ids: [],
    source_file: "",
    breadcrumbs_path: "",
  },
  {
    lesson_id: "g3_u9_e1",
    subject: "数学",
    grade: "三年级",
    semester: "上册",
    unit_index: 9,
    unit_title: "9 数学广角-集合",
    section_index: 2,
    section_title: "练习二十三",
    lesson_kind: "exercise",
    knowledge_keys: ["26_应用题常见数量关系"],
    doc_ids: [],
    source_file: "",
    breadcrumbs_path: "",
  },
];

describe("SyllabusSidebar redesigned accordion & controls", () => {
  it("strips technical numeric/en prefixes from knowledge labels", () => {
    expect(cleanKnowledgeLabel("07_分数的意义与大小")).toBe("分数的意义与大小");
    expect(cleanKnowledgeLabel("en_09_be_verb")).toBe("be verb");
  });

  it("defaults to expanding only the first unit, filters by lecture/exercise, and triggers collapse", () => {
    const onSelect = vi.fn();
    const onCollapse = vi.fn();

    render(
      <SyllabusSidebar
        lessons={sampleLessons}
        isLoading={false}
        onSelect={onSelect}
        onRefresh={() => {}}
        onCollapse={onCollapse}
      />
    );

    // First unit is open, second unit is collapsed by default
    expect(screen.getByText("分数的简单应用")).toBeInTheDocument();
    expect(screen.getByText("练习二十二")).toBeInTheDocument();
    expect(screen.queryByText("集合思想")).not.toBeInTheDocument();

    // Expand second unit
    fireEvent.click(screen.getByRole("button", { name: /9 数学广角-集合/ }));
    expect(screen.getByText("集合思想")).toBeInTheDocument();

    // Filter to lectures only -> hides exercises
    fireEvent.click(screen.getByRole("button", { name: /正课 2/ }));
    expect(screen.getByText("分数的简单应用")).toBeInTheDocument();
    expect(screen.queryByText("练习二十二")).not.toBeInTheDocument();

    // Select a lesson
    fireEvent.click(screen.getByText("分数的简单应用"));
    expect(onSelect).toHaveBeenCalledWith(sampleLessons[0]);

    // Collapse syllabus
    fireEvent.click(screen.getByRole("button", { name: "隐藏课表" }));
    expect(onCollapse).toHaveBeenCalledTimes(1);
  });
});
