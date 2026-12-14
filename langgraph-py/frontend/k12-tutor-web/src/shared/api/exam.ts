import { ApiError, apiFetch, getStoredAuthToken } from "./client";
import type {
  ExamPaper,
  ExamPrintOptions,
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
  difficulty?: "easy" | "standard" | "challenge";
  num_questions?: number;
  unit_hint?: string;
  knowledge_keys?: string[];
  focus_favorites?: boolean;
  title?: string;
  synthesize_audio?: boolean;
}): Promise<GenerateExamResponse> {
  return apiFetch<GenerateExamResponse>("/api/exam/generate", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function exportExamPrintableHtml(body: {
  student_id?: string;
  paper?: ExamPaper;
  paper_id?: string;
  options?: Partial<ExamPrintOptions>;
  common_pitfalls?: Record<string, string>;
  download?: boolean;
}): Promise<string> {
  const headers = new Headers({ "Content-Type": "application/json" });
  const storedToken = getStoredAuthToken();
  if (storedToken) {
    headers.set("Authorization", `Bearer ${storedToken}`);
  }
  const resp = await fetch("/api/exam/export_html", {
    method: "POST",
    credentials: "include",
    headers,
    body: JSON.stringify(body),
  });
  const text = await resp.text();
  if (!resp.ok) {
    let msg = `导出打印版考卷失败 (${resp.status})`;
    try {
      const parsed = JSON.parse(text) as { error?: string };
      if (parsed.error) msg = parsed.error;
    } catch {
      // keep fallback msg
    }
    throw new ApiError(msg, resp.status);
  }
  return text;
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
  reference_paper?: ExamPaper;
  reference_paper_id?: string;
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
  reference_paper?: ExamPaper;
  reference_paper_id?: string;
  auto_save?: boolean;
}): Promise<PhotoGradeResponse> {
  return apiFetch<PhotoGradeResponse>("/api/exam/photo/grade", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
