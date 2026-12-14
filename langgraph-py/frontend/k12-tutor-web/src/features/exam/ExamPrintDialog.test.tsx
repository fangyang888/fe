import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ExamPaper } from "@/shared/api/types";
import { ExamPrintDialog } from "./ExamPrintDialog";

const exportMock = vi.fn();

vi.mock("@/shared/api/exam", () => ({
  exportExamPrintableHtml: (...args: unknown[]) => exportMock(...args),
}));

const samplePaper: ExamPaper = {
  paper_id: "gen_unit_01",
  title: "小学三年级上册·分数单元测验卷",
  student_id: "demo_xiaoming",
  grade: "小学三年级上册",
  subject: "数学",
  questions: [
    {
      question_id: "q1",
      seq_no: 1,
      question_type: "calculation",
      prompt: "计算：1/8 + 3/8 =",
      max_score: 50,
      knowledge_keys: ["08_分数加减法"],
      exact_answer: "1/2",
    },
    {
      question_id: "q2",
      seq_no: 2,
      question_type: "word_problem",
      prompt: "正方形边长 15 厘米，求周长？",
      max_score: 50,
      knowledge_keys: ["18_平面图形与周长"],
      exact_answer: "60厘米",
      require_unit: "厘米",
    },
  ],
};

describe("ExamPrintDialog", () => {
  beforeEach(() => {
    exportMock.mockReset();
    exportMock.mockResolvedValue("<html><body><h1>A4 试卷预览</h1></body></html>");
  });

  it("loads printable A4 preview and refreshes options when toggled", async () => {
    render(
      <ExamPrintDialog
        open={true}
        onOpenChange={() => {}}
        paper={samplePaper}
      />
    );

    await waitFor(() => {
      expect(exportMock).toHaveBeenCalledTimes(1);
    });
    expect(exportMock.mock.calls[0][0]).toMatchObject({
      paper: samplePaper,
      options: {
        include_answer_key: false,
        answer_key_only: false,
        layout: "standard",
      },
    });

    fireEvent.click(screen.getByRole("button", { name: "学生卷 + 答案页" }));
    await waitFor(() => {
      expect(exportMock).toHaveBeenCalledTimes(2);
    });
    expect(exportMock.mock.calls[1][0]).toMatchObject({
      options: {
        include_answer_key: true,
        answer_key_only: false,
      },
    });
  });
});
