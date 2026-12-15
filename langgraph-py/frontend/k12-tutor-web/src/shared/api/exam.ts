import { ApiError, apiFetch, getStoredAuthToken } from "./client";
import type {
  ExamExemplar,
  ExamPaper,
  ExamPrintOptions,
  ExemplarImportReport,
  ExemplarStatsResponse,
  GenerateExamResponse,
  GradeExamResponse,
  OpenSourceSyncSummary,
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
  region?: string;
  track?: string;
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

export function getExemplarStats(): Promise<ExemplarStatsResponse> {
  return apiFetch<ExemplarStatsResponse>("/api/exemplars/stats", {
    method: "GET",
  });
}

export function listExemplars(params?: {
  subject?: string;
  grade?: string;
  semester?: string;
  topic?: string;
  source_file?: string;
  region?: string;
  track?: string;
  limit?: number;
}): Promise<{ exemplars: ExamExemplar[]; count: number }> {
  const qs = new URLSearchParams();
  if (params?.subject) qs.set("subject", params.subject);
  if (params?.grade) qs.set("grade", params.grade);
  if (params?.semester) qs.set("semester", params.semester);
  if (params?.topic) qs.set("topic", params.topic);
  if (params?.source_file) qs.set("source_file", params.source_file);
  if (params?.region) qs.set("region", params.region);
  if (params?.track) qs.set("track", params.track);
  if (params?.limit) qs.set("limit", String(params.limit));
  const query = qs.toString();
  return apiFetch<{ exemplars: ExamExemplar[]; count: number }>(
    `/api/exemplars${query ? `?${query}` : ""}`,
    { method: "GET" }
  );
}

export async function importExemplarFile(params: {
  file: File;
  subject?: string;
  grade?: string;
  semester?: string;
  unit_hint?: string;
  region?: string;
  track?: string;
  parse_mode?: "auto" | "vision" | "text";
  max_pages?: number;
}): Promise<{ report: ExemplarImportReport; stats: ExemplarStatsResponse }> {
  const form = new FormData();
  form.append("file", params.file);
  if (params.subject) form.append("subject", params.subject);
  if (params.grade) form.append("grade", params.grade);
  if (params.semester) form.append("semester", params.semester);
  if (params.unit_hint) form.append("unit_hint", params.unit_hint);
  if (params.region) form.append("region", params.region);
  if (params.track) form.append("track", params.track);
  if (params.parse_mode) form.append("parse_mode", params.parse_mode);
  if (params.max_pages) form.append("max_pages", String(params.max_pages));

  const headers = new Headers();
  const storedToken = getStoredAuthToken();
  if (storedToken) {
    headers.set("Authorization", `Bearer ${storedToken}`);
  }
  const resp = await fetch("/api/exemplars/import", {
    method: "POST",
    credentials: "include",
    headers,
    body: form,
  });
  const text = await resp.text();
  let data: unknown = null;
  try {
    data = JSON.parse(text);
  } catch {
    // ignore parse failure
  }
  if (!resp.ok) {
    let errMsg = `真题导入失败 (${resp.status})`;
    if (data && typeof data === "object" && "error" in data) {
      const rawErr = (data as { error?: unknown }).error;
      if (rawErr) errMsg = String(rawErr);
    }
    throw new ApiError(errMsg, resp.status);
  }
  return data as { report: ExemplarImportReport; stats: ExemplarStatsResponse };
}

export function syncOpenExemplars(body?: {
  sources?: string[];
  max_per_source?: number;
}): Promise<{ summary: OpenSourceSyncSummary; stats: ExemplarStatsResponse }> {
  return apiFetch<{ summary: OpenSourceSyncSummary; stats: ExemplarStatsResponse }>(
    "/api/exemplars/sync_open",
    {
      method: "POST",
      body: JSON.stringify(body ?? {}),
    }
  );
}

export function deleteExemplar(exemplarId: string): Promise<{ exemplar_id: string; deleted: boolean }> {
  return apiFetch<{ exemplar_id: string; deleted: boolean }>(
    `/api/exemplars/${encodeURIComponent(exemplarId)}`,
    { method: "DELETE" }
  );
}

export function deleteExemplarsBySource(sourceFile: string): Promise<{ source_file: string; deleted_count: number }> {
  return apiFetch<{ source_file: string; deleted_count: number }>(
    `/api/exemplars/source?source_file=${encodeURIComponent(sourceFile)}`,
    { method: "DELETE" }
  );
}
