/**
 * 精准课程 → 3D 交互数学教具路由表（严格对齐 `knowledge_map.py` 的 30 课知识图谱 + 人教版课节标题）。
 * 独立于 Three.js，保证 `InteractiveLabCard` 可以在不加载 Three.js 主包的前提下判断是否命中 3D 教具。
 */

export type Math3DMode =
  | "cube_net"
  | "cube_blocks"
  | "cylinder_cone"
  | "fraction_3d"
  | "perimeter_area_3d"
  | "clock_3d"
  | "base10_3d";

export type Math3DSubPreset =
  | "cube"
  | "cuboid"
  | "unroll"
  | "pour"
  | "fraction_compare"
  | "fraction_add"
  | "perimeter"
  | "area"
  | "base10_place"
  | "base10_multiply"
  | "clock_time";

export interface Math3DLessonContext {
  knowledgeKey?: string;
  knowledgeKeys?: string[];
  unitTitle?: string;
  sectionTitle?: string;
}

export interface Math3DMatchResult {
  /** 是否与当前课节内容强匹配（false 时默认使用 2D 互动实验台，不强行展示不相关的 3D 模型） */
  matched: boolean;
  /** 匹配到的 3D 教具模式；未匹配时为 null */
  mode: Math3DMode | null;
  /** 子模式预设，确保同知识点不同课节也 100% 对齐（如圆柱展开 vs 圆锥倒水、分数比大小 vs 分数加减法） */
  subPreset?: Math3DSubPreset;
  /** 面向学生的匹配说明（直接展示在教具台标题栏） */
  matchLabel: string;
}

export function matchLessonTo3DLab(ctx: Math3DLessonContext): Math3DMatchResult {
  const keys = [
    ...(ctx.knowledgeKeys || []),
    ...(ctx.knowledgeKey ? [ctx.knowledgeKey] : []),
  ]
    .map((k) => k.trim())
    .filter(Boolean);
  const keysJoined = keys.join(" ").toLowerCase();
  const titleText = `${ctx.unitTitle || ""} ${ctx.sectionTitle || ""}`.trim();
  const allText = `${keysJoined} ${titleText.toLowerCase()}`;

  // 1. 六年级下册「圆柱与圆锥」（必须在长方体/正方体之前优先识别，因为共享 21_/22_ 知识点）
  if (allText.includes("圆柱") || allText.includes("圆锥")) {
    const isCone =
      titleText.includes("圆锥") && !titleText.includes("圆柱的表面积");
    return {
      matched: true,
      mode: "cylinder_cone",
      subPreset: isCone ? "pour" : "unroll",
      matchLabel: isCone
        ? "等底等高圆锥 3:1 倒水体积实验"
        : "圆柱侧面展开矩形 3D 推导",
    };
  }

  // 2. 「21_立体图形与表面积」→ 长方体 / 正方体 3D 展开与折叠
  if (
    keys.some((k) => k.startsWith("21_")) ||
    titleText.includes("展开图") ||
    titleText.includes("表面积") ||
    titleText.includes("正方体") ||
    titleText.includes("长方体")
  ) {
    if (titleText.includes("体积") || titleText.includes("容积")) {
      return {
        matched: true,
        mode: "cube_blocks",
        matchLabel: "3D 单位积木体积与表面积搭台",
      };
    }
    const isCuboid =
      titleText.includes("长方体") && !titleText.includes("正方体的展开");
    return {
      matched: true,
      mode: "cube_net",
      subPreset: isCuboid ? "cuboid" : "cube",
      matchLabel: isCuboid
        ? "长方体 3D 展开折叠与相对面"
        : "正方体 3D 展开折叠与相对面",
    };
  }

  // 3. 「22_体积与容积」或「观察物体 / 三视图」→ 3D 积木搭台 & 实时三视图
  if (
    keys.some((k) => k.startsWith("22_")) ||
    titleText.includes("体积") ||
    titleText.includes("容积") ||
    titleText.includes("观察物体") ||
    titleText.includes("三视图")
  ) {
    return {
      matched: true,
      mode: "cube_blocks",
      matchLabel: titleText.includes("观察物体")
        ? "观察物体 3D 积木与实时三视图"
        : "3D 单位积木体积与露在外面的面",
    };
  }

  // 4. 分数单元（严格只匹配 07_/08_/09_，绝不误匹配 12_比与比例！）
  if (
    keys.some(
      (k) => k.startsWith("07_") || k.startsWith("08_") || k.startsWith("09_")
    ) ||
    titleText.includes("分数")
  ) {
    const isCompareOnly =
      (keys.some((k) => k.startsWith("07_")) &&
        !keys.some((k) => k.startsWith("08_")) &&
        !titleText.includes("加") &&
        !titleText.includes("减") &&
        !titleText.includes("计算")) ||
      titleText.includes("几分之一") ||
      titleText.includes("几分之几") ||
      titleText.includes("比较") ||
      titleText.includes("大小");
    return {
      matched: true,
      mode: "fraction_3d",
      subPreset: isCompareOnly ? "fraction_compare" : "fraction_add",
      matchLabel: isCompareOnly
        ? "3D 分数切块与双盘比大小台"
        : "3D 分数加减法与防错对比台",
    };
  }

  // 5. 「16_时间与时刻」（时、分、秒 / 认识钟表 / 经过时间）→ 3D 立体联动钟表
  if (
    keys.some((k) => k.startsWith("16_")) ||
    titleText.includes("时、分、秒") ||
    titleText.includes("时分秒") ||
    titleText.includes("钟表") ||
    titleText.includes("认识时间")
  ) {
    return {
      matched: true,
      mode: "clock_3d",
      subPreset: "clock_time",
      matchLabel: "3D 立体联动钟表与经过时间演示",
    };
  }

  // 6. 「18_平面图形与周长」/「19_平面图形面积」（长方形/正方形周长与面积）→ 3D 围栏周长 & 铺砖面积台
  if (
    keys.some((k) => k.startsWith("18_") || k.startsWith("19_")) &&
    !titleText.includes("三角形") &&
    !titleText.includes("梯形") &&
    !titleText.includes("平行四边形")
  ) {
    const isArea =
      keys.some((k) => k.startsWith("19_")) || titleText.includes("面积");
    return {
      matched: true,
      mode: "perimeter_area_3d",
      subPreset: isArea ? "area" : "perimeter",
      matchLabel: isArea
        ? "3D 铺地砖面积 vs 围栏周长对比台"
        : "3D 围栏绕一圈周长 vs 铺砖面积台",
    };
  }

  // 7. 「01_自然数与数位」/「02_加法和减法」/「03_乘法和除法」→ 3D 蒙氏十进制数位积木 / 乘法阵列
  if (
    keys.some(
      (k) => k.startsWith("01_") || k.startsWith("02_") || k.startsWith("03_")
    )
  ) {
    const isMultiply =
      keys.some((k) => k.startsWith("03_")) ||
      titleText.includes("乘") ||
      titleText.includes("倍") ||
      titleText.includes("除");
    return {
      matched: true,
      mode: "base10_3d",
      subPreset: isMultiply ? "base10_multiply" : "base10_place",
      matchLabel: isMultiply
        ? "3D 立体乘法阵列与倍数模型"
        : "3D 十进制百/十/个数位积木台",
    };
  }

  // 其余主题（圆的平面割补、量角器、鸡兔同笼、集合、方程、统计图、正负数、比与比例等）使用专属 2D 互动实验台
  return {
    matched: false,
    mode: null,
    matchLabel: "",
  };
}
