import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { matchLessonTo3DLab } from "./math3dMatcher";
import Math3DLabStudio, {
  computeCubeBlocksMetrics,
  computeCylinderConeMetrics,
} from "./Math3DLabStudio";

describe("matchLessonTo3DLab strict curriculum alignment", () => {
  it("matches every 3D-appropriate lesson to its exact manipulative and sub-mode", () => {
    // 圆柱与圆锥（共享 21_/22_，必须通过单元/课节标题精确区分）
    expect(
      matchLessonTo3DLab({
        knowledgeKey: "21_立体图形与表面积",
        unitTitle: "3 圆柱与圆锥",
        sectionTitle: "圆柱的表面积",
      })
    ).toMatchObject({ matched: true, mode: "cylinder_cone", subPreset: "unroll" });

    expect(
      matchLessonTo3DLab({
        knowledgeKey: "22_体积与容积",
        unitTitle: "3 圆柱与圆锥",
        sectionTitle: "圆锥的体积",
      })
    ).toMatchObject({ matched: true, mode: "cylinder_cone", subPreset: "pour" });

    // 长方体 vs 正方体
    expect(
      matchLessonTo3DLab({
        knowledgeKey: "21_立体图形与表面积",
        unitTitle: "3 长方体和正方体",
        sectionTitle: "长方体的表面积",
      })
    ).toMatchObject({ matched: true, mode: "cube_net", subPreset: "cuboid" });

    // 观察物体（23_ 中仅「观察物体」进积木三视图，平移旋转不误匹配）
    expect(
      matchLessonTo3DLab({
        knowledgeKey: "23_方向位置与图形运动",
        unitTitle: "1 观察物体（三）",
        sectionTitle: "根据平面图形摆几何体",
      })
    ).toMatchObject({ matched: true, mode: "cube_blocks" });

    // 分数：几分之一进比大小，分数加减法进加减避坑
    expect(
      matchLessonTo3DLab({
        knowledgeKeys: ["07_分数的意义与大小"],
        unitTitle: "8 分数的初步认识",
        sectionTitle: "认识几分之一",
      })
    ).toMatchObject({
      matched: true,
      mode: "fraction_3d",
      subPreset: "fraction_compare",
    });

    expect(
      matchLessonTo3DLab({
        knowledgeKeys: ["07_分数的意义与大小", "08_分数加减法"],
        unitTitle: "8 分数的初步认识",
        sectionTitle: "分数的简单计算",
      })
    ).toMatchObject({
      matched: true,
      mode: "fraction_3d",
      subPreset: "fraction_add",
    });

    // 三年级上册高频课节：时分秒 / 周长 / 倍与乘法
    expect(
      matchLessonTo3DLab({
        knowledgeKey: "16_时间与时刻",
        unitTitle: "1 时、分、秒",
        sectionTitle: "秒的认识",
      })
    ).toMatchObject({ matched: true, mode: "clock_3d" });

    expect(
      matchLessonTo3DLab({
        knowledgeKey: "18_平面图形与周长",
        unitTitle: "7 长方形和正方形",
        sectionTitle: "长方形和正方形的周长",
      })
    ).toMatchObject({
      matched: true,
      mode: "perimeter_area_3d",
      subPreset: "perimeter",
    });

    expect(
      matchLessonTo3DLab({
        knowledgeKey: "03_乘法和除法",
        unitTitle: "5 倍的认识",
        sectionTitle: "认识倍",
      })
    ).toMatchObject({
      matched: true,
      mode: "base10_3d",
      subPreset: "base10_multiply",
    });
  });

  it("does NOT force unrelated 3D labs onto non-3D curriculum topics", () => {
    expect(matchLessonTo3DLab({ knowledgeKey: "12_比与比例" }).matched).toBe(false);
    expect(matchLessonTo3DLab({ knowledgeKey: "20_圆的周长与面积" }).matched).toBe(false);
    expect(
      matchLessonTo3DLab({
        knowledgeKey: "23_方向位置与图形运动",
        unitTitle: "5 图形的运动（三）",
        sectionTitle: "旋转",
      }).matched
    ).toBe(false);
    expect(
      matchLessonTo3DLab({
        knowledgeKey: "26_应用题常见数量关系",
        unitTitle: "9 数学广角-集合",
        sectionTitle: "集合",
      }).matched
    ).toBe(false);
    expect(
      matchLessonTo3DLab({
        knowledgeKey: "19_平面图形面积",
        unitTitle: "6 多边形的面积",
        sectionTitle: "平行四边形的面积",
      }).matched
    ).toBe(false);
  });
});

describe("Math3DLabStudio pure math helpers", () => {
  it("computes exact volume, total SA, exposed SA, and 3-view projections for stacked unit cubes", () => {
    const m = computeCubeBlocksMetrics(
      [
        [0, 0, 1],
        [1, 0, 1],
      ],
      4
    );
    expect(m.volume).toBe(2);
    expect(m.totalSurfaceArea).toBe(10);
    expect(m.exposedSurfaceArea).toBe(8);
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
  it("syncs to the lesson manipulative by default and allows exploring other 3D tools on demand", () => {
    render(
      <Math3DLabStudio
        knowledgeKey="16_时间与时刻"
        unitTitle="1 时、分、秒"
        sectionTitle="时间的计算"
      />
    );

    expect(screen.getByTestId("math-3d-lab-studio")).toBeInTheDocument();
    expect(screen.getByText(/本节同步教具：3D 立体联动钟表/)).toBeInTheDocument();
    expect(screen.getByText(/演示秒针转1圈=1分/)).toBeInTheDocument();

    // Open full toolbox on demand and switch to Perimeter/Area 3D lab
    fireEvent.click(screen.getByRole("button", { name: /切换其它 3D 教具/ }));
    fireEvent.click(screen.getByRole("button", { name: /3D 周长与面积/ }));
    expect(screen.getByText(/聚焦周长（橙色围栏绕一圈）/)).toBeInTheDocument();

    // Switch to Cylinder/Cone pouring lab
    fireEvent.click(screen.getByRole("button", { name: /圆柱展开 & 圆锥倒水/ }));
    fireEvent.click(
      screen.getByRole("button", { name: /等底等高圆锥 3:1 倒水实验/ })
    );
    fireEvent.click(screen.getByRole("button", { name: /倒满第 2 锥水/ }));
    expect(screen.getByText("2/3 满")).toBeInTheDocument();

    // Return to matched lesson manipulative in 1 click
    fireEvent.click(screen.getByRole("button", { name: /回到本课专属教具/ }));
    expect(screen.getByText(/本节同步教具：3D 立体联动钟表/)).toBeInTheDocument();
  });
});
