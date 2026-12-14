import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthPage, resolveSafeRedirect } from "./AuthPage";

vi.mock("@/shared/api/auth", () => ({
  fetchAuthMe: vi.fn(),
  loginAccount: vi.fn(),
  registerAccount: vi.fn(),
  logoutAccount: vi.fn(),
}));

import { fetchAuthMe, loginAccount, registerAccount } from "@/shared/api/auth";

function renderAuthRoute(initialEntry = "/login", defaultMode: "login" | "register" = "login") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route path="/login" element={<AuthPage defaultMode="login" />} />
          <Route path="/register" element={<AuthPage defaultMode="register" />} />
          <Route path="/lessons" element={<div>LESSONS_HOME</div>} />
          <Route path="/exam" element={<div>EXAM_PAGE</div>} />
          <Route path="*" element={<AuthPage defaultMode={defaultMode} />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("AuthPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(fetchAuthMe).mockResolvedValue({
      auth_enabled: true,
      auth_provider: "fe_server",
      authenticated: false,
      invite_required: false,
      user: null,
      quota_today: {},
      quota_limits: {},
    });
  });

  it("switches between login and register tabs and validates password confirmation", async () => {
    renderAuthRoute("/login", "login");

    expect(await screen.findByText("fe/server 账号")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "立即登录" })).toBeInTheDocument();

    // Switch to register tab
    fireEvent.click(screen.getByRole("tab", { name: "新用户注册" }));
    expect(screen.getByLabelText("确认密码")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "xiaoming" } });
    fireEvent.change(screen.getByLabelText(/^密码/), { target: { value: "Password123" } });
    fireEvent.change(screen.getByLabelText("确认密码"), { target: { value: "Different123" } });
    fireEvent.click(screen.getByRole("button", { name: "创建账号并开始学习" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("两次输入的密码不一致");
    expect(registerAccount).not.toHaveBeenCalled();
  });

  it("submits login and redirects to safe target path", async () => {
    vi.mocked(loginAccount).mockResolvedValue({
      token: "a.b.c",
      auth_provider: "fe_server",
      user: {
        user_id: "fe_10",
        username: "xiaoming",
        display_name: "小明同学",
        student_id: "fe_u10",
        role: "student",
        source: "fe_server",
      },
    });

    renderAuthRoute("/login?redirect=%2Fexam", "login");
    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "xiaoming" } });
    fireEvent.change(screen.getByLabelText(/^密码/), { target: { value: "Password123" } });
    fireEvent.click(screen.getByRole("button", { name: "立即登录" }));

    await waitFor(() => {
      expect(loginAccount).toHaveBeenCalledWith({
        username: "xiaoming",
        password: "Password123",
      });
    });
    expect(await screen.findByText("EXAM_PAGE")).toBeInTheDocument();
  });

  it("blocks open redirects in resolveSafeRedirect", () => {
    expect(resolveSafeRedirect("/exam?tab=photo")).toBe("/exam?tab=photo");
    expect(resolveSafeRedirect("https://evil.example/phish")).toBe("/lessons");
    expect(resolveSafeRedirect("//evil.example")).toBe("/lessons");
    expect(resolveSafeRedirect("/login")).toBe("/lessons");
    expect(resolveSafeRedirect(null)).toBe("/lessons");
  });
});
