import { apiFetch } from "./client";
import type { AudioCacheStats, AudioSyncResponse } from "./types";

export function synthesizeTTS(body: {
  text: string;
  voice?: string;
  rate?: number;
  fmt?: string;
  repeat?: number;
}): Promise<{ asset: Record<string, unknown>; audio_url: string }> {
  return apiFetch("/api/tts/synthesize", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchAudioStats(): Promise<AudioCacheStats> {
  return apiFetch<AudioCacheStats>("/api/audio/stats");
}

export function syncAudioCloud(): Promise<AudioSyncResponse> {
  return apiFetch<AudioSyncResponse>("/api/audio/sync", { method: "POST" });
}
