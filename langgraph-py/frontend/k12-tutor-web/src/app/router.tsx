import { createBrowserRouter, Navigate } from "react-router-dom";
import { AppShell } from "@/app/layout/AppShell";
import { AuthPage } from "@/features/auth/AuthPage";
import { ExamPage } from "@/features/exam/ExamPage";
import { ExpandPage } from "@/features/expand/ExpandPage";
import { LessonsPage } from "@/features/lessons/LessonsPage";
import { MistakesPage } from "@/features/mistakes/MistakesPage";
import { PlanPage } from "@/features/plan/PlanPage";
import { VideoTheaterPage } from "@/features/video/VideoTheaterPage";
import { VocabPage } from "@/features/vocab/VocabPage";

export const router = createBrowserRouter([
  { path: "/login", element: <AuthPage defaultMode="login" /> },
  { path: "/register", element: <AuthPage defaultMode="register" /> },
  {
    path: "/",
    element: <AppShell />,
    children: [
      { index: true, element: <Navigate to="/lessons" replace /> },
      { path: "lessons", element: <LessonsPage /> },
      { path: "lessons/:lessonId", element: <LessonsPage /> },
      { path: "exam", element: <ExamPage /> },
      { path: "vocab", element: <VocabPage /> },
      { path: "mistakes", element: <MistakesPage /> },
      { path: "plan", element: <PlanPage /> },
      { path: "expand", element: <ExpandPage /> },
      { path: "video", element: <VideoTheaterPage /> },
      { path: "*", element: <Navigate to="/lessons" replace /> },
    ],
  },
]);
