import { useMemo, useState } from "react";
import { BookOpen, RefreshCw, Search } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import type { LessonItem } from "@/shared/api/types";
import { getSubjectConfig } from "@/shared/config/subjects";
import { useProfileStore } from "@/shared/stores/useProfileStore";

interface SyllabusSidebarProps {
  lessons: LessonItem[];
  selectedLessonId?: string;
  isLoading: boolean;
  onSelect: (lesson: LessonItem) => void;
  onRefresh: () => void;
}

const KIND_LABELS: Record<string, { text: string; variant: "default" | "amber" | "teal" }> = {
  lecture: { text: "正课", variant: "default" },
  exercise: { text: "练习", variant: "amber" },
  enrichment: { text: "拓展", variant: "teal" },
};

export function SyllabusSidebar({
  lessons,
  selectedLessonId,
  isLoading,
  onSelect,
  onRefresh,
}: SyllabusSidebarProps) {
  const subject = useProfileStore((s) => s.subject);
  const cfg = getSubjectConfig(subject);
  const [filterText, setFilterText] = useState("");

  const grouped = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    const filtered = q
      ? lessons.filter(
          (l) =>
            l.unit_title.toLowerCase().includes(q) ||
            l.section_title.toLowerCase().includes(q) ||
            l.knowledge_keys.some((k) => k.toLowerCase().includes(q))
        )
      : lessons;

    const map = new Map<string, LessonItem[]>();
    for (const item of filtered) {
      const list = map.get(item.unit_title) || [];
      list.push(item);
      map.set(item.unit_title, list);
    }
    return Array.from(map.entries());
  }, [lessons, filterText]);

  return (
    <Card className="flex flex-col lg:max-h-[calc(100vh-128px)]">
      <CardHeader className="pb-2">
        <CardTitle className="flex items-center gap-2 text-sm">
          <BookOpen className="h-4 w-4 text-blue-600" />
          本学期课表（{lessons.length} 节）
        </CardTitle>
        <Button
          variant="outline"
          size="sm"
          onClick={onRefresh}
          disabled={isLoading}
          className="h-7 px-2 text-xs"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", isLoading && "animate-spin")} />
          刷新
        </Button>
      </CardHeader>

      <CardContent className="flex flex-1 flex-col gap-3 overflow-hidden">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
          <Input
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
            placeholder={cfg.syllabusPlaceholder}
            className="h-8 pl-8 text-xs"
          />
        </div>

        <div className="flex-1 overflow-y-auto space-y-3 pr-1 max-h-[380px] lg:max-h-none">
          {isLoading ? (
            <div className="py-10 text-center text-xs text-slate-400">
              正在读取人教版课表...
            </div>
          ) : !grouped.length ? (
            <div className="py-10 text-center text-xs text-slate-400">
              没有找到匹配的课节，换个关键词或年级试试
            </div>
          ) : (
            grouped.map(([unitTitle, items]) => (
              <div key={unitTitle} className="space-y-1.5">
                <div className="sticky top-0 z-10 rounded-lg bg-slate-100/95 px-2.5 py-1 text-[11.5px] font-bold text-slate-700 backdrop-blur-xs">
                  {unitTitle}
                </div>
                <div className="space-y-1">
                  {items.map((item) => {
                    const active = item.lesson_id === selectedLessonId;
                    const kind = KIND_LABELS[item.lesson_kind] || {
                      text: "课节",
                      variant: "default" as const,
                    };
                    return (
                      <button
                        key={item.lesson_id}
                        type="button"
                        onClick={() => onSelect(item)}
                        className={cn(
                          "w-full rounded-xl border px-3 py-2 text-left transition-all cursor-pointer",
                          active
                            ? "border-blue-400 bg-blue-50/90 shadow-2xs"
                            : "border-slate-200/70 bg-white hover:border-blue-200 hover:bg-slate-50"
                        )}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span
                            className={cn(
                              "text-[13px] font-semibold leading-snug",
                              active ? "text-blue-800" : "text-slate-800"
                            )}
                          >
                            {item.section_title}
                          </span>
                          <Badge variant={kind.variant} className="shrink-0 text-[10px] px-1.5 py-0">
                            {kind.text}
                          </Badge>
                        </div>
                        {item.knowledge_keys.length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {item.knowledge_keys.slice(0, 2).map((k) => (
                              <span
                                key={k}
                                className="rounded bg-slate-100 px-1.5 py-0.5 text-[10.5px] text-slate-500"
                              >
                                {k}
                              </span>
                            ))}
                          </div>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))
          )}
        </div>
      </CardContent>
    </Card>
  );
}
