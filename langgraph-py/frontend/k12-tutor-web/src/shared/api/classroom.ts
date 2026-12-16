import { apiFetch } from "./client";
import type { ClassroomTurnResult, SubjectId } from "./types";

export function startClassroom(body: {
  student_id: string;
  subject: SubjectId;
  grade: string;
  semester: string;
  lesson_id?: string;
  synthesize_audio?: boolean;
}): Promise<ClassroomTurnResult> {
  return apiFetch<ClassroomTurnResult>("/api/classroom/start", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function submitClassroomTurn(body: {
  session_id: string;
  student_id: string;
  explanation?: string;
  audio_base64?: string;
  audio_format?: string;
  synthesize_audio?: boolean;
}): Promise<ClassroomTurnResult> {
  return apiFetch<ClassroomTurnResult>("/api/classroom/turn", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function downloadLessonPptx(body: {
  student_id: string;
  subject: SubjectId;
  grade: string;
  semester: string;
  lesson_id?: string;
  filename?: string;
}): Promise<void> {
  const resp = await fetch("/api/lesson/export_pptx", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    throw new Error(`导出 PPTX 课件失败 (${resp.status})`);
  }
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = body.filename || "k12_lesson_slides.pptx";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadLessonStandaloneHtml(body: {
  student_id: string;
  subject: SubjectId;
  grade: string;
  semester: string;
  lesson_id?: string;
  filename?: string;
}): Promise<void> {
  const resp = await fetch("/api/lesson/export_html", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    throw new Error(`导出离线课件失败 (${resp.status})`);
  }
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = body.filename || "k12_lesson_courseware.html";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
