import type { VisualDiagramSpec } from "@/shared/api/types";
import {
  DefaultStepsSvg,
  MATH_DIAGRAM_REGISTRY,
} from "./math/MathDiagrams";
import { QUESTION_DIAGRAM_REGISTRY } from "./question/QuestionDiagrams";

export const ALL_DIAGRAM_KINDS = [
  ...Object.keys(MATH_DIAGRAM_REGISTRY),
  ...Object.keys(QUESTION_DIAGRAM_REGISTRY),
];

interface DiagramRendererProps {
  spec?: VisualDiagramSpec | null;
  mode?: "lesson" | "question";
}

export function DiagramRenderer({
  spec,
  mode = "lesson",
}: DiagramRendererProps) {
  if (!spec || !spec.kind) {
    return mode === "lesson" ? <DefaultStepsSvg spec={{}} /> : null;
  }

  const kind = String(spec.kind);
  const QuestionComp = QUESTION_DIAGRAM_REGISTRY[kind];
  if (QuestionComp) {
    return <QuestionComp spec={spec} />;
  }

  const MathComp = MATH_DIAGRAM_REGISTRY[kind];
  if (MathComp) {
    return <MathComp spec={spec} />;
  }

  return mode === "lesson" ? <DefaultStepsSvg spec={spec} /> : null;
}
