import React, { createContext, useCallback, useContext, useRef, useState } from "react";
import { toast } from "sonner";
import { synthesizeTTS } from "@/shared/api/tts";

export interface PlaySpeechOptions {
  voice?: string;
  rate?: number;
  repeat?: number;
  ttsLive?: boolean;
}

interface AudioEngineContextValue {
  isPlaying: boolean;
  playSpeech: (text: string, opts?: PlaySpeechOptions) => Promise<boolean>;
  stopAll: () => void;
}

const AudioEngineContext = createContext<AudioEngineContextValue | null>(null);

export function AudioEngineProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const activeAudioRef = useRef<HTMLAudioElement | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);

  const stopAll = useCallback(() => {
    if (activeAudioRef.current) {
      try {
        activeAudioRef.current.pause();
        activeAudioRef.current.currentTime = 0;
      } catch {
        // ignore audio stop errors
      }
      activeAudioRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore speech synthesis cancel errors
      }
    }
    setIsPlaying(false);
  }, []);

  const playSpeech = useCallback(
    async (text: string, opts: PlaySpeechOptions = {}): Promise<boolean> => {
      const cleaned = text.trim();
      if (!cleaned) return false;

      const voice = opts.voice || "teacher_bilingual";
      const rate = opts.rate ?? 1.0;
      const repeat = Math.max(1, opts.repeat ?? 1);
      const ttsLive = opts.ttsLive ?? false;

      stopAll();
      setIsPlaying(true);

      try {
        // 1) Prefer live backend TTS (with L1 local + L2 cloud cache)
        if (ttsLive) {
          try {
            const res = await synthesizeTTS({
              text: cleaned,
              voice,
              rate,
              repeat,
            });
            const played = await new Promise<boolean>((resolve) => {
              const audio = new Audio(res.audio_url);
              activeAudioRef.current = audio;
              audio.onended = () => resolve(true);
              audio.onerror = () => resolve(false);
              audio.play().catch(() => resolve(false));
            });
            if (played) return true;
          } catch {
            toast.info("云端音频暂不可用，自动切换浏览器朗读");
          }
        }

        // 2) Seamless offline fallback via browser Web Speech API
        if (typeof window !== "undefined" && "speechSynthesis" in window) {
          for (let i = 0; i < repeat; i++) {
            await new Promise<boolean>((resolve) => {
              const utterance = new SpeechSynthesisUtterance(cleaned);
              utterance.lang = /[\u4e00-\u9fff]/.test(cleaned)
                ? "zh-CN"
                : "en-US";
              utterance.rate = Math.max(0.5, Math.min(1.6, Number(rate || 1.0)));
              utterance.onend = () => resolve(true);
              utterance.onerror = () => resolve(false);
              window.speechSynthesis.speak(utterance);
            });
            if (i < repeat - 1) {
              await new Promise((r) => setTimeout(r, 650));
            }
          }
          return true;
        }

        toast.warning("当前浏览器不支持语音播放，请用 --use-tts 启用后端语音");
        return false;
      } finally {
        setIsPlaying(false);
      }
    },
    [stopAll]
  );

  return (
    <AudioEngineContext.Provider value={{ isPlaying, playSpeech, stopAll }}>
      {children}
    </AudioEngineContext.Provider>
  );
}

export function useAudioEngine(): AudioEngineContextValue {
  const ctx = useContext(AudioEngineContext);
  if (!ctx) {
    throw new Error("useAudioEngine must be used inside AudioEngineProvider");
  }
  return ctx;
}
