import { fireEvent, render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  ALL_DIAGRAM_KINDS,
  DiagramRenderer,
} from "./DiagramRenderer";

describe("DiagramRenderer", () => {
  it("renders all registered math and question SVG diagrams without crashing", () => {
    expect(ALL_DIAGRAM_KINDS.length).toBeGreaterThanOrEqual(17);

    for (const kind of ALL_DIAGRAM_KINDS) {
      const { container } = render(
        <DiagramRenderer
          spec={{
            kind,
            denominator: 8,
            part_a: 1,
            part_b: 3,
            filled: 2,
            length: 6,
            width: 4,
            side: 15,
            a: 380,
            b: 550,
            op: "+",
          }}
        />
      );
      const svg = container.querySelector("svg");
      expect(svg, `SVG missing for kind=${kind}`).not.toBeNull();
    }
  });

  it("supports interactive fraction misconception toggle and geometry mode toggle", () => {
    const { getByText } = render(
      <DiagramRenderer
        spec={{
          kind: "fraction_add",
          denominator: 8,
          part_a: 1,
          part_b: 3,
        }}
      />
    );
    const compareBtn = getByText(/对比 4\/16 错解/);
    fireEvent.click(compareBtn);
    expect(getByText(/❌ 错解：4\/16/)).toBeInTheDocument();

    const geo = render(
      <DiagramRenderer spec={{ kind: "geometry_rect", length: 6, width: 4 }} />
    );
    fireEvent.click(geo.getByText("面积方格"));
    expect(geo.getByText(/面积\(里面小方格\) = 6 × 4 = 24/)).toBeInTheDocument();
  });

  it("renders fallback 3-step flowchart for unknown lesson diagram", () => {
    const { container, getByText } = render(
      <DiagramRenderer spec={{ kind: "unknown_future_kind" }} mode="lesson" />
    );
    expect(container.querySelector("svg")).not.toBeNull();
    expect(getByText("① 圈条件")).toBeInTheDocument();
  });

  it("returns null for empty question diagram", () => {
    const { container } = render(
      <DiagramRenderer spec={null} mode="question" />
    );
    expect(container.firstChild).toBeNull();
  });
});
