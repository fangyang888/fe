import { apiFetch } from "./client";
import type {
  DueVocabResponse,
  GradedStoryPack,
  StoryWordGlossary,
  VocabReviewResponse,
} from "./types";

export function seedUnitVocab(body: {
  student_id: string;
  grade: string;
  semester: string;
  unit_hint: string;
}): Promise<{ count: number; words: Record<string, unknown>[] }> {
  return apiFetch("/api/english/vocab/seed", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchDueVocab(
  studentId: string,
  limit = 10,
  synthesizeAudio = false,
  mode = "dictation"
): Promise<DueVocabResponse> {
  const sp = new URLSearchParams({
    student_id: studentId,
    limit: String(limit),
    synthesize_audio: String(synthesizeAudio),
    mode,
  });
  return apiFetch<DueVocabResponse>(`/api/english/vocab/due?${sp.toString()}`);
}

export function submitVocabReview(body: {
  student_id: string;
  word: string;
  student_spelling: string;
  meaning_cn?: string;
  unit_key?: string;
  quiz_mode?: string;
  quality?: number;
}): Promise<VocabReviewResponse> {
  return apiFetch<VocabReviewResponse>("/api/english/vocab/review", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function generateGradedStory(body: {
  student_id: string;
  grade: string;
  semester: string;
  unit_hint?: string;
  custom_words?: string[];
  max_sentences?: number;
}): Promise<GradedStoryPack> {
  return apiFetch<GradedStoryPack>("/api/english/reader/story", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function lookupStoryWord(
  studentId: string,
  word: string,
  meaningCn?: string
): Promise<StoryWordGlossary> {
  const sp = new URLSearchParams({ student_id: studentId, word });
  if (meaningCn) sp.set("meaning_cn", meaningCn);
  return apiFetch<StoryWordGlossary>(`/api/english/reader/lookup?${sp.toString()}`);
}

export function quickAddVocabWord(body: {
  student_id: string;
  word: string;
  meaning_cn?: string;
  unit_key?: string;
}): Promise<{ record: Record<string, unknown> }> {
  return apiFetch("/api/english/vocab/quick_add", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
