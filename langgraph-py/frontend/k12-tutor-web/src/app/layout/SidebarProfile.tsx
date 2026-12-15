import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LogIn, LogOut, ShieldCheck, UserPlus } from "lucide-react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { fetchAuthMe, logoutAccount } from "@/shared/api/auth";
import type { GradeOption, SemesterOption, SubjectId } from "@/shared/api/types";
import {
  ALL_SEMESTERS,
  getSubjectConfig,
  SUBJECT_LIST,
} from "@/shared/config/subjects";
import { useProfileStore } from "@/shared/stores/useProfileStore";

export function SidebarProfile() {
  const {
    subject,
    studentId,
    grade,
    semester,
    setSubject,
    setStudentId,
    setGrade,
    setSemester,
  } = useProfileStore();
  const [draftId, setDraftId] = useState(studentId);
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { data: auth } = useQuery({
    queryKey: ["auth-me"],
    queryFn: fetchAuthMe,
    staleTime: 60 * 1000,
  });
  const activeUser = auth?.authenticated && auth.user ? auth.user : null;
  const lockStudentId = Boolean(
    auth?.auth_enabled && activeUser && activeUser.role !== "admin"
  );

  useEffect(() => {
    setDraftId(studentId);
  }, [studentId]);

  const handleLogout = async () => {
    await logoutAccount();
    toast.info("已安全退出登录");
    await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
    await queryClient.invalidateQueries({ queryKey: ["system-info"] });
    if (auth?.auth_enabled) {
      navigate("/login", { replace: true });
    }
  };

  const subjectCfg = getSubjectConfig(subject);

  const clearLessonRouteIfNeeded = () => {
    if (location.pathname.startsWith("/lessons/")) {
      navigate("/lessons", { replace: true });
    }
  };

  const handleSubjectChange = (nextSubject: SubjectId) => {
    if (nextSubject === subject) return;
    setSubject(nextSubject);
    if (
      location.pathname.startsWith("/lessons/") ||
      (!getSubjectConfig(nextSubject).showVocabTab &&
        location.pathname.startsWith("/vocab"))
    ) {
      navigate("/lessons", { replace: true });
    }
  };

  const handleGradeChange = (nextGrade: GradeOption) => {
    if (nextGrade === grade) return;
    setGrade(nextGrade);
    clearLessonRouteIfNeeded();
  };

  const handleSemesterChange = (nextSemester: SemesterOption) => {
    if (nextSemester === semester) return;
    setSemester(nextSemester);
    clearLessonRouteIfNeeded();
  };

  return (
    <div className="border-b border-slate-200/80 bg-slate-50/70 px-4 py-3.5 space-y-3">
      {/* Subject switcher */}
      <div className="grid grid-cols-2 gap-1.5">
        {SUBJECT_LIST.map((s) => {
          const active = s.id === subject;
          return (
            <button
              key={s.id}
              type="button"
              onClick={() => handleSubjectChange(s.id)}
              className={cn(
                "flex items-center justify-center gap-1 rounded-xl border px-2 py-2 text-xs font-bold transition-all cursor-pointer",
                active
                  ? "border-blue-500 bg-blue-600 text-white shadow-sm shadow-blue-600/20"
                  : "border-slate-200 bg-white text-slate-600 hover:border-blue-300 hover:text-blue-700"
              )}
            >
              <span>{s.emoji}</span>
              <span className="truncate">{s.shortLabel}</span>
            </button>
          );
        })}
      </div>

      {/* Authenticated Account Card or Quick Login/Register Entry */}
      {activeUser ? (
        <div className="flex items-center justify-between gap-2 rounded-xl border border-teal-200/80 bg-teal-50/70 px-2.5 py-2 text-xs">
          <div className="min-w-0">
            <div className="flex items-center gap-1 font-bold text-teal-900 truncate">
              <ShieldCheck className="h-3.5 w-3.5 text-teal-600 shrink-0" />
              <span className="truncate">{activeUser.display_name}</span>
              {activeUser.source === "fe_server" && (
                <span className="rounded bg-teal-600/15 px-1 py-0.2 text-[9.5px] font-semibold text-teal-800 shrink-0">
                  统一账号
                </span>
              )}
            </div>
            <div className="text-[10.5px] text-teal-700/80 truncate">
              专属档案：{activeUser.student_id}
            </div>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={handleLogout}
            className="h-7 w-7 text-slate-500 hover:text-rose-600 shrink-0"
            title="退出登录"
          >
            <LogOut className="h-3.5 w-3.5" />
          </Button>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-1.5">
          <Button
            asChild
            size="sm"
            variant="outline"
            className="h-8 text-xs font-semibold border-blue-200 text-blue-700 hover:bg-blue-50"
          >
            <Link to="/login">
              <LogIn className="h-3.5 w-3.5" />
              登录
            </Link>
          </Button>
          <Button
            asChild
            size="sm"
            variant="outline"
            className="h-8 text-xs font-semibold border-teal-200 text-teal-700 hover:bg-teal-50"
          >
            <Link to="/register">
              <UserPlus className="h-3.5 w-3.5" />
              注册
            </Link>
          </Button>
        </div>
      )}

      {/* Manual Student ID switcher (visible in open local mode or for admins) */}
      {!lockStudentId && (
        <div>
          <label
            htmlFor="student-id-input"
            className="mb-1 block text-[11px] font-semibold text-slate-500"
          >
            学生档案 ID
          </label>
          <Input
            id="student-id-input"
            value={draftId}
            onChange={(e) => setDraftId(e.target.value)}
            onBlur={() => setStudentId(draftId)}
            onKeyDown={(e) => {
              if (e.key === "Enter") setStudentId(draftId);
            }}
            className="h-8 text-xs"
            placeholder="demo_xiaoming"
          />
        </div>
      )}

      {/* Grade & Semester */}
      <div className="grid grid-cols-2 gap-2">
        <div>
          <span className="mb-1 block text-[11px] font-semibold text-slate-500">
            年级
          </span>
          <Select
            value={grade}
            onValueChange={(v) => handleGradeChange(v as GradeOption)}
          >
            <SelectTrigger className="h-8 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {subjectCfg.availableGrades.map((g) => (
                <SelectItem key={g} value={g}>
                  {g}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div>
          <span className="mb-1 block text-[11px] font-semibold text-slate-500">
            学期
          </span>
          <Select
            value={semester}
            onValueChange={(v) => handleSemesterChange(v as SemesterOption)}
          >
            <SelectTrigger className="h-8 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {ALL_SEMESTERS.map((s) => (
                <SelectItem key={s} value={s}>
                  {s}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>
    </div>
  );
}
