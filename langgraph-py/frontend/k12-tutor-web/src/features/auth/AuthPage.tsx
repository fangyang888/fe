import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  BookOpen,
  Camera,
  CheckCircle2,
  Eye,
  EyeOff,
  FlaskConical,
  GraduationCap,
  KeyRound,
  Link2,
  Loader2,
  Lock,
  LogOut,
  Mic,
  ShieldCheck,
  UserPlus,
} from "lucide-react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  fetchAuthMe,
  loginAccount,
  logoutAccount,
  registerAccount,
} from "@/shared/api/auth";
import { useProfileStore } from "@/shared/stores/useProfileStore";

export type AuthMode = "login" | "register";

export function resolveSafeRedirect(raw: string | null): string {
  if (!raw) return "/lessons";
  const trimmed = raw.trim();
  if (
    !trimmed.startsWith("/") ||
    trimmed.startsWith("//") ||
    trimmed.startsWith("/login") ||
    trimmed.startsWith("/register")
  ) {
    return "/lessons";
  }
  return trimmed;
}

const HIGHLIGHTS = [
  {
    icon: BookOpen,
    title: "人教版数学 & PEP 英语同步微课",
    desc: "5 步互动讲解 + 三阶启发脚手架，紧扣课标不超纲",
  },
  {
    icon: FlaskConical,
    title: "可拖拽互动实验室 & 费曼活课堂",
    desc: "把抽象分数、周长、多边形变成孩子亲手拖拉的小实验",
  },
  {
    icon: Camera,
    title: "拍照批改 & 错题三步消错闭环",
    desc: "SymPy 精确验算 + 艾宾浩斯遗忘曲线，错一题会一类",
  },
  {
    icon: Mic,
    title: "英语逐词口语评测 & 情景角色扮演",
    desc: "逐词打分纠音 + 自然情景对话，孩子敢开口说英语",
  },
];

