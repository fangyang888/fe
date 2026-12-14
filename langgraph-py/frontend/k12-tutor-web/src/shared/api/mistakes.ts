import { apiFetch } from "./client";
import type {
  ExamQuestion,
  GenerateExamResponse,
  MistakeRecord,
  MistakesListResponse,
  RetryStartResponse,
  RetrySubmitResponse,
  SubjectId,
  VariantVerifyResponse,
} from "./types";

export function fetchMistakes(
  studentId: string,
  favoritesOnly = false
): Promise<MistakesListResponse> {
  const favParam = favoritesOnly ? "&favorites_only=true" : "";
  return apiFetch<MistakesListResponse>(
    `/api/mistakes?student_id=${encodeURIComponent(studentId)}${favParam}`
  );
}

export function toggleMistakeFavorite(body: {
  student_id: string;
  mistake_id?: string;
  paper_id?: string;
  question_id?: string;
  is_favorite: boolean;
  knowledge_key?: string;
  mistake_type?: string;
  student_answer?: string;
  question_snapshot?: Record<string, unknown>;
}): Promise<{ mistake: MistakeRecord | null; is_favorite: boolean }> {
  return apiFetch<{ mistake: MistakeRecord | null; is_favorite: boolean }>(
    "/api/mistakes/favorite",
    {
      method: "POST",
      body: JSON.stringify(body),
    }
  );
}

export function buildPaperFromMistakes(body: {
  student_id: string;
  mode?: "original" | "variant";
  favorites_only?: boolean;
  mistake_ids?: string[];
  subject?: SubjectId;
  grade?: string;
  semester?: string;
  num_questions?: number;
  title?: string;
}): Promise<GenerateExamResponse> {
  return apiFetch<GenerateExamResponse>("/api/mistakes/build_paper", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function startMistakeRetry(body: {
  student_id: string;
  mistake_id: string;
  grade: string;
  hint_level?: number;
}): Promise<RetryStartResponse> {
  return apiFetch<RetryStartResponse>("/api/mistakes/retry/start", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function submitMistakeRetry(body: {
  student_id: string;
  mistake_id: string;
  retry_answer: string;
  current_hint_level: number;
  grade: string;
  semester: string;
}): Promise<RetrySubmitResponse> {
  return apiFetch<RetrySubmitResponse>("/api/mistakes/retry/submit", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function verifyMistakeVariant(body: {
  student_id: string;
  mistake_id: string;
  variant_question: ExamQuestion;
  student_answer: string;
  grade: string;
}): Promise<VariantVerifyResponse> {
  return apiFetch<VariantVerifyResponse>("/api/mistakes/variant/verify", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
