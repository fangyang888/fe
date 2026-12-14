import { apiFetch } from "./client";
import type {
  ExamPaper,
  GenerateExamResponse,
  GradeExamResponse,
  PhotoGradeResponse,
  PhotoRecognizeResponse,
  SubjectId,
} from "./types";

export function generateExam(body: {
  subject: SubjectId;
  student_id: string;
  grade: string;
  semester: string;
  preset?: string;
  mode?: string;
  num_questions?: number;
  unit_hint?: string;
  knowledge_keys?: string[];
  synthesize_audio?: boolean;
}): Promise<GenerateExamResponse> {
  return apiFetch<GenerateExamResponse>("/api/exam/generate", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function gradeExam(body: {
  student_id: string;
  paper: ExamPaper;
  student_answers: Record<string, string>;
  auto_save?: boolean;
}): Promise<GradeExamResponse> {
  return apiFetch<GradeExamResponse>("/api/exam/grade", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function recognizePhotoExam(body: {
  student_id: string;
  subject: SubjectId;
  grade: string;
  image_data?: string;
  mime_type?: string;
  ocr_hint_text?: string;
  paper_title?: string;
}): Promise<PhotoRecognizeResponse> {
  return apiFetch<PhotoRecognizeResponse>("/api/exam/photo/recognize", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function gradePhotoExam(body: {
  student_id: string;
  subject: SubjectId;
  grade: string;
  image_data?: string;
  mime_type?: string;
  ocr_hint_text?: string;
  paper_title?: string;
  auto_save?: boolean;
}): Promise<PhotoGradeResponse> {
  return apiFetch<PhotoGradeResponse>("/api/exam/photo/grade", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
