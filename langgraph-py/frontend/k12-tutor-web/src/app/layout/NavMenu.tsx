import {
  BookOpen,
  CalendarDays,
  Clapperboard,
  FilePenLine,
  Headphones,
  Microscope,
  Target,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import { cn } from "@/lib/utils";
import { getSubjectConfig } from "@/shared/config/subjects";
import { useSystemInfo } from "@/shared/hooks/useSystemInfo";
import { useProfileStore } from "@/shared/stores/useProfileStore";

interface NavItemDef {
  to: string;
  label: string;
  shortLabel: string;
  icon: React.ComponentType<{ className?: string }>;
  englishOnly?: boolean;
  badgeKey?: "mistakes" | "vocab";
}

export const NAV_ITEMS: NavItemDef[] = [
  { to: "/lessons", label: "课表导学", shortLabel: "课表", icon: BookOpen },
  { to: "/exam", label: "在线交卷批改", shortLabel: "交卷", icon: FilePenLine },
  {
    to: "/vocab",
    label: "单词听写本",
    shortLabel: "听写",
    icon: Headphones,
    englishOnly: true,
    badgeKey: "vocab",
  },
  {
    to: "/mistakes",
    label: "错题本 & 消错",
    shortLabel: "错题",
    icon: Target,
    badgeKey: "mistakes",
  },
  { to: "/plan", label: "7/14 天学习方案", shortLabel: "方案", icon: CalendarDays },
  { to: "/expand", label: "拓展与深研", shortLabel: "拓展", icon: Microscope },
  { to: "/video", label: "动画微课剧场", shortLabel: "动画", icon: Clapperboard },
];

export function NavMenu({ onNavigate }: { onNavigate?: () => void }) {
  const subject = useProfileStore((s) => s.subject);
  const cfg = getSubjectConfig(subject);
  const { data: info } = useSystemInfo();

  const visibleItems = NAV_ITEMS.filter(
    (item) => !item.englishOnly || cfg.showVocabTab
  );

  return (
    <nav className="flex flex-col gap-1 px-2.5 py-3">
      {visibleItems.map((item) => {
        const Icon = item.icon;
        const badgeCount =
          item.badgeKey === "mistakes"
            ? info?.due_mistake_count || 0
            : item.badgeKey === "vocab"
              ? info?.due_vocab_count || 0
              : 0;

        return (
          <NavLink
            key={item.to}
            to={item.to}
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                "flex items-center justify-between rounded-xl px-3 py-2.5 text-[13.5px] font-semibold transition-all",
                isActive
                  ? "bg-blue-50 text-blue-700 shadow-2xs ring-1 ring-blue-200/70"
                  : "text-slate-600 hover:bg-slate-100/80 hover:text-slate-900"
              )
            }
          >
            <span className="flex items-center gap-2.5">
              <Icon className="h-4 w-4 shrink-0" />
              <span>{item.label}</span>
            </span>
            {badgeCount > 0 && (
              <span
                className={cn(
                  "inline-flex min-w-5 items-center justify-center rounded-full px-1.5 py-0.5 text-[11px] font-bold text-white",
                  item.badgeKey === "vocab" ? "bg-teal-600" : "bg-rose-500"
                )}
              >
                {badgeCount}
              </span>
            )}
          </NavLink>
        );
      })}
    </nav>
  );
}
