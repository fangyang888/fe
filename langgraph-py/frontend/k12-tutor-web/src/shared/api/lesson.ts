import { apiFetch } from "./client";
import type {
  CheckQuizResponse,
  HintResponse,
  SubjectId,
  SyllabusResponse,
  TeachLessonResponse,
} from "./types";

export function fetchSyllabus(params: {
  subject: SubjectId;
  grade: string;
  semester: string;
  includeExercises?: boolean;
  unitFilter?: string;
}): Promise<SyllabusResponse> {
  const sp = new URLSearchParams({
    subject: params.subject,
    grade: params.grade,
    semester: params.semester,
    include_exercises: String(params.includeExercises ?? true),
  });
  if (params.unitFilter) sp.set("unit_filter", params.unitFilter);
  return apiFetch<SyllabusResponse>(`/api/syllabus?${sp.toString()}`);
}

export function teachLesson(body: {
  subject: SubjectId;
  student_id: string;
  grade: string;
  semester: string;
  lesson_id: string;
  show_answers?: boolean;
  synthesize_audio?: boolean;
}): Promise<TeachLessonResponse> {
  return apiFetch<TeachLessonResponse>("/api/lesson/teach", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function checkLessonQuiz(body: {
  subject: SubjectId;
  question_type?: string;
  question: string;
  student_answer: string;
  expected_answer: string;
}): Promise<CheckQuizResponse> {
  return apiFetch<CheckQuizResponse>("/api/lesson/check_quiz", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function requestLessonHint(body: {
  subject: SubjectId;
  question_type?: string;
  question: string;
  student_attempt: string;
  hint_level: number;
  grade?: string;
  expected_answer?: string;
  knowledge_key?: string;
}): Promise<HintResponse> {
  return apiFetch<HintResponse>("/api/lesson/hint", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
