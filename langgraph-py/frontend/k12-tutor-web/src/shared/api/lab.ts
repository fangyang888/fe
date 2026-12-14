import { apiFetch } from "./client";
import type { InteractiveLabArtifact } from "./types";

export function fetchInteractiveLab(
  knowledgeKey: string,
  opts?: { title?: string; grade?: string }
): Promise<InteractiveLabArtifact> {
  const sp = new URLSearchParams();
  if (opts?.title) sp.set("title", opts.title);
  if (opts?.grade) sp.set("grade", opts.grade);
  const qs = sp.toString();
  return apiFetch<InteractiveLabArtifact>(
    `/api/lab/${encodeURIComponent(knowledgeKey)}${qs ? `?${qs}` : ""}`
  );
}

export function generateInteractiveLab(body: {
  knowledge_key: string;
  title?: string;
  grade?: string;
  force?: boolean;
}): Promise<InteractiveLabArtifact> {
  return apiFetch<InteractiveLabArtifact>("/api/lab/generate", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
