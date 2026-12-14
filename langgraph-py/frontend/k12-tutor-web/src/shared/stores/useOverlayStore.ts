import { create } from "zustand";
import type { TutorPageContext } from "@/shared/api/types";

interface LightboxState {
  url: string;
  caption: string;
}

interface OverlayState {
  docDrawerId: string | null;
  lightbox: LightboxState | null;
  askTutorOpen: boolean;
  askTutorContext: TutorPageContext;
  openDocDrawer: (docId: string) => void;
  closeDocDrawer: () => void;
  openLightbox: (url: string, caption: string) => void;
  closeLightbox: () => void;
  setAskTutorContext: (ctx: TutorPageContext) => void;
  openAskTutor: (ctx?: TutorPageContext) => void;
  closeAskTutor: () => void;
}

export const useOverlayStore = create<OverlayState>((set) => ({
  docDrawerId: null,
  lightbox: null,
  askTutorOpen: false,
  askTutorContext: {},
  openDocDrawer: (docId) => set({ docDrawerId: docId }),
  closeDocDrawer: () => set({ docDrawerId: null }),
  openLightbox: (url, caption) => set({ lightbox: { url, caption } }),
  closeLightbox: () => set({ lightbox: null }),
  setAskTutorContext: (ctx) =>
    set((s) => ({ askTutorContext: { ...s.askTutorContext, ...ctx } })),
  openAskTutor: (ctx) =>
    set((s) => ({
      askTutorOpen: true,
      askTutorContext: ctx ? { ...s.askTutorContext, ...ctx } : s.askTutorContext,
    })),
  closeAskTutor: () => set({ askTutorOpen: false }),
}));
