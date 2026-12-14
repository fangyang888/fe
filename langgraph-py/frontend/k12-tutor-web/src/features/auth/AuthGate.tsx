import { type ReactNode, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { Navigate, useLocation } from "react-router-dom";
import { fetchAuthMe } from "@/shared/api/auth";
import { useProfileStore } from "@/shared/stores/useProfileStore";

export function AuthGate({ children }: { children: ReactNode }) {
  const location = useLocation();
  const setStudentId = useProfileStore((s) => s.setStudentId);

  const authQuery = useQuery({
    queryKey: ["auth-me"],
    queryFn: fetchAuthMe,
    retry: false,
    staleTime: 60 * 1000,
  });

  useEffect(() => {
    if (authQuery.data?.authenticated && authQuery.data.user?.student_id) {
      setStudentId(authQuery.data.user.student_id);
    }
  }, [authQuery.data, setStudentId]);

  if (authQuery.isLoading) {
    return (
      <div className="flex h-screen w-full items-center justify-center bg-slate-50 text-sm text-slate-500 gap-2">
        <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
        正在连接 K12 智能学伴...
      </div>
    );
  }

  // 公网鉴权开启且未登录时，统一跳转到独立 /login 页面并记录回跳路径
  if (authQuery.data?.auth_enabled && !authQuery.data.authenticated) {
    const redirect = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?redirect=${redirect}`} replace />;
  }

  return <>{children}</>;
}
