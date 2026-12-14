import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Math3DLabStudio, {
  computeCubeBlocksMetrics,
  computeCylinderConeMetrics,
  recommendMath3DMode,
} from "./Math3DLabStudio";

describe("Math3DLabStudio pure math helpers", () => {
  it("recommends the right 3D lab mode for each curriculum topic", () => {
    expect(recommendMath3DMode("21_立体图形与表面积")).toEqual({
      mode: "cube_net",
      isPrimary3D: true,
    });
    expect(recommendMath3DMode("22_体积与容积")).toEqual({
      mode: "cube_blocks",
      isPrimary3D: true,
    });
    expect(recommendMath3DMode("20_圆的周长与面积")).toEqual({
      mode: "cylinder_cone",
      isPrimary3D: true,
    });
    expect(recommendMath3DMode("08_分数加减法")).toEqual({
      mode: "fraction_3d",
      isPrimary3D: true,
    });
  });

  it("computes exact volume, total SA, exposed SA, and 3-view projections for stacked unit cubes", () => {
    // 2x1x1 horizontal bar on floor y=0
    const m = computeCubeBlocksMetrics(
      [
        [0, 0, 1],
        [1, 0, 1],
      ],
      4
    );
    expect(m.volume).toBe(2);
    expect(m.totalSurfaceArea).toBe(10); // 12 - 2 shared internal faces
    expect(m.exposedSurfaceArea).toBe(8); // excludes 2 bottom floor faces
    expect(m.frontView[3][0]).toBe(true);
    expect(m.frontView[3][1]).toBe(true);
    expect(m.leftView[3][1]).toBe(true);
    expect(m.topView[1][0]).toBe(true);
    expect(m.topView[1][1]).toBe(true);
  });

  it("computes exact cylinder lateral area and 3:1 cone volume ratio", () => {
    const m = computeCylinderConeMetrics(2, 3, 2);
    expect(m.circumference).toBeCloseTo(4 * Math.PI, 5);
    expect(m.lateralArea).toBeCloseTo(12 * Math.PI, 5);
    expect(m.cylinderVolume / m.coneVolume).toBeCloseTo(3, 6);
    expect(m.fillRatio).toBeCloseTo(2 / 3, 5);
  });
});

describe("Math3DLabStudio component rendering", () => {
  it("renders gracefully in JSDOM (without WebGL) and switches across all 4 3D labs", () => {
    render(<Math3DLabStudio knowledgeKey="21_立体图形与表面积" />);

    expect(screen.getByTestId("math-3d-lab-studio")).toBeInTheDocument();
    expect(screen.getByText("1-4-1 十字型")).toBeInTheDocument();

    // Switch to 3D Unit Cube Blocks & 3-Views
    fireEvent.click(screen.getByRole("button", { name: /3D 搭积木三视图/ }));
    expect(screen.getByText("正视图 (前看)")).toBeInTheDocument();
    expect(screen.getByText("左视图 (左看)")).toBeInTheDocument();
    expect(screen.getByText("俯视图 (上看)")).toBeInTheDocument();

    // Switch to Cylinder & Cone 3:1 Pouring
    fireEvent.click(screen.getByRole("button", { name: /圆柱展开/ }));
    fireEvent.click(
      screen.getByRole("button", { name: /等底等高圆锥 3:1 倒水实验/ })
    );
    fireEvent.click(screen.getByRole("button", { name: /倒满第 2 锥水/ }));
    expect(screen.getByText("2/3 满")).toBeInTheDocument();

    // Switch to 3D Fraction Pizza Comparison
    fireEvent.click(screen.getByRole("button", { name: /3D 分数切块对比/ }));
    expect(screen.getByText(/正确结果（左盘）/)).toBeInTheDocument();
  });
});
