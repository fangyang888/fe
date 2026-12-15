import { useEffect, useState } from "react";
import { GraduationCap, PanelLeftClose } from "lucide-react";
import { NavLink, Outlet } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";
import { getSubjectConfig } from "@/shared/config/subjects";
import { useSystemInfo } from "@/shared/hooks/useSystemInfo";
import { useOverlayStore } from "@/shared/stores/useOverlayStore";
import { useProfileStore } from "@/shared/stores/useProfileStore";
import { AuthGate } from "@/features/auth/AuthGate";
import { AskTutorDrawer } from "@/features/tutor/AskTutorDrawer";
import { NAV_ITEMS, NavMenu } from "./NavMenu";
import { SidebarProfile } from "./SidebarProfile";
import { TopbarStatus } from "./TopbarStatus";

function BrandHeader({ onCollapse }: { onCollapse?: () => void }) {
  const subject = useProfileStore((s) => s.subject);
  const cfg = getSubjectConfig(subject);
  return (
    <div className="flex items-center justify-between gap-2 border-b border-slate-200/80 px-4 py-3.5">
      <div className="flex items-center gap-3 min-w-0">
        <div
          className={cn(
            "flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br text-white shadow-md shadow-blue-600/20",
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
      {onCollapse && (
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={onCollapse}
          className="h-7 w-7 shrink-0 text-slate-400 hover:text-slate-700"
          title="收起左侧导航栏，增大课堂空间"
          aria-label="收起左侧导航栏"
        >
          <PanelLeftClose className="h-4 w-4" />
        </Button>
      )}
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
  const sidebarCollapsed = useOverlayStore((s) => s.sidebarCollapsed);
  const focusMode = useOverlayStore((s) => s.focusMode);
  const toggleSidebar = useOverlayStore((s) => s.toggleSidebar);
  const setFocusMode = useOverlayStore((s) => s.setFocusMode);

  const hideDesktopSidebar = sidebarCollapsed || focusMode;
  const cfg = getSubjectConfig(subject);
  const visibleMobileNav = NAV_ITEMS.filter(
    (item) => !item.englishOnly || cfg.showVocabTab
  ).slice(0, 5);

  useEffect(() => {
    if (!focusMode) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        const tag = (document.activeElement?.tagName || "").toLowerCase();
        if (tag !== "input" && tag !== "textarea") {
          setFocusMode(false);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [focusMode, setFocusMode]);

  return (
    <AuthGate>
    <div className="flex h-screen w-full overflow-hidden bg-background">
      {/* Desktop Sidebar (collapsible for wide classroom workspace) */}
      {!hideDesktopSidebar && (
        <aside className="hidden lg:flex w-[256px] shrink-0 flex-col border-r border-slate-200/90 bg-white overflow-y-auto">
          <BrandHeader onCollapse={toggleSidebar} />
          <SidebarProfile />
          <NavMenu />
          <SidebarFooter />
        </aside>
      )}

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
        <main
          className={cn(
            "flex-1 overflow-y-auto pb-20 lg:pb-8 transition-[padding]",
            focusMode ? "p-3 lg:px-5 lg:py-4" : "p-4 lg:p-5"
          )}
        >
          <div
            className={cn(
              "mx-auto",
              focusMode
                ? "max-w-none"
                : hideDesktopSidebar
                  ? "max-w-[1620px]"
                  : "max-w-[1440px]"
            )}
          >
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
