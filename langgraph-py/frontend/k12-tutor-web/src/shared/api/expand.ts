import { apiFetch } from "./client";
import type { ExpandResponse, SubjectId } from "./types";

export function runKnowledgeExpand(body: {
  subject: SubjectId;
  topic: string;
  mode: "expand" | "deep_dive";
  direction?: "all" | "prereq" | "contrast" | "extension";
  grade: string;
  semester: string;
}): Promise<ExpandResponse> {
  return apiFetch<ExpandResponse>("/api/expand", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
