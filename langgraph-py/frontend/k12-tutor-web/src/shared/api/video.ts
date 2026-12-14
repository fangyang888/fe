import { apiFetch } from "./client";
import type {
  ExportPrerequisites,
  StoryboardResponse,
  VideoExportResult,
  VideoJobStatus,
  VideoStoryboard,
} from "./types";

export function fetchVideoPrerequisites(): Promise<ExportPrerequisites> {
  return apiFetch<ExportPrerequisites>("/api/video/prerequisites");
}

export function generateVideoStoryboard(body: {
  subject: string;
  student_id: string;
  lesson_id?: string;
  topic?: string;
  unit_hint?: string;
  grade: string | number;
  semester: string;
  aspect_ratio?: "16:9" | "9:16";
  character_id?: string;
  bind_tts?: boolean;
  fps?: number;
}): Promise<StoryboardResponse> {
  return apiFetch<StoryboardResponse>("/api/video/storyboard", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function startVideoRender(body: {
  storyboard: VideoStoryboard;
  quality?: "1080p" | "720p";
  overwrite?: boolean;
  backup_to_feishu?: boolean;
  sync?: boolean;
}): Promise<{
  job_id?: string;
  status: "running" | "done";
  result?: VideoExportResult;
  download_mp4_url?: string;
  download_srt_url?: string;
}> {
  return apiFetch("/api/video/render", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchVideoJobStatus(jobId: string): Promise<VideoJobStatus> {
  return apiFetch<VideoJobStatus>(
    `/api/video/jobs/${encodeURIComponent(jobId)}`
  );
}
