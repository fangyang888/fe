import { useQuery } from "@tanstack/react-query";
import { BookOpen, Loader2 } from "lucide-react";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { fetchDocDetail } from "@/shared/api/system";
import { useOverlayStore } from "@/shared/stores/useOverlayStore";
import { MarkdownView } from "./MarkdownView";

export function DocSourceDrawer() {
  const docDrawerId = useOverlayStore((s) => s.docDrawerId);
  const closeDocDrawer = useOverlayStore((s) => s.closeDocDrawer);

  const { data, isLoading, error } = useQuery({
    queryKey: ["doc", docDrawerId],
    queryFn: () => fetchDocDetail(docDrawerId!),
    enabled: Boolean(docDrawerId),
    staleTime: 10 * 60 * 1000,
  });

  return (
    <Sheet open={Boolean(docDrawerId)} onOpenChange={(o) => !o && closeDocDrawer()}>
      <SheetContent side="right" className="w-full sm:max-w-xl">
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-blue-600 shrink-0" />
            <span className="truncate">
              {isLoading
                ? "正在加载教材卡片..."
                : data?.path || "教材原文卡片"}
            </span>
          </SheetTitle>
          <SheetDescription>
            {data
              ? `知识库：${data.kb_id} ｜ 类型：${data.node_type} ｜ ID：${data.doc_id}`
              : docDrawerId || ""}
          </SheetDescription>
        </SheetHeader>

        <div className="flex-1 overflow-y-auto px-5 py-4">
          {isLoading ? (
            <div className="flex items-center gap-2 py-10 justify-center text-sm text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
              正在读取教材原文...
            </div>
          ) : error ? (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
              读取失败：{(error as Error).message}
            </div>
          ) : data?.content ? (
            <MarkdownView content={data.content} />
          ) : (
            <div className="py-10 text-center text-sm text-slate-500">
              （该卡片正文为空或为结构索引节点）
            </div>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
