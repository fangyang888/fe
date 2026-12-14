import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useOverlayStore } from "@/shared/stores/useOverlayStore";

export function TextbookLightbox() {
  const lightbox = useOverlayStore((s) => s.lightbox);
  const closeLightbox = useOverlayStore((s) => s.closeLightbox);

  return (
    <Dialog open={Boolean(lightbox)} onOpenChange={(o) => !o && closeLightbox()}>
      <DialogContent className="max-w-4xl bg-slate-950/95 border-slate-800 text-white p-4">
        <DialogHeader>
          <DialogTitle className="text-white text-sm">
            📖 {lightbox?.caption || "课本原页"}
          </DialogTitle>
          <DialogDescription className="text-slate-400">
            按 ESC 或点击空白处关闭高清预览
          </DialogDescription>
        </DialogHeader>
        {lightbox && (
          <div className="flex max-h-[80vh] items-center justify-center overflow-auto rounded-xl bg-slate-900/60 p-2">
            <img
              src={lightbox.url}
              alt={lightbox.caption}
              className="max-h-[76vh] w-auto rounded-lg object-contain shadow-2xl"
            />
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
