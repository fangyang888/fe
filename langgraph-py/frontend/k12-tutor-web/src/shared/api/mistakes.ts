import { apiFetch } from "./client";
import type {
  ExamQuestion,
  MistakesListResponse,
  RetryStartResponse,
  RetrySubmitResponse,
  VariantVerifyResponse,
} from "./types";

export function fetchMistakes(studentId: string): Promise<MistakesListResponse> {
  return apiFetch<MistakesListResponse>(
    `/api/mistakes?student_id=${encodeURIComponent(studentId)}`
  );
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
