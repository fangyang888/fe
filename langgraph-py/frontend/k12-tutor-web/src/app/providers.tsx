import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";
import { AudioEngineProvider } from "@/shared/audio/AudioEngineContext";
import { DocSourceDrawer } from "@/shared/components/DocSourceDrawer";
import { TextbookLightbox } from "@/shared/components/TextbookLightbox";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

export function AppProviders({ children }: { children: React.ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      <AudioEngineProvider>
        {children}
        <DocSourceDrawer />
        <TextbookLightbox />
        <Toaster position="top-center" richColors closeButton />
      </AudioEngineProvider>
    </QueryClientProvider>
  );
}
