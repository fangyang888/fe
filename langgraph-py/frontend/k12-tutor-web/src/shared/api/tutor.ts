import { apiFetch } from "./client";
import type {
  AskTutorReply,
  ChatHistoryMessage,
  GamificationProfile,
  LearnerFact,
  SubjectId,
  TutorPageContext,
} from "./types";

export function askTutor(body: {
  student_id: string;
  question: string;
  subject: SubjectId;
  grade: string;
  semester: string;
  session_id?: string;
  page_context?: TutorPageContext;
  image_data?: string;
  mime_type?: string;
}): Promise<AskTutorReply> {
  return apiFetch<AskTutorReply>("/api/tutor/ask", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchTutorHistory(
  studentId: string,
  sessionId = "default"
): Promise<{
  student_id: string;
  session_id: string;
  messages: ChatHistoryMessage[];
  facts: LearnerFact[];
}> {
  const sp = new URLSearchParams({ student_id: studentId, session_id: sessionId });
  return apiFetch(`/api/tutor/history?${sp.toString()}`);
}

export function clearTutorHistory(
  studentId: string,
  sessionId = "default"
): Promise<{ cleared: number }> {
  const sp = new URLSearchParams({ student_id: studentId, session_id: sessionId });
  return apiFetch(`/api/tutor/history?${sp.toString()}`, { method: "DELETE" });
}

export function fetchLearnerFacts(
  studentId: string
): Promise<{ student_id: string; count: number; facts: LearnerFact[] }> {
  const sp = new URLSearchParams({ student_id: studentId });
  return apiFetch(`/api/memory/facts?${sp.toString()}`);
}

export function upsertLearnerFact(body: {
  student_id: string;
  category: string;
  fact_key?: string;
  fact_value: string;
}): Promise<{ fact: LearnerFact }> {
  return apiFetch("/api/memory/facts", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function deleteLearnerFact(
  studentId: string,
  factId: string
): Promise<{ deleted: boolean; fact_id: string }> {
  const sp = new URLSearchParams({ student_id: studentId });
  return apiFetch(`/api/memory/facts/${encodeURIComponent(factId)}?${sp.toString()}`, {
    method: "DELETE",
  });
}

export function fetchGamification(studentId: string): Promise<GamificationProfile> {
  const sp = new URLSearchParams({ student_id: studentId });
  return apiFetch(`/api/student/gamification?${sp.toString()}`);
}
