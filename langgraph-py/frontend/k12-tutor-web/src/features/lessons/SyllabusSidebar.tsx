import { useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  ChevronsUpDown,
  PanelLeftClose,
  Pin,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import type { LessonItem } from "@/shared/api/types";
import { getSubjectConfig } from "@/shared/config/subjects";
import { useProfileStore } from "@/shared/stores/useProfileStore";

export type SyllabusKindFilter = "all" | "lecture" | "exercise";

export function cleanKnowledgeLabel(raw: string): string {
  return raw
    .replace(/^en_\d+_/, "")
    .replace(/^\d+_/, "")
    .replace(/_/g, " ")
    .trim();
}

interface SyllabusSidebarProps {
  lessons: LessonItem[];
  selectedLessonId?: string;
  isLoading: boolean;
  onSelect: (lesson: LessonItem) => void;
  onRefresh: () => void;
  /** "docked" = 固定在页面左侧；"drawer" = 悬浮抽屉模式 */
  variant?: "docked" | "drawer";
  onCollapse?: () => void;
  onPinToSide?: () => void;
}

const KIND_CHIP: Record<string, { short: string; cls: string }> = {
  lecture: {
    short: "正",
    cls: "bg-blue-100 text-blue-700 border-blue-200/80",
  },
  exercise: {
    short: "练",
    cls: "bg-amber-100 text-amber-700 border-amber-200/80",
  },
  enrichment: {
    short: "拓",
    cls: "bg-teal-100 text-teal-700 border-teal-200/80",
  },
};

export function SyllabusSidebar({
  lessons,
  selectedLessonId,
  isLoading,
  onSelect,
  onRefresh,
  variant = "docked",
  onCollapse,
  onPinToSide,
}: SyllabusSidebarProps) {
  const subject = useProfileStore((s) => s.subject);
  const cfg = getSubjectConfig(subject);
  const [filterText, setFilterText] = useState("");
  const [kindFilter, setKindFilter] = useState<SyllabusKindFilter>("all");
  const [expandedUnits, setExpandedUnits] = useState<Record<string, boolean>>({});

  const counts = useMemo(() => {
    let lecture = 0;
    let exercise = 0;
    for (const l of lessons) {
      if (l.lesson_kind === "lecture") lecture += 1;
      else exercise += 1;
    }
    return { total: lessons.length, lecture, exercise };
  }, [lessons]);

  const grouped = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    const filtered = lessons.filter((l) => {
      if (kindFilter === "lecture" && l.lesson_kind !== "lecture") return false;
      if (kindFilter === "exercise" && l.lesson_kind === "lecture") return false;
      if (!q) return true;
      return (
        l.unit_title.toLowerCase().includes(q) ||
        l.section_title.toLowerCase().includes(q) ||
        l.knowledge_keys.some((k) => k.toLowerCase().includes(q))
      );
    });

    const map = new Map<string, LessonItem[]>();
    for (const item of filtered) {
      const list = map.get(item.unit_title) || [];
      list.push(item);
      map.set(item.unit_title, list);
    }
    return Array.from(map.entries());
  }, [lessons, filterText, kindFilter]);

  // 自动展开当前选中课节所在单元（未选课时默认展开第 1 个单元，避免 57 节一次铺满屏）
  useEffect(() => {
    if (grouped.length === 0) return;
    const selectedUnit = selectedLessonId
      ? grouped.find(([, items]) =>
          items.some((i) => i.lesson_id === selectedLessonId)
        )?.[0]
      : undefined;

    setExpandedUnits((prev) => {
      if (selectedUnit) {
        if (prev[selectedUnit]) return prev;
        return { ...prev, [selectedUnit]: true };
      }
      const hasAnyExpanded = grouped.some(([u]) => prev[u]);
      if (hasAnyExpanded) return prev;
      return { [grouped[0][0]]: true };
    });
  }, [grouped, selectedLessonId]);

  const isSearching = filterText.trim().length > 0;
  const allExpanded =
    grouped.length > 0 && grouped.every(([unitTitle]) => Boolean(expandedUnits[unitTitle]));

  const toggleAllUnits = () => {
    if (allExpanded) {
      setExpandedUnits({});
    } else {
      const next: Record<string, boolean> = {};
      for (const [u] of grouped) next[u] = true;
      setExpandedUnits(next);
    }
  };

  const toggleUnit = (unitTitle: string) => {
    setExpandedUnits((prev) => ({
      ...prev,
      [unitTitle]: !prev[unitTitle],
    }));
  };

  const isDrawer = variant === "drawer";

  return (
    <div
      className={cn(
        "flex flex-col overflow-hidden bg-white",
        isDrawer
          ? "h-full"
          : "rounded-2xl border border-slate-200/90 shadow-2xs lg:max-h-[calc(100vh-96px)]"
      )}
      data-testid="syllabus-sidebar"
    >
      {/* Compact Header */}
      <div className="flex items-center justify-between gap-2 border-b border-slate-100 px-3.5 py-2.5">
        <div className="flex items-center gap-2 min-w-0">
          <BookOpen className="h-4 w-4 shrink-0 text-blue-600" />
          <span className="truncate text-[13px] font-extrabold text-slate-900">
            本学期课表
          </span>
          <span className="rounded-full bg-slate-100 px-1.5 py-0.5 text-[10.5px] font-bold text-slate-600">
            {counts.total} 节
          </span>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={toggleAllUnits}
            disabled={grouped.length === 0}
            className="h-7 w-7 text-slate-500 hover:text-slate-900"
            title={allExpanded ? "收起全部单元" : "展开全部单元"}
            aria-label={allExpanded ? "收起全部单元" : "展开全部单元"}
          >
            {allExpanded ? (
              <ChevronsDownUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronsUpDown className="h-3.5 w-3.5" />
            )}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={onRefresh}
            disabled={isLoading}
            className="h-7 w-7 text-slate-500 hover:text-slate-900"
            title="刷新课表"
            aria-label="刷新课表"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", isLoading && "animate-spin")} />
          </Button>
          {onPinToSide && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onPinToSide}
              className="h-7 px-2 text-[11px]"
              title="将课表固定停靠在左侧"
            >
              <Pin className="h-3 w-3" />
              固定
            </Button>
          )}
          {onCollapse && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={onCollapse}
              className="h-7 w-7 text-slate-500 hover:text-blue-700"
              title="隐藏课表，扩大课堂区域"
              aria-label="隐藏课表"
            >
              <PanelLeftClose className="h-4 w-4" />
            </Button>
          )}
        </div>
      </div>

      {/* Search + Kind Filter Bar */}
      <div className="space-y-2 border-b border-slate-100 bg-slate-50/50 px-3 py-2.5">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
          <Input
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
            placeholder={cfg.syllabusPlaceholder}
            className="h-7.5 bg-white pl-8 pr-7 text-xs"
          />
          {filterText && (
            <button
              type="button"
              onClick={() => setFilterText("")}
              className="absolute right-2 top-2 text-slate-400 hover:text-slate-600 cursor-pointer"
              aria-label="清空搜索"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        {/* 3-segment kind filter */}
        <div className="grid grid-cols-3 gap-1 rounded-lg bg-slate-200/60 p-0.5 text-[11px] font-bold">
          {(
            [
              { id: "all", label: `全部 ${counts.total}` },
              { id: "lecture", label: `正课 ${counts.lecture}` },
              { id: "exercise", label: `练习 ${counts.exercise}` },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setKindFilter(tab.id)}
              className={cn(
                "rounded-md py-1 transition-all cursor-pointer",
                kindFilter === tab.id
                  ? "bg-white text-blue-700 shadow-2xs"
                  : "text-slate-600 hover:text-slate-900"
              )}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Collapsible Unit Accordion Tree (No sticky overlap!) */}
      <div
        className={cn(
          "flex-1 overflow-y-auto px-2.5 py-2 space-y-1.5",
          !isDrawer && "max-h-[420px] lg:max-h-none"
        )}
      >
        {isLoading ? (
          <div className="py-10 text-center text-xs text-slate-400">
            正在读取人教版课表...
          </div>
        ) : !grouped.length ? (
          <div className="py-10 text-center text-xs text-slate-400">
            没有找到匹配的课节，换个关键词或筛选试试
          </div>
        ) : (
          grouped.map(([unitTitle, items]) => {
            const isOpen = isSearching || Boolean(expandedUnits[unitTitle]);
            const hasSelected = items.some((it) => it.lesson_id === selectedLessonId);
            const lectureCount = items.filter((it) => it.lesson_kind === "lecture").length;

            return (
              <div
                key={unitTitle}
                className={cn(
                  "rounded-xl border transition-colors",
                  hasSelected
                    ? "border-blue-200/90 bg-blue-50/20"
                    : "border-slate-200/70 bg-slate-50/40"
                )}
              >
                <button
                  type="button"
                  onClick={() => toggleUnit(unitTitle)}
                  aria-expanded={isOpen}
                  className="flex w-full items-center justify-between gap-2 px-2.5 py-2 text-left cursor-pointer hover:bg-slate-100/70 rounded-xl transition-colors"
                >
                  <div className="flex items-center gap-1.5 min-w-0">
                    {isOpen ? (
                      <ChevronDown className="h-3.5 w-3.5 shrink-0 text-blue-600" />
                    ) : (
                      <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                    )}
                    <span
                      className={cn(
                        "truncate text-[12px] font-bold",
                        hasSelected ? "text-blue-800" : "text-slate-800"
                      )}
                      title={unitTitle}
                    >
                      {unitTitle}
                    </span>
                  </div>
                  <span className="shrink-0 rounded-full bg-white border border-slate-200/80 px-1.5 py-0.5 text-[10px] font-semibold text-slate-500">
                    {kindFilter === "all" && lectureCount > 0 && lectureCount < items.length
                      ? `${lectureCount}正/${items.length}节`
                      : `${items.length}节`}
                  </span>
                </button>

                {isOpen && (
                  <div className="space-y-1 px-1.5 pb-1.5 pt-0.5">
                    {items.map((item) => {
                      const active = item.lesson_id === selectedLessonId;
                      const chip = KIND_CHIP[item.lesson_kind] || KIND_CHIP.lecture;
                      const subtitle = item.knowledge_keys
                        .slice(0, 2)
                        .map(cleanKnowledgeLabel)
                        .filter(Boolean)
                        .join(" · ");

                      return (
                        <button
                          key={item.lesson_id}
                          type="button"
                          onClick={() => onSelect(item)}
                          title={`${item.section_title}${subtitle ? `（${subtitle}）` : ""}`}
                          className={cn(
                            "group flex w-full items-start gap-2 rounded-lg border px-2 py-1.5 text-left transition-all cursor-pointer",
                            active
                              ? "border-blue-400 bg-blue-50 shadow-2xs"
                              : "border-transparent bg-white hover:border-slate-200 hover:bg-slate-50"
                          )}
                        >
                          <span
                            className={cn(
                              "mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded border text-[10px] font-extrabold",
                              chip.cls
                            )}
                          >
                            {chip.short}
                          </span>
                          <div className="min-w-0 flex-1">
                            <div
                              className={cn(
                                "truncate text-[12.5px] font-semibold leading-snug",
                                active ? "text-blue-800" : "text-slate-800"
                              )}
                            >
                              {item.section_title}
                            </div>
                            {subtitle && (
                              <div className="truncate text-[10.5px] text-slate-400 group-hover:text-slate-500">
                                {subtitle}
                              </div>
                            )}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
