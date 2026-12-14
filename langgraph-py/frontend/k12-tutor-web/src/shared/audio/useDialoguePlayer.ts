import { useCallback, useRef, useState } from "react";
import { toast } from "sonner";
import type { DialogueTurn } from "@/shared/api/types";
import { useAudioEngine } from "./AudioEngineContext";

export function useDialoguePlayer(ttsLive: boolean) {
  const { playSpeech, stopAll } = useAudioEngine();
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const [mutedSpeaker, setMutedSpeaker] = useState<string>("");
  const playingRef = useRef(false);

  const stopDialogue = useCallback(() => {
    playingRef.current = false;
    setActiveIndex(null);
    stopAll();
  }, [stopAll]);

  const playAll = useCallback(
    async (turns: DialogueTurn[], rate = 1.0) => {
      if (!turns.length) return;
      stopDialogue();
      playingRef.current = true;

      for (let i = 0; i < turns.length; i++) {
        if (!playingRef.current) break;
        const turn = turns[i];
        setActiveIndex(i);
        if (mutedSpeaker && turn.speaker === mutedSpeaker) {
          toast.info(`🎤 轮到你给 ${turn.speaker} 配音啦！`);
          await new Promise((r) => setTimeout(r, 2600));
        } else {
          await playSpeech(turn.text, {
            voice: turn.voice || "kid_girl",
            rate,
            repeat: 1,
            ttsLive,
          });
          if (!playingRef.current) break;
          await new Promise((r) => setTimeout(r, 450));
        }
      }

      playingRef.current = false;
      setActiveIndex(null);
    },
    [mutedSpeaker, playSpeech, stopDialogue, ttsLive]
  );

  return {
    activeIndex,
    mutedSpeaker,
    setMutedSpeaker,
    playAll,
    stopDialogue,
    isDialoguePlaying: activeIndex !== null,
  };
}