export function AuthPage({ defaultMode = "login" }: { defaultMode?: AuthMode }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const setStudentId = useProfileStore((s) => s.setStudentId);

  const [mode, setMode] = useState<AuthMode>(defaultMode);
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [showInviteInput, setShowInviteInput] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setMode(defaultMode);
    setFormError("");
  }, [defaultMode]);

  const authQuery = useQuery({
    queryKey: ["auth-me"],
    queryFn: fetchAuthMe,
    retry: false,
    staleTime: 30 * 1000,
  });

  const redirectTarget = resolveSafeRedirect(searchParams.get("redirect"));
  const authProvider = authQuery.data?.auth_provider || "local";
  const isFeServer = authProvider === "fe_server";
  const inviteRequired = Boolean(authQuery.data?.invite_required);
  const authEnabled = Boolean(authQuery.data?.auth_enabled);
  const currentUser = authQuery.data?.authenticated ? authQuery.data.user : null;

  const switchMode = (nextMode: AuthMode) => {
    setMode(nextMode);
    setFormError("");
    const targetPath = nextMode === "login" ? "/login" : "/register";
    if (location.pathname !== targetPath) {
      navigate(`${targetPath}${location.search}`, { replace: true });
    }
  };

  const handleLogoutCurrent = async () => {
    try {
      await logoutAccount();
      toast.info("已退出当前账号");
      await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
      await queryClient.invalidateQueries({ queryKey: ["system-info"] });
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError("");

    const cleanUser = username.trim();
    if (cleanUser.length < 2 || cleanUser.length > 32) {
      setFormError("用户名长度须为 2–32 个字符");
      return;
    }
    if (!password) {
      setFormError("请输入密码");
      return;
    }
    if (mode === "register") {
      if (password.length < 6 || password.length > 64 || !password.trim()) {
        setFormError("注册密码须为 6–64 位，且不能全部为空格");
        return;
      }
      if (password !== confirmPassword) {
        setFormError("两次输入的密码不一致，请重新确认");
        return;
      }
      if (inviteRequired && !inviteCode.trim()) {
        setFormError("请填写内测邀请码");
        return;
      }
    }

    setSubmitting(true);
    try {
      const res =
        mode === "login"
          ? await loginAccount({ username: cleanUser, password })
          : await registerAccount({
              username: cleanUser,
              password,
              display_name: displayName.trim() || cleanUser,
              invite_code: inviteCode.trim(),
            });
      setStudentId(res.user.student_id);
      toast.success(
        mode === "login"
          ? `欢迎回来，${res.user.display_name}！`
          : `注册成功，欢迎加入，${res.user.display_name}！`
      );
      await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
      await queryClient.invalidateQueries({ queryKey: ["system-info"] });
      navigate(redirectTarget, { replace: true });
    } catch (err) {
      const msg = (err as Error).message || "操作失败，请稍后重试";
      setFormError(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen w-full bg-slate-50 grid lg:grid-cols-12">
      {/* Left Showcase Column (Desktop) */}
      <div className="relative hidden lg:flex lg:col-span-5 xl:col-span-6 flex-col justify-between overflow-hidden bg-gradient-to-br from-slate-900 via-blue-950 to-teal-900 p-10 xl:p-14 text-white">
        <div
          className="pointer-events-none absolute inset-0 opacity-25"
          style={{
            backgroundImage:
              "radial-gradient(circle at 20% 20%, rgba(56,189,248,0.45), transparent 45%), radial-gradient(circle at 80% 80%, rgba(45,212,191,0.35), transparent 45%)",
          }}
        />

        <div className="relative z-10 space-y-6">
          <div className="inline-flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-500 to-teal-400 text-white shadow-lg shadow-blue-500/30">
              <GraduationCap className="h-6 w-6" />
            </div>
            <div>
              <div className="text-xl font-extrabold tracking-tight">K12 智能学伴</div>
              <div className="text-xs text-blue-200/80">
                k12_tutor · 教材双库 + 互动实验 + 错题闭环
              </div>
            </div>
          </div>

          <div className="space-y-2.5 pt-2">
            <h1 className="text-3xl xl:text-4xl font-extrabold leading-tight tracking-tight">
              让每个孩子都有一位
              <span className="block bg-gradient-to-r from-sky-300 to-teal-300 bg-clip-text text-transparent">
                懂课本、会启发、有耐心的 AI 老师
              </span>
            </h1>
            <p className="max-w-lg text-sm leading-relaxed text-slate-300">
              每个账号拥有独立的学习档案、记忆画像、错题遗忘曲线与单词听写本，支持手机与电脑跨端同步。
            </p>
          </div>

          <div className="grid grid-cols-1 gap-3 pt-2 max-w-xl">
            {HIGHLIGHTS.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.title}
                  className="flex items-start gap-3.5 rounded-2xl border border-white/10 bg-white/5 px-4 py-3 backdrop-blur-xs"
                >
                  <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white/10 text-sky-300">
                    <Icon className="h-4.5 w-4.5" />
                  </div>
                  <div className="min-w-0">
                    <div className="text-sm font-bold text-white">{item.title}</div>
                    <div className="text-xs text-slate-300/90 mt-0.5">{item.desc}</div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="relative z-10 flex flex-wrap items-center gap-2 pt-6 text-xs text-slate-300">
          {isFeServer ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/30 bg-emerald-500/15 px-3 py-1 text-emerald-200 font-medium">
              <Link2 className="h-3.5 w-3.5" />
              已对接 fe/server 统一账号中心（账号与主站互通）
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-400/30 bg-sky-500/15 px-3 py-1 text-sky-200 font-medium">
              <ShieldCheck className="h-3.5 w-3.5" />
              独立账号安全隔离 · 学习档案持久保存
            </span>
          )}
        </div>
      </div>

      {/* Right Form Column */}
      <div className="lg:col-span-7 xl:col-span-6 flex flex-col items-center justify-center p-5 sm:p-10">
        <div className="w-full max-w-[440px] space-y-5">
          {/* Mobile Brand Header */}
          <div className="flex flex-col items-center text-center space-y-2 lg:hidden">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-600 to-teal-500 text-white shadow-md">
              <GraduationCap className="h-6 w-6" />
            </div>
            <div className="text-xl font-extrabold text-slate-900">K12 智能学伴</div>
            <p className="text-xs text-slate-500">
              专属学习档案 · 拍照批改 · 错题三步消错
            </p>
          </div>

          {/* Already Logged In Banner */}
          {currentUser && (
            <div className="rounded-2xl border border-teal-200 bg-teal-50/80 p-3.5 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-xs font-bold text-teal-900">
                  <CheckCircle2 className="h-4 w-4 text-teal-600 shrink-0" />
                  <span className="truncate">当前已登录：{currentUser.display_name}</span>
                </div>
                <div className="text-[11px] text-teal-700/90 mt-0.5 truncate">
                  档案 ID：{currentUser.student_id}
                </div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <Button asChild size="sm" variant="teal" className="h-8 text-xs">
                  <Link to={redirectTarget}>
                    进入学习
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={handleLogoutCurrent}
                  className="h-8 px-2 text-xs text-slate-600 hover:text-rose-600"
                  title="退出当前账号"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          )}

          {/* Main Auth Card */}
          <div className="rounded-2xl border border-slate-200/90 bg-white p-6 sm:p-7 shadow-xl shadow-slate-200/50 space-y-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-xl font-extrabold text-slate-900">
                  {mode === "login" ? "欢迎回来" : "创建学习账号"}
                </h2>
                <p className="text-xs text-slate-500 mt-1">
                  {mode === "login"
                    ? "登录你的专属档案，继续上次的学习进度"
                    : "30 秒完成注册，开启同步微课与错题本"}
                </p>
              </div>
              <Badge
                variant={isFeServer ? "teal" : "default"}
                className="shrink-0 text-[10.5px]"
              >
                {isFeServer ? "fe/server 账号" : "本地账号"}
              </Badge>
            </div>

            {/* Mode Switcher */}
            <div
              role="tablist"
              aria-label="登录或注册切换"
              className="grid grid-cols-2 gap-1.5 rounded-xl bg-slate-100 p-1"
            >
              <button
                type="button"
                role="tab"
                aria-selected={mode === "login"}
                onClick={() => switchMode("login")}
                className={`rounded-lg py-2 text-xs font-bold transition-all cursor-pointer ${
                  mode === "login"
                    ? "bg-white text-blue-700 shadow-2xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                账号登录
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "register"}
                onClick={() => switchMode("register")}
                className={`rounded-lg py-2 text-xs font-bold transition-all cursor-pointer ${
                  mode === "register"
                    ? "bg-white text-teal-700 shadow-2xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                新用户注册
              </button>
            </div>

            {formError && (
              <div
                role="alert"
                className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700"
              >
                {formError}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-3.5" noValidate>
              <div className="space-y-1.5">
                <label
                  htmlFor="auth-username"
                  className="text-xs font-semibold text-slate-700"
                >
                  用户名
                </label>
                <Input
                  id="auth-username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="2–32 位，如 xiaoming"
                  autoComplete="username"
                  autoFocus
                />
              </div>

              {mode === "register" && (
                <div className="space-y-1.5">
                  <label
                    htmlFor="auth-display-name"
                    className="text-xs font-semibold text-slate-700"
                  >
                    孩子昵称
                    <span className="ml-1 font-normal text-slate-400">（可选）</span>
                  </label>
                  <Input
                    id="auth-display-name"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="如 小明同学（展示在侧边栏与报告中）"
                    autoComplete="nickname"
                  />
                </div>
              )}

              <div className="space-y-1.5">
                <label
                  htmlFor="auth-password"
                  className="text-xs font-semibold text-slate-700"
                >
                  密码
                  {mode === "register" && (
                    <span className="ml-1 font-normal text-slate-400">（6–64 位）</span>
                  )}
                </label>
                <div className="relative">
                  <Input
                    id="auth-password"
                    type={showPassword ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={mode === "login" ? "请输入密码" : "请设置 6 位以上密码"}
                    autoComplete={mode === "login" ? "current-password" : "new-password"}
                    className="pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? "隐藏密码" : "显示密码"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 cursor-pointer p-1"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </button>
                </div>
              </div>

              {mode === "register" && (
                <div className="space-y-1.5">
                  <label
                    htmlFor="auth-confirm-password"
                    className="text-xs font-semibold text-slate-700"
                  >
                    确认密码
                  </label>
                  <Input
                    id="auth-confirm-password"
                    type={showPassword ? "text" : "password"}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="请再次输入密码"
                    autoComplete="new-password"
                  />
                  {confirmPassword && confirmPassword !== password && (
                    <p className="text-[11px] text-rose-600">两次输入的密码不一致</p>
                  )}
                </div>
              )}

              {mode === "register" && (inviteRequired || showInviteInput) && (
                <div className="space-y-1.5">
                  <label
                    htmlFor="auth-invite-code"
                    className="text-xs font-semibold text-amber-700 flex items-center gap-1"
                  >
                    <KeyRound className="h-3.5 w-3.5" />
                    内测邀请码{inviteRequired ? "（必填）" : "（选填）"}
                  </label>
                  <Input
                    id="auth-invite-code"
                    value={inviteCode}
                    onChange={(e) => setInviteCode(e.target.value)}
                    placeholder="请输入管理员发放的邀请码"
                  />
                </div>
              )}

              {mode === "register" && !inviteRequired && !showInviteInput && (
                <button
                  type="button"
                  onClick={() => setShowInviteInput(true)}
                  className="text-[11.5px] font-medium text-slate-500 hover:text-blue-600 cursor-pointer"
                >
                  有内测邀请码？点击填写
                </button>
              )}

              <Button
                type="submit"
                className="w-full h-10 text-sm font-bold mt-1"
                variant={mode === "login" ? "default" : "teal"}
                disabled={submitting}
              >
                {submitting ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : mode === "login" ? (
                  <Lock className="h-4 w-4" />
                ) : (
                  <UserPlus className="h-4 w-4" />
                )}
                {mode === "login" ? "立即登录" : "创建账号并开始学习"}
              </Button>
            </form>

            <div className="border-t border-slate-100 pt-4 text-center text-xs text-slate-500 space-y-2">
              {mode === "login" ? (
                <div>
                  还没有账号？{" "}
                  <button
                    type="button"
                    onClick={() => switchMode("register")}
                    className="font-bold text-teal-600 hover:text-teal-700 cursor-pointer"
                  >
                    立即免费注册
                  </button>
                </div>
              ) : (
                <div>
                  已经有账号了？{" "}
                  <button
                    type="button"
                    onClick={() => switchMode("login")}
                    className="font-bold text-blue-600 hover:text-blue-700 cursor-pointer"
                  >
                    返回账号登录
                  </button>
                </div>
              )}

              {!authEnabled && (
                <div>
                  <Link
                    to="/lessons"
                    className="inline-flex items-center gap-1 text-[11.5px] text-slate-400 hover:text-slate-700 transition-colors"
                  >
                    暂不登录，先以本地演示模式进入
                    <ArrowRight className="h-3 w-3" />
                  </Link>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
