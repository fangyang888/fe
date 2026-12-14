import { useState } from "react";
import { RotateCw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { MemoryFlashcard } from "@/shared/api/types";

interface FlashcardDeckProps {
  flashcards: MemoryFlashcard[];
}

export function FlashcardDeck({ flashcards }: FlashcardDeckProps) {
  const [flippedMap, setFlippedMap] = useState<Record<number, boolean>>({});

  if (!flashcards.length) return null;

  const toggle = (idx: number) => {
    setFlippedMap((prev) => ({ ...prev, [idx]: !prev[idx] }));
  };

  return (
    <div className="space-y-2.5">
      <div className="px-1 text-xs font-extrabold text-amber-700">
        🃏 翻转记忆自测卡（点击卡片翻面考考自己！）
      </div>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
        {flashcards.map((fc, idx) => {
          const flipped = Boolean(flippedMap[idx]);
          return (
            <button
              key={idx}
              type="button"
              onClick={() => toggle(idx)}
              className={cn(
                "flex min-h-[150px] flex-col justify-between rounded-2xl border p-4 text-left transition-all cursor-pointer shadow-xs hover:shadow-md",
                flipped
                  ? "border-teal-300 bg-gradient-to-br from-teal-50 to-emerald-50/70"
                  : "border-amber-200/90 bg-gradient-to-br from-white to-amber-50/60"
              )}
            >
              <div className="space-y-2">
                <Badge variant={flipped ? "teal" : "amber"}>
                  {fc.tag || "记忆卡"}
                </Badge>
                {flipped ? (
                  <div className="text-sm font-bold leading-relaxed text-teal-900">
                    ✅ {fc.back}
                  </div>
                ) : (
                  <div className="text-sm font-bold leading-relaxed text-slate-900">
                    ❓ {fc.front}
                  </div>
                )}
              </div>
              <div className="mt-3 flex items-center justify-between text-[11px] font-semibold text-slate-400">
                <span>
                  {flipped ? "👆 点击翻回正面" : "👆 点击翻面查看答案/口诀"}
                </span>
                <RotateCw className="h-3.5 w-3.5" />
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
