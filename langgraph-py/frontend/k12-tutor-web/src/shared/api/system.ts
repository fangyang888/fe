import { apiFetch } from "./client";
import type { DocDetailResponse, SystemInfoResponse } from "./types";

export function fetchSystemInfo(studentId: string): Promise<SystemInfoResponse> {
  return apiFetch<SystemInfoResponse>(
    `/api/info?student_id=${encodeURIComponent(studentId)}`
  );
}

export function fetchDocDetail(docId: string): Promise<DocDetailResponse> {
  return apiFetch<DocDetailResponse>(`/api/doc/${encodeURIComponent(docId)}`);
}
