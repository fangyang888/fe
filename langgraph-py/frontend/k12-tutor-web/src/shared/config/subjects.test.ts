import { describe, expect, it } from "vitest";
import { getSubjectConfig, SUBJECT_LIST } from "./subjects";

describe("SubjectRegistry", () => {
  it("contains math and english subjects with distinct nav/exam configs", () => {
    expect(SUBJECT_LIST.map((s) => s.id)).toEqual(["数学", "英语"]);

    const math = getSubjectConfig("数学");
    expect(math.showVocabTab).toBe(false);
    expect(math.availableGrades).toContain("一年级");
    expect(math.examActions.some((a) => a.preset === "grade3_demo")).toBe(true);

    const english = getSubjectConfig("英语");
    expect(english.showVocabTab).toBe(true);
    expect(english.availableGrades).toEqual([
      "三年级",
      "四年级",
      "五年级",
      "六年级",
    ]);
    expect(english.examActions.some((a) => a.preset === "english_g3_demo")).toBe(
      true
    );
  });
});
