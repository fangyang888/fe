import { apiFetch } from "./client";
import type { PlanGenerateResponse, SubjectId } from "./types";

export function generateStudyPlan(body: {
  subject: SubjectId;
  student_id: string;
  horizon_days: number;
  daily_minutes: number;
  grade: string;
  semester: string;
}): Promise<PlanGenerateResponse> {
  return apiFetch<PlanGenerateResponse>("/api/plan/generate", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
