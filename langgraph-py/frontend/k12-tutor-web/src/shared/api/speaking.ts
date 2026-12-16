import { apiFetch } from "./client";
import type {
  RoleplayScenario,
  RoleplayTurnReply,
  SpeakingScoreReport,
} from "./types";

export function evaluateSpeaking(body: {
  student_id: string;
  target_text: string;
  spoken_text?: string;
  audio_base64?: string;
  audio_format?: string;
  unit_key?: string;
}): Promise<SpeakingScoreReport> {
  return apiFetch<SpeakingScoreReport>("/api/english/speaking/evaluate", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchRoleplayScenarios(): Promise<{ scenarios: RoleplayScenario[] }> {
  return apiFetch("/api/english/roleplay/scenarios");
}

export function startRoleplay(body: {
  student_id: string;
  scenario_id: string;
  grade: string;
  semester: string;
  unit_hint?: string;
  synthesize_audio?: boolean;
}): Promise<RoleplayTurnReply> {
  return apiFetch<RoleplayTurnReply>("/api/english/roleplay/start", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function submitRoleplayTurn(body: {
  session_id: string;
  student_id: string;
  scenario_id: string;
  student_reply?: string;
  audio_base64?: string;
  audio_format?: string;
  synthesize_audio?: boolean;
}): Promise<RoleplayTurnReply> {
  return apiFetch<RoleplayTurnReply>("/api/english/roleplay/turn", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
