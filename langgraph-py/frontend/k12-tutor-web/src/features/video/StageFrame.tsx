import { useCallback, useEffect, useRef } from "react";
import type { VideoStoryboard } from "@/shared/api/types";

interface StageFrameProps {
  storyboard: VideoStoryboard | null;
}

export function StageFrame({ storyboard }: StageFrameProps) {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const readyRef = useRef(false);
  const pendingRef = useRef<VideoStoryboard | null>(null);

  const postStoryboard = useCallback((sb: VideoStoryboard) => {
    const win = iframeRef.current?.contentWindow;
    if (!win) return;
    try {
      win.postMessage({ type: "LOAD_STORYBOARD", storyboard: sb }, "*");
    } catch {
      // ignore cross-window post errors
    }
  }, []);

  useEffect(() => {
    const onMessage = (ev: MessageEvent) => {
      if (ev.data && ev.data.type === "STAGE_READY") {
        readyRef.current = true;
        if (pendingRef.current) {
          postStoryboard(pendingRef.current);
          pendingRef.current = null;
        }
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [postStoryboard]);

  useEffect(() => {
    if (!storyboard) return;
    if (readyRef.current) {
      postStoryboard(storyboard);
    } else {
      pendingRef.current = storyboard;
    }
  }, [storyboard, postStoryboard]);

  const handleLoad = () => {
    readyRef.current = true;
    const toSend = pendingRef.current || storyboard;
    if (toSend) {
      postStoryboard(toSend);
      pendingRef.current = null;
    }
  };

  return (
    <div className="w-full overflow-hidden rounded-2xl border border-slate-200 bg-slate-950 shadow-inner">
      <iframe
        ref={iframeRef}
        src="/video/stage?embed=1"
        title="K12 卡通动画微课舞台"
        onLoad={handleLoad}
        className="block h-[540px] w-full border-0 lg:h-[640px]"
        allow="autoplay"
      />
    </div>
  );
}
