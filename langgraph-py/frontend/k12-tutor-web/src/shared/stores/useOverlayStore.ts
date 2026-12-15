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
  sidebarCollapsed: boolean;
  syllabusPinned: boolean;
  focusMode: boolean;
  openDocDrawer: (docId: string) => void;
  closeDocDrawer: () => void;
  openLightbox: (url: string, caption: string) => void;
  closeLightbox: () => void;
  setAskTutorContext: (ctx: TutorPageContext) => void;
  openAskTutor: (ctx?: TutorPageContext) => void;
  closeAskTutor: () => void;
  toggleSidebar: () => void;
  setSidebarCollapsed: (collapsed: boolean) => void;
  toggleSyllabusPinned: () => void;
  setSyllabusPinned: (pinned: boolean) => void;
  toggleFocusMode: () => void;
  setFocusMode: (focus: boolean) => void;
}

function readBoolPref(key: string, fallback: boolean): boolean {
  try {
    const raw = window.localStorage.getItem(key);
    if (raw === "true") return true;
    if (raw === "false") return false;
  } catch {
    // ignore storage errors in restricted environments
  }
  return fallback;
}

function writeBoolPref(key: string, value: boolean): void {
  try {
    window.localStorage.setItem(key, String(value));
  } catch {
    // ignore
  }
}

export const useOverlayStore = create<OverlayState>((set) => ({
  docDrawerId: null,
  lightbox: null,
  askTutorOpen: false,
  askTutorContext: {},
  sidebarCollapsed: readBoolPref("k12_sidebar_collapsed", false),
  syllabusPinned: readBoolPref("k12_syllabus_pinned", false),
  focusMode: false,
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
  toggleSidebar: () =>
    set((s) => {
      const next = !s.sidebarCollapsed;
      writeBoolPref("k12_sidebar_collapsed", next);
      return { sidebarCollapsed: next, focusMode: false };
    }),
  setSidebarCollapsed: (collapsed) => {
    writeBoolPref("k12_sidebar_collapsed", collapsed);
    set({ sidebarCollapsed: collapsed });
  },
  toggleSyllabusPinned: () =>
    set((s) => {
      const next = !s.syllabusPinned;
      writeBoolPref("k12_syllabus_pinned", next);
      return { syllabusPinned: next };
    }),
  setSyllabusPinned: (pinned) => {
    writeBoolPref("k12_syllabus_pinned", pinned);
    set({ syllabusPinned: pinned });
  },
  toggleFocusMode: () =>
    set((s) => ({
      focusMode: !s.focusMode,
    })),
  setFocusMode: (focus) => set({ focusMode: focus }),
}));
