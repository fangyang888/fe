import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { GradeOption, SemesterOption, SubjectId } from "@/shared/api/types";
import { getSubjectConfig } from "@/shared/config/subjects";

interface ProfileState {
  subject: SubjectId;
  studentId: string;
  grade: GradeOption;
  semester: SemesterOption;
  setSubject: (subject: SubjectId) => void;
  setStudentId: (studentId: string) => void;
  setGrade: (grade: GradeOption) => void;
  setSemester: (semester: SemesterOption) => void;
}

export const useProfileStore = create<ProfileState>()(
  persist(
    (set, get) => ({
      subject: "数学",
      studentId: "demo_xiaoming",
      grade: "三年级",
      semester: "上册",
      setSubject: (subject) => {
        const cfg = getSubjectConfig(subject);
        const curGrade = get().grade;
        const nextGrade = cfg.availableGrades.includes(curGrade)
          ? curGrade
          : cfg.availableGrades[0];
        set({ subject, grade: nextGrade });
      },
      setStudentId: (studentId) =>
        set({ studentId: studentId.trim() || "demo_xiaoming" }),
      setGrade: (grade) => set({ grade }),
      setSemester: (semester) => set({ semester }),
    }),
    {
      name: "k12-tutor-profile-v1",
    }
  )
);
