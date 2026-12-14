import { apiFetch, getStoredAuthToken, setStoredAuthToken } from "./client";
import type { AuthMeResponse, AuthSubmitResponse } from "./types";

export async function fetchAuthMe(): Promise<AuthMeResponse> {
  const res = await apiFetch<AuthMeResponse>("/api/auth/me");
  if (!res.authenticated && getStoredAuthToken()) {
    setStoredAuthToken(null);
  }
  return res;
}

export async function loginAccount(body: {
  username: string;
  password: string;
}): Promise<AuthSubmitResponse> {
  const res = await apiFetch<AuthSubmitResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(body),
  });
  if (res.token) {
    setStoredAuthToken(res.token);
  }
  return res;
}

export async function registerAccount(body: {
  username: string;
  password: string;
  display_name?: string;
  invite_code?: string;
}): Promise<AuthSubmitResponse> {
  const res = await apiFetch<AuthSubmitResponse>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(body),
  });
  if (res.token) {
    setStoredAuthToken(res.token);
  }
  return res;
}

export async function logoutAccount(): Promise<{ ok: boolean }> {
  try {
    return await apiFetch<{ ok: boolean }>("/api/auth/logout", {
      method: "POST",
    });
  } finally {
    setStoredAuthToken(null);
  }
}
