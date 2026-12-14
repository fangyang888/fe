import { useState } from "react";
import { GraduationCap } from "lucide-react";
import { NavLink, Outlet } from "react-router-dom";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";
import { getSubjectConfig } from "@/shared/config/subjects";
import { useSystemInfo } from "@/shared/hooks/useSystemInfo";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import { AuthGate } from "@/features/auth/AuthGate";
import { AskTutorDrawer } from "@/features/tutor/AskTutorDrawer";
import { NAV_ITEMS, NavMenu } from "./NavMenu";
import { SidebarProfile } from "./SidebarProfile";
import { TopbarStatus } from "./TopbarStatus";

function BrandHeader() {
  const subject = useProfileStore((s) => s.subject);
  const cfg = getSubjectConfig(subject);
  return (
    <div className="flex items-center gap-3 border-b border-slate-200/80 px-4 py-4">
      <div
        className={cn(
          "flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br text-white shadow-md shadow-blue-600/20",
          cfg.accentGradient
        )}
      >
        <GraduationCap className="h-5 w-5" />
      </div>
      <div className="min-w-0">
        <div className="truncate text-[15px] font-extrabold text-slate-900">
          K12 智能学伴
        </div>
        <div className="truncate text-[11px] text-slate-500">
          k12_tutor · 教材双库 + 错题闭环
        </div>
      </div>
    </div>
  );
}

function SidebarFooter() {
  const { data: info } = useSystemInfo();
  return (
    <div className="mt-auto border-t border-slate-200/80 bg-slate-50/60 px-4 py-3 text-[11.5px] text-slate-500 space-y-1">
      {info?.kb_stats?.exists ? (
        <div>
          📚 教材 {info.kb_stats.textbook_files} 册 · 概念{" "}
          {info.kb_stats.concept_files} 份 · {info.kb_stats.total_chunks} 切片
        </div>
      ) : (
        <div>📚 教材双库准备中...</div>
      )}
      {info && (
        <div className="text-slate-600 font-medium">
          🏆 已掌握 {info.mastered_topic_count}/{info.tracked_topic_count} 个知识点
        </div>
      )}
    </div>
  );
}

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const subject = useProfileStore((s) => s.subject);
  const cfg = getSubjectConfig(subject);
  const visibleMobileNav = NAV_ITEMS.filter(
    (item) => !item.englishOnly || cfg.showVocabTab
  ).slice(0, 5);

  return (
    <AuthGate>
    <div className="flex h-screen w-full overflow-hidden bg-background">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex w-[276px] shrink-0 flex-col border-r border-slate-200/90 bg-white overflow-y-auto">
        <BrandHeader />
        <SidebarProfile />
        <NavMenu />
        <SidebarFooter />
      </aside>

      {/* Mobile / Tablet Drawer Sidebar */}
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side="left" className="p-0 flex flex-col">
          <SheetHeader className="sr-only">
            <SheetTitle>导航菜单</SheetTitle>
          </SheetHeader>
          <BrandHeader />
          <SidebarProfile />
          <div className="flex-1 overflow-y-auto">
            <NavMenu onNavigate={() => setMobileOpen(false)} />
          </div>
          <SidebarFooter />
        </SheetContent>
      </Sheet>

      {/* Main Content Column */}
      <div className="flex flex-1 flex-col min-w-0 overflow-hidden">
        <TopbarStatus onOpenMobileMenu={() => setMobileOpen(true)} />
        <main className="flex-1 overflow-y-auto p-4 pb-20 lg:p-6 lg:pb-8">
          <div className="mx-auto max-w-[1380px]">
            <Outlet />
          </div>
        </main>

        {/* Mobile Bottom Tab Bar */}
        <nav className="fixed inset-x-0 bottom-0 z-20 flex items-center justify-around border-t border-slate-200 bg-white/95 px-1 py-1.5 backdrop-blur-md lg:hidden">
          {visibleMobileNav.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  cn(
                    "flex flex-col items-center gap-0.5 rounded-lg px-2 py-1 text-[11px] font-semibold",
                    isActive ? "text-blue-600" : "text-slate-500"
                  )
                }
              >
                <Icon className="h-4 w-4" />
                <span>{item.shortLabel}</span>
              </NavLink>
            );
          })}
        </nav>
      </div>

      {/* Global Shared-Context Ask Tutor + L2 Learner Memory Drawer */}
      <AskTutorDrawer />
    </div>
    </AuthGate>
  );
}
