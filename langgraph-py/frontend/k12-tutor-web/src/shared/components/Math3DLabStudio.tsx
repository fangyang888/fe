import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import {
  Box,
  Blocks,
  Clock,
  Cylinder,
  Droplets,
  Eye,
  Grid2x2,
  Layers,
  Pause,
  PieChart,
  Play,
  RotateCcw,
  Sparkles,
  SquareStack,
  Trash2,
  Wrench,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  matchLessonTo3DLab,
  type Math3DMode,
  type Math3DSubPreset,
} from "./math3dMatcher";

export type { Math3DMode, Math3DSubPreset };

/* ==================== Public Pure Helpers (Unit-Testable) ==================== */

export interface Math3DRecommendation {
  mode: Math3DMode;
  isPrimary3D: boolean;
  subPreset?: Math3DSubPreset;
  matchLabel: string;
}

export function recommendMath3DMode(
  knowledgeKey?: string,
  extra?: { knowledgeKeys?: string[]; unitTitle?: string; sectionTitle?: string }
): Math3DRecommendation {
  const m = matchLessonTo3DLab({
    knowledgeKey,
    knowledgeKeys: extra?.knowledgeKeys,
    unitTitle: extra?.unitTitle,
    sectionTitle: extra?.sectionTitle,
  });
  return {
    mode: m.mode || "cube_net",
    isPrimary3D: m.matched,
    subPreset: m.subPreset,
    matchLabel: m.matchLabel,
  };
}

export type BlockCoord = readonly [number, number, number];

export interface CubeBlocksMetrics {
  volume: number;
  totalSurfaceArea: number;
  exposedSurfaceArea: number;
  gridSize: number;
  frontView: boolean[][];
  leftView: boolean[][];
  topView: boolean[][];
}

export function computeCubeBlocksMetrics(
  blocks: readonly BlockCoord[],
  gridSize = 4
): CubeBlocksMetrics {
  const keyOf = (x: number, y: number, z: number) => `${x},${y},${z}`;
  const set = new Set<string>();
  const unique: Array<[number, number, number]> = [];
  for (const [x, y, z] of blocks) {
    if (
      x < 0 ||
      x >= gridSize ||
      y < 0 ||
      y >= gridSize ||
      z < 0 ||
      z >= gridSize
    ) {
      continue;
    }
    const k = keyOf(x, y, z);
    if (!set.has(k)) {
      set.add(k);
      unique.push([x, y, z]);
    }
  }

  let totalSA = 0;
  let exposedSA = 0;
  const dirs: Array<[number, number, number]> = [
    [1, 0, 0],
    [-1, 0, 0],
    [0, 1, 0],
    [0, -1, 0],
    [0, 0, 1],
    [0, 0, -1],
  ];
  for (const [x, y, z] of unique) {
    for (const [dx, dy, dz] of dirs) {
      if (!set.has(keyOf(x + dx, y + dy, z + dz))) {
        totalSA += 1;
        if (!(dy === -1 && y === 0)) {
          exposedSA += 1;
        }
      }
    }
  }

  const frontView = Array.from({ length: gridSize }, () =>
    Array.from({ length: gridSize }, () => false)
  );
  const leftView = Array.from({ length: gridSize }, () =>
    Array.from({ length: gridSize }, () => false)
  );
  const topView = Array.from({ length: gridSize }, () =>
    Array.from({ length: gridSize }, () => false)
  );

  for (const [x, y, z] of unique) {
    frontView[gridSize - 1 - y][x] = true;
    leftView[gridSize - 1 - y][z] = true;
    topView[z][x] = true;
  }

  return {
    volume: unique.length,
    totalSurfaceArea: totalSA,
    exposedSurfaceArea: exposedSA,
    gridSize,
    frontView,
    leftView,
    topView,
  };
}

export interface CylinderConeMetrics {
  circumference: number;
  baseArea: number;
  lateralArea: number;
  surfaceArea: number;
  cylinderVolume: number;
  coneVolume: number;
  fillRatio: number;
}

export function computeCylinderConeMetrics(
  radius: number,
  height: number,
  pourCount: number
): CylinderConeMetrics {
  const r = Math.max(0.5, radius);
  const h = Math.max(0.5, height);
  const circumference = 2 * Math.PI * r;
  const baseArea = Math.PI * r * r;
  const lateralArea = circumference * h;
  const surfaceArea = lateralArea + 2 * baseArea;
  const cylinderVolume = baseArea * h;
  const coneVolume = cylinderVolume / 3;
  const fillRatio = Math.max(0, Math.min(1, pourCount / 3));
  return {
    circumference,
    baseArea,
    lateralArea,
    surfaceArea,
    cylinderVolume,
    coneVolume,
    fillRatio,
  };
}

function gcd(a: number, b: number): number {
  let x = Math.abs(a);
  let y = Math.abs(b);
  while (y !== 0) {
    const t = y;
    y = x % y;
    x = t;
  }
  return x || 1;
}

function clearAndDisposeGroup(group: THREE.Group): void {
  while (group.children.length > 0) {
    const child = group.children[0];
    group.remove(child);
    child.traverse((obj) => {
      const maybeMesh = obj as THREE.Mesh;
      if (maybeMesh.geometry) {
        maybeMesh.geometry.dispose();
      }
      const mat = maybeMesh.material;
      if (Array.isArray(mat)) {
        mat.forEach((m) => {
          const std = m as THREE.MeshStandardMaterial;
          std.map?.dispose();
          m.dispose();
        });
      } else if (mat) {
        const std = mat as THREE.MeshStandardMaterial;
        std.map?.dispose();
        mat.dispose();
      }
    });
  }
}

/* ==================== Cube / Cuboid Net Definitions ==================== */

type FaceId = "bottom" | "top" | "front" | "back" | "left" | "right";
type HingeEdge = "posZ" | "negZ" | "posX" | "negX";

interface NetNodeSpec {
  id: FaceId;
  w: number;
  d: number;
  edge?: HingeEdge;
  children?: NetNodeSpec[];
}

interface NetPreset {
  id: string;
  label: string;
  badge: string;
  tip: string;
  dims: [number, number, number];
  root: NetNodeSpec;
}

const FACE_META: Record<
  FaceId,
  { label: string; opposite: FaceId; color: string; hex: number }
> = {
  bottom: { label: "底", opposite: "top", color: "#3b82f6", hex: 0x3b82f6 },
  top: { label: "顶", opposite: "bottom", color: "#0ea5e9", hex: 0x0ea5e9 },
  front: { label: "前", opposite: "back", color: "#10b981", hex: 0x10b981 },
  back: { label: "后", opposite: "front", color: "#14b8a6", hex: 0x14b8a6 },
  left: { label: "左", opposite: "right", color: "#f59e0b", hex: 0xf59e0b },
  right: { label: "右", opposite: "left", color: "#f97316", hex: 0xf97316 },
};

function buildNetPresets(w: number, h: number, d: number): NetPreset[] {
  return [
    {
      id: "141_cross",
      label: "1-4-1 十字型",
      badge: "最经典",
      tip: "中间连成 4 格，左右各挂 1 格；「隔一相对」一眼找出对面！",
      dims: [1.5, 1.5, 1.5],
      root: {
        id: "bottom",
        w: 1.5,
        d: 1.5,
        children: [
          { id: "left", w: 1.5, d: 1.5, edge: "negX" },
          { id: "right", w: 1.5, d: 1.5, edge: "posX" },
          { id: "back", w: 1.5, d: 1.5, edge: "negZ" },
          {
            id: "front",
            w: 1.5,
            d: 1.5,
            edge: "posZ",
            children: [{ id: "top", w: 1.5, d: 1.5, edge: "posZ" }],
          },
        ],
      },
    },
    {
      id: "141_offset",
      label: "1-4-1 错位型",
      badge: "高频考点",
      tip: "左右两翼上下错开，依然能严丝合缝折成正方体！",
      dims: [1.5, 1.5, 1.5],
      root: {
        id: "bottom",
        w: 1.5,
        d: 1.5,
        children: [
          {
            id: "back",
            w: 1.5,
            d: 1.5,
            edge: "negZ",
            children: [{ id: "left", w: 1.5, d: 1.5, edge: "negX" }],
          },
          {
            id: "front",
            w: 1.5,
            d: 1.5,
            edge: "posZ",
            children: [
              { id: "right", w: 1.5, d: 1.5, edge: "posX" },
              { id: "top", w: 1.5, d: 1.5, edge: "posZ" },
            ],
          },
        ],
      },
    },
    {
      id: "231_classic",
      label: "2-3-1 型",
      badge: "小升初必考",
      tip: "第一行 2 格、中间 3 格、底行 1 格，用「Z 字两端相对」秒判对面！",
      dims: [1.5, 1.5, 1.5],
      root: {
        id: "bottom",
        w: 1.5,
        d: 1.5,
        children: [
          { id: "front", w: 1.5, d: 1.5, edge: "posZ" },
          {
            id: "left",
            w: 1.5,
            d: 1.5,
            edge: "negX",
            children: [{ id: "top", w: 1.5, d: 1.5, edge: "negX" }],
          },
          {
            id: "back",
            w: 1.5,
            d: 1.5,
            edge: "negZ",
            children: [{ id: "right", w: 1.5, d: 1.5, edge: "posX" }],
          },
        ],
      },
    },
    {
      id: "222_stairs",
      label: "2-2-2 阶梯型",
      badge: "易错神图",
      tip: "像三级楼梯一样的 2-2-2 展开图，拖动折叠滑块看它如何神奇合拢！",
      dims: [1.5, 1.5, 1.5],
      root: {
        id: "bottom",
        w: 1.5,
        d: 1.5,
        children: [
          {
            id: "back",
            w: 1.5,
            d: 1.5,
            edge: "negZ",
            children: [{ id: "left", w: 1.5, d: 1.5, edge: "negX" }],
          },
          {
            id: "right",
            w: 1.5,
            d: 1.5,
            edge: "posX",
            children: [
              {
                id: "front",
                w: 1.5,
                d: 1.5,
                edge: "posZ",
                children: [{ id: "top", w: 1.5, d: 1.5, edge: "posX" }],
              },
            ],
          },
        ],
      },
    },
    {
      id: "33_twin",
      label: "3-3 型",
      badge: "唯一双三",
      tip: "全宇宙只有这 1 种 3-3 展开图（两排各 3 格，只错开 1 格相连）！",
      dims: [1.5, 1.5, 1.5],
      root: {
        id: "bottom",
        w: 1.5,
        d: 1.5,
        children: [
          {
            id: "left",
            w: 1.5,
            d: 1.5,
            edge: "negX",
            children: [{ id: "top", w: 1.5, d: 1.5, edge: "negX" }],
          },
          {
            id: "back",
            w: 1.5,
            d: 1.5,
            edge: "negZ",
            children: [
              {
                id: "right",
                w: 1.5,
                d: 1.5,
                edge: "posX",
                children: [{ id: "front", w: 1.5, d: 1.5, edge: "posX" }],
              },
            ],
          },
        ],
      },
    },
    {
      id: "cuboid_custom",
      label: "长方体可调尺寸",
      badge: `${w}×${d}×${h}`,
      tip: "拖动长/宽/高滑块，验证 S = 2(ab + ah + bh) 的 3 对相等面！",
      dims: [w, h, d],
      root: {
        id: "bottom",
        w,
        d,
        children: [
          { id: "left", w: h, d, edge: "negX" },
          { id: "right", w: h, d, edge: "posX" },
          { id: "back", w, d: h, edge: "negZ" },
          {
            id: "front",
            w,
            d: h,
            edge: "posZ",
            children: [{ id: "top", w, d, edge: "posZ" }],
          },
        ],
      },
    },
  ];
}

const BLOCK_PRESETS: Record<string, { label: string; blocks: BlockCoord[] }> = {
  stairs: {
    label: "楼梯形 (6块)",
    blocks: [
      [0, 0, 1],
      [1, 0, 1],
      [2, 0, 1],
      [1, 1, 1],
      [2, 1, 1],
      [2, 2, 1],
    ],
  },
  cuboid: {
    label: "长方体 3×2×2 (12块)",
    blocks: [
      [0, 0, 0], [1, 0, 0], [2, 0, 0],
      [0, 0, 1], [1, 0, 1], [2, 0, 1],
      [0, 1, 0], [1, 1, 0], [2, 1, 0],
      [0, 1, 1], [1, 1, 1], [2, 1, 1],
    ],
  },
  lshape: {
    label: "L 形观察体 (5块)",
    blocks: [
      [0, 0, 1],
      [1, 0, 1],
      [2, 0, 1],
      [0, 0, 2],
      [0, 1, 1],
    ],
  },
  tower: {
    label: "十字堡垒 (7块)",
    blocks: [
      [1, 0, 1],
      [0, 0, 1],
      [2, 0, 1],
      [1, 0, 0],
      [1, 0, 2],
      [1, 1, 1],
      [1, 2, 1],
    ],
  },
};

/* ==================== Canvas Texture Helper ==================== */

function makeFaceTexture(
  label: string,
  subLabel: string,
  bgHex: string,
  highlighted: boolean,
  isOpposite: boolean
): THREE.CanvasTexture | null {
  if (typeof document === "undefined") return null;
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;

  ctx.fillStyle = highlighted
    ? "#fef08a"
    : isOpposite
      ? "#fecdd3"
      : bgHex;
  ctx.fillRect(0, 0, 256, 256);

  ctx.strokeStyle = highlighted
    ? "#ca8a04"
    : isOpposite
      ? "#e11d48"
      : "rgba(255,255,255,0.85)";
  ctx.lineWidth = highlighted || isOpposite ? 16 : 8;
  ctx.strokeRect(8, 8, 240, 240);

  ctx.fillStyle = highlighted || isOpposite ? "#0f172a" : "#ffffff";
  ctx.font = "bold 92px system-ui, -apple-system, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(label, 128, 114);

  if (subLabel) {
    ctx.font = "600 32px system-ui, -apple-system, sans-serif";
    ctx.fillStyle =
      highlighted || isOpposite ? "#334155" : "rgba(255,255,255,0.92)";
    ctx.fillText(subLabel, 128, 196);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

function makeClockDialTexture(): THREE.CanvasTexture | null {
  if (typeof document === "undefined") return null;
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;

  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, 512, 512);

  const cx = 256;
  const cy = 256;
  for (let i = 0; i < 60; i++) {
    const ang = (i / 60) * Math.PI * 2 - Math.PI / 2;
    const isHour = i % 5 === 0;
    const r1 = isHour ? 210 : 226;
    const r2 = 240;
    ctx.strokeStyle = isHour ? "#0f172a" : "#94a3b8";
    ctx.lineWidth = isHour ? 6 : 2.5;
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(ang) * r1, cy + Math.sin(ang) * r1);
    ctx.lineTo(cx + Math.cos(ang) * r2, cy + Math.sin(ang) * r2);
    ctx.stroke();
  }

  ctx.fillStyle = "#0f172a";
  ctx.font = "bold 40px system-ui, -apple-system, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (let h = 1; h <= 12; h++) {
    const ang = (h / 12) * Math.PI * 2 - Math.PI / 2;
    const r = 172;
    ctx.fillText(String(h), cx + Math.cos(ang) * r, cy + Math.sin(ang) * r);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

/* ==================== Three.js Viewport Shell ==================== */

interface ThreeViewportProps {
  onInit: (ctx: {
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    renderer: THREE.WebGLRenderer;
    controls: OrbitControls;
    domElement: HTMLCanvasElement;
  }) => (() => void) | void;
  className?: string;
  hintText?: string;
  heightClass?: string;
}

function ThreeViewport({
  onInit,
  className,
  hintText,
  heightClass = "h-[350px]",
}: ThreeViewportProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      setWebglFailed(true);
      return;
    }

    setWebglFailed(false);
    const width = Math.max(container.clientWidth || 560, 280);
    const height = Math.max(container.clientHeight || 340, 240);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0xf8fafc);

    const camera = new THREE.PerspectiveCamera(42, width / height, 0.1, 100);
    camera.position.set(5.4, 4.6, 6.2);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.minDistance = 2.8;
    controls.maxDistance = 20;
    controls.maxPolarAngle = Math.PI * 0.88;

    const hemi = new THREE.HemisphereLight(0xffffff, 0xcbd5e1, 1.15);
    scene.add(hemi);
    const dirLight = new THREE.DirectionalLight(0xffffff, 0.95);
    dirLight.position.set(6, 10, 7);
    dirLight.castShadow = true;
    scene.add(dirLight);
    const fillLight = new THREE.DirectionalLight(0xe0f2fe, 0.45);
    fillLight.position.set(-6, 4, -5);
    scene.add(fillLight);

    const cleanupUser = onInit({
      scene,
      camera,
      renderer,
      controls,
      domElement: renderer.domElement,
    });

    let rafId = 0;
    const animate = () => {
      rafId = requestAnimationFrame(animate);
      controls.update();
      renderer?.render(scene, camera);
    };
    animate();

    let resizeObserver: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      resizeObserver = new ResizeObserver((entries) => {
        for (const entry of entries) {
          const w = Math.max(entry.contentRect.width, 240);
          const h = Math.max(entry.contentRect.height, 220);
          camera.aspect = w / h;
          camera.updateProjectionMatrix();
          renderer?.setSize(w, h);
        }
      });
      resizeObserver.observe(container);
    }

    return () => {
      cancelAnimationFrame(rafId);
      resizeObserver?.disconnect();
      if (typeof cleanupUser === "function") cleanupUser();
      controls.dispose();
      renderer?.dispose();
      if (renderer?.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [onInit]);

  if (webglFailed) {
    return (
      <div
        className={cn(
          "flex flex-col items-center justify-center rounded-xl border border-dashed border-indigo-200 bg-indigo-50/40 p-6 text-center text-xs text-slate-600",
          className
        )}
      >
        <div className="text-2xl mb-1.5">🧊</div>
        <div className="font-bold text-slate-800">
          当前环境未启用 WebGL 硬件加速，已显示下方实时数值模型
        </div>
        <div className="mt-1 text-slate-500">
          在 Chrome / Safari / Edge 浏览器中打开即可 360° 旋转、折叠与交互操作。
        </div>
      </div>
    );
  }

  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-xl border border-slate-200/90 bg-slate-50",
        className
      )}
    >
      <div
        ref={containerRef}
        className={cn(
          "w-full cursor-grab active:cursor-grabbing transition-[height] duration-200",
          heightClass
        )}
      />
      {hintText && (
        <div className="pointer-events-none absolute bottom-2 left-2.5 rounded-full bg-white/85 px-2.5 py-0.5 text-[11px] font-medium text-slate-600 shadow-2xs backdrop-blur-xs">
          🖱️ {hintText}
        </div>
      )}
    </div>
  );
}

/* ==================== Lab 1: 3D Cube / Cuboid Net Folder ==================== */

function CubeNetLab({
  heightClass,
  defaultCuboid = false,
}: {
  heightClass: string;
  defaultCuboid?: boolean;
}) {
  const [presetId, setPresetId] = useState(
    defaultCuboid ? "cuboid_custom" : "141_cross"
  );
  const [foldPct, setFoldPct] = useState(35);
  const [autoFold, setAutoFold] = useState(false);
  const [wireframe, setWireframe] = useState(false);
  const [selectedFace, setSelectedFace] = useState<FaceId | null>("bottom");
  const [cuboidW, setCuboidW] = useState(2.4);
  const [cuboidD, setCuboidD] = useState(1.6);
  const [cuboidH, setCuboidH] = useState(1.2);

  useEffect(() => {
    setPresetId(defaultCuboid ? "cuboid_custom" : "141_cross");
  }, [defaultCuboid]);

  const presets = useMemo(
    () => buildNetPresets(cuboidW, cuboidH, cuboidD),
    [cuboidW, cuboidD, cuboidH]
  );
  const preset = useMemo(
    () => presets.find((p) => p.id === presetId) || presets[0],
    [presets, presetId]
  );

  const hingesRef = useRef<Array<{ pivot: THREE.Group; edge: HingeEdge }>>([]);
  const faceMeshesRef = useRef<
    Map<FaceId, { mesh: THREE.Mesh; mat: THREE.MeshStandardMaterial; subLabel: string }>
  >(new Map());
  const sceneGroupRef = useRef<THREE.Group | null>(null);
  const foldDirRef = useRef(1);
  const [sceneReadyTick, setSceneReadyTick] = useState(0);
  const foldPctRef = useRef(foldPct);
  foldPctRef.current = foldPct;
  const selectedFaceRef = useRef(selectedFace);
  selectedFaceRef.current = selectedFace;
  const wireframeRef = useRef(wireframe);
  wireframeRef.current = wireframe;

  useEffect(() => {
    if (!autoFold) return;
    const timer = window.setInterval(() => {
      setFoldPct((prev) => {
        let next = prev + foldDirRef.current * 2;
        if (next >= 100) {
          next = 100;
          foldDirRef.current = -1;
        } else if (next <= 0) {
          next = 0;
          foldDirRef.current = 1;
        }
        return next;
      });
    }, 35);
    return () => window.clearInterval(timer);
  }, [autoFold]);

  const rebuildNet = useCallback(
    (targetGroup: THREE.Group) => {
      clearAndDisposeGroup(targetGroup);
      hingesRef.current = [];
      faceMeshesRef.current.clear();

      const buildNode = (node: NetNodeSpec): THREE.Group => {
        const container = new THREE.Group();
        const meta = FACE_META[node.id];
        const subLabel =
          preset.id === "cuboid_custom"
            ? `${node.w.toFixed(1)}×${node.d.toFixed(1)}`
            : "1×1";

        const geom = new THREE.BoxGeometry(
          Math.max(0.2, node.w - 0.03),
          0.045,
          Math.max(0.2, node.d - 0.03)
        );
        const tex = makeFaceTexture(meta.label, subLabel, meta.color, false, false);
        const mat = new THREE.MeshStandardMaterial({
          map: tex || undefined,
          color: tex ? 0xffffff : meta.hex,
          roughness: 0.4,
          metalness: 0.05,
          transparent: true,
          opacity: 0.94,
        });
        const mesh = new THREE.Mesh(geom, mat);
        mesh.userData = { faceId: node.id };
        mesh.castShadow = true;
        mesh.receiveShadow = true;

        const edges = new THREE.EdgesGeometry(geom);
        const line = new THREE.LineSegments(
          edges,
          new THREE.LineBasicMaterial({ color: 0x1e293b, transparent: true, opacity: 0.5 })
        );
        mesh.add(line);
        container.add(mesh);
        faceMeshesRef.current.set(node.id, { mesh, mat, subLabel });

        for (const child of node.children || []) {
          const edge = child.edge || "posZ";
          const pivot = new THREE.Group();
          const childGroup = buildNode(child);

          if (edge === "posZ") {
            pivot.position.set(0, 0, node.d / 2);
            childGroup.position.set(0, 0, child.d / 2);
          } else if (edge === "negZ") {
            pivot.position.set(0, 0, -node.d / 2);
            childGroup.position.set(0, 0, -child.d / 2);
          } else if (edge === "posX") {
            pivot.position.set(node.w / 2, 0, 0);
            childGroup.position.set(child.w / 2, 0, 0);
          } else {
            pivot.position.set(-node.w / 2, 0, 0);
            childGroup.position.set(-child.w / 2, 0, 0);
          }

          pivot.add(childGroup);
          container.add(pivot);
          hingesRef.current.push({ pivot, edge });
        }

        return container;
      };

      const tree = buildNode(preset.root);
      tree.position.set(0, 0.04, 0);
      targetGroup.add(tree);
    },
    [preset]
  );

  const applyFoldAngle = useCallback((pct: number) => {
    const theta = (pct / 100) * (Math.PI / 2);
    for (const h of hingesRef.current) {
      if (h.edge === "posZ") h.pivot.rotation.set(-theta, 0, 0);
      else if (h.edge === "negZ") h.pivot.rotation.set(theta, 0, 0);
      else if (h.edge === "posX") h.pivot.rotation.set(0, 0, theta);
      else h.pivot.rotation.set(0, 0, -theta);
    }
  }, []);

  const applyFaceStyle = useCallback(
    (sel: FaceId | null, wire: boolean) => {
      const opp = sel ? FACE_META[sel].opposite : null;
      faceMeshesRef.current.forEach(({ mat, subLabel }, id) => {
        const meta = FACE_META[id];
        const isSel = id === sel;
        const isOpp = id === opp;
        const tex = makeFaceTexture(meta.label, subLabel, meta.color, isSel, isOpp);
        if (mat.map) mat.map.dispose();
        mat.map = tex;
        mat.color.setHex(tex ? 0xffffff : meta.hex);
        mat.opacity = wire ? 0.42 : 0.95;
        mat.needsUpdate = true;
      });
    },
    []
  );

  const handleInit = useCallback(
    ({
      scene,
      camera,
      controls,
      domElement,
    }: {
      scene: THREE.Scene;
      camera: THREE.PerspectiveCamera;
      controls: OrbitControls;
      domElement: HTMLCanvasElement;
    }) => {
      camera.position.set(4.8, 4.4, 5.4);
      controls.target.set(0, 0.65, 0);

      const grid = new THREE.GridHelper(10, 10, 0xcbd5e1, 0xe2e8f0);
      scene.add(grid);

      const group = new THREE.Group();
      scene.add(group);
      sceneGroupRef.current = group;
      setSceneReadyTick((t) => t + 1);

      const raycaster = new THREE.Raycaster();
      const pointer = new THREE.Vector2();
      let downX = 0;
      let downY = 0;

      const onDown = (e: PointerEvent) => {
        downX = e.clientX;
        downY = e.clientY;
      };
      const onUp = (e: PointerEvent) => {
        if (Math.hypot(e.clientX - downX, e.clientY - downY) > 6) return;
        const rect = domElement.getBoundingClientRect();
        pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
        raycaster.setFromCamera(pointer, camera);
        const meshes = Array.from(faceMeshesRef.current.values()).map((v) => v.mesh);
        const hits = raycaster.intersectObjects(meshes, false);
        if (hits.length > 0) {
          const fid = hits[0].object.userData.faceId as FaceId | undefined;
          if (fid) setSelectedFace(fid);
        }
      };

      domElement.addEventListener("pointerdown", onDown);
      domElement.addEventListener("pointerup", onUp);

      return () => {
        domElement.removeEventListener("pointerdown", onDown);
        domElement.removeEventListener("pointerup", onUp);
        sceneGroupRef.current = null;
      };
    },
    []
  );

  useEffect(() => {
    if (!sceneGroupRef.current) return;
    rebuildNet(sceneGroupRef.current);
    applyFoldAngle(foldPctRef.current);
    applyFaceStyle(selectedFaceRef.current, wireframeRef.current);
  }, [rebuildNet, applyFoldAngle, applyFaceStyle, sceneReadyTick]);

  useEffect(() => {
    applyFoldAngle(foldPct);
  }, [applyFoldAngle, foldPct]);

  useEffect(() => {
    applyFaceStyle(selectedFace, wireframe);
  }, [applyFaceStyle, selectedFace, wireframe]);

  const [dimW, dimH, dimD] = preset.dims;
  const displayW = preset.id === "cuboid_custom" ? dimW : 3;
  const displayD = preset.id === "cuboid_custom" ? dimD : 3;
  const displayH = preset.id === "cuboid_custom" ? dimH : 3;
  const sa = 2 * (displayW * displayD + displayW * displayH + displayD * displayH);
  const vol = displayW * displayD * displayH;
  const oppFace = selectedFace ? FACE_META[selectedFace].opposite : null;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1.5">
        {presets.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => setPresetId(p.id)}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold transition-all cursor-pointer",
              presetId === p.id
                ? "border-indigo-500 bg-indigo-600 text-white shadow-xs"
                : "border-slate-200 bg-white text-slate-700 hover:border-indigo-300 hover:bg-indigo-50"
            )}
          >
            <span>{p.label}</span>
            <span
              className={cn(
                "rounded-full px-1.5 py-0.2 text-[10px]",
                presetId === p.id ? "bg-white/20 text-white" : "bg-slate-100 text-slate-500"
              )}
            >
              {p.badge}
            </span>
          </button>
        ))}
      </div>

      <ThreeViewport
        onInit={handleInit}
        heightClass={heightClass}
        hintText="左键拖动 360° 旋转 · 滚轮缩放 · 点击任意面高亮它的「相对面」"
      />

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-indigo-100 bg-indigo-50/40 p-3 md:grid-cols-2">
        <div className="space-y-2">
          <div className="flex items-center justify-between text-xs font-bold text-indigo-900">
            <span>📐 展开 ↔ 折叠进度：{foldPct}%</span>
            <span className="text-[11px] font-medium text-indigo-600">
              {foldPct === 0 ? "完全平面展开图" : foldPct === 100 ? "完全立体闭合" : "立体折叠中"}
            </span>
          </div>
          <input
            type="range"
            min={0}
            max={100}
            value={foldPct}
            onChange={(e) => {
              setAutoFold(false);
              setFoldPct(Number(e.target.value));
            }}
            aria-label="展开与折叠滑块"
            className="w-full accent-indigo-600 cursor-pointer"
          />
          <div className="flex flex-wrap gap-1.5">
            <Button
              size="sm"
              variant={autoFold ? "destructive" : "default"}
              onClick={() => setAutoFold((v) => !v)}
              className="h-7 text-xs"
            >
              {autoFold ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
              {autoFold ? "暂停演示" : "自动折合演示"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setAutoFold(false);
                setFoldPct(0);
              }}
              className="h-7 text-xs"
            >
              完全展开
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setAutoFold(false);
                setFoldPct(100);
              }}
              className="h-7 text-xs"
            >
              折成立体
            </Button>
            <Button
              size="sm"
              variant={wireframe ? "teal" : "outline"}
              onClick={() => setWireframe((v) => !v)}
              className="h-7 text-xs"
            >
              <Eye className="h-3 w-3" />
              {wireframe ? "恢复实心" : "透视看对面"}
            </Button>
          </div>
        </div>

        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="font-bold text-slate-700">🎯 找相对面：</span>
            {(Object.keys(FACE_META) as FaceId[]).map((fid) => (
              <button
                key={fid}
                type="button"
                onClick={() => setSelectedFace(fid)}
                className={cn(
                  "rounded-md border px-2 py-0.5 text-xs font-bold transition-colors cursor-pointer",
                  selectedFace === fid
                    ? "border-amber-500 bg-amber-200 text-slate-900"
                    : oppFace === fid
                      ? "border-rose-500 bg-rose-200 text-rose-900"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-100"
                )}
              >
                {FACE_META[fid].label}
              </button>
            ))}
          </div>
          {selectedFace && oppFace && (
            <div className="rounded-lg bg-white/90 px-2.5 py-1.5 text-xs text-slate-700 border border-slate-200/80">
              🟡 选中 <strong>「{FACE_META[selectedFace].label}面」</strong> ⇔ 🔴 它的相对面是{" "}
              <strong className="text-rose-700">「{FACE_META[oppFace].label}面」</strong>
              （折起后永不相邻！）
            </div>
          )}
          <div className="flex flex-wrap gap-2 text-xs">
            <Badge variant="default">表面积 S = {sa.toFixed(1)} cm²</Badge>
            <Badge variant="teal">体积 V = {vol.toFixed(1)} cm³</Badge>
          </div>
        </div>
      </div>

      {preset.id === "cuboid_custom" && (
        <div className="grid grid-cols-1 gap-2 rounded-xl border border-slate-200 bg-white p-3 sm:grid-cols-3 text-xs">
          <label className="space-y-1">
            <span className="font-bold text-slate-700">长 a = {cuboidW.toFixed(1)} cm</span>
            <input
              type="range"
              min={1.0}
              max={3.5}
              step={0.2}
              value={cuboidW}
              onChange={(e) => setCuboidW(Number(e.target.value))}
              className="w-full accent-blue-600"
            />
          </label>
          <label className="space-y-1">
            <span className="font-bold text-slate-700">宽 b = {cuboidD.toFixed(1)} cm</span>
            <input
              type="range"
              min={1.0}
              max={3.0}
              step={0.2}
              value={cuboidD}
              onChange={(e) => setCuboidD(Number(e.target.value))}
              className="w-full accent-teal-600"
            />
          </label>
          <label className="space-y-1">
            <span className="font-bold text-slate-700">高 h = {cuboidH.toFixed(1)} cm</span>
            <input
              type="range"
              min={0.8}
              max={2.4}
              step={0.2}
              value={cuboidH}
              onChange={(e) => setCuboidH(Number(e.target.value))}
              className="w-full accent-amber-600"
            />
          </label>
        </div>
      )}

      <div className="rounded-lg bg-amber-50/80 border border-amber-200/70 px-3 py-2 text-xs text-amber-900">
        💡 <strong>记忆口诀：</strong> {preset.tip}
      </div>
    </div>
  );
}

/* ==================== Lab 2: 3D Unit Cube Stacker & 3-Views ==================== */

const LAYER_COLORS = [0x38bdf8, 0x2dd4bf, 0xfbbf24, 0xfb7185];

function ProjectionGrid({
  title,
  grid,
  colorClass,
}: {
  title: string;
  grid: boolean[][];
  colorClass: string;
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-2.5 text-center space-y-1.5">
      <div className="text-[11px] font-extrabold text-slate-700">{title}</div>
      <div className="mx-auto grid w-fit grid-cols-4 gap-0.5 rounded-md bg-slate-100 p-1">
        {grid.flatMap((row, r) =>
          row.map((filled, c) => (
            <div
              key={`${r}-${c}`}
              className={cn(
                "h-4 w-4 rounded-[3px] border transition-colors",
                filled
                  ? `${colorClass} border-slate-700/20 shadow-2xs`
                  : "bg-white border-slate-200"
              )}
            />
          ))
        )}
      </div>
    </div>
  );
}

function CubeBlocksLab({ heightClass }: { heightClass: string }) {
  const [blocks, setBlocks] = useState<BlockCoord[]>(BLOCK_PRESETS.stairs.blocks);
  const [toolMode, setToolMode] = useState<"add" | "remove">("add");

  const toolModeRef = useRef(toolMode);
  toolModeRef.current = toolMode;

  const groupRef = useRef<THREE.Group | null>(null);
  const [sceneReadyTick, setSceneReadyTick] = useState(0);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const floorMeshRef = useRef<THREE.Mesh | null>(null);

  const metrics = useMemo(() => computeCubeBlocksMetrics(blocks, 4), [blocks]);

  const rebuildBlocks = useCallback((target: THREE.Group, items: readonly BlockCoord[]) => {
    clearAndDisposeGroup(target);
    const offset = 1.5;
    const geom = new THREE.BoxGeometry(0.96, 0.96, 0.96);
    const edgeGeom = new THREE.EdgesGeometry(geom);
    const edgeMat = new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.45 });

    for (const [x, y, z] of items) {
      const mat = new THREE.MeshStandardMaterial({
        color: LAYER_COLORS[y % LAYER_COLORS.length],
        roughness: 0.35,
        metalness: 0.05,
      });
      const mesh = new THREE.Mesh(geom, mat);
      mesh.position.set(x - offset, y + 0.5, z - offset);
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.userData = { blockCoord: [x, y, z] };
      mesh.add(new THREE.LineSegments(edgeGeom, edgeMat));
      target.add(mesh);
    }
  }, []);

  const handleInit = useCallback(
    ({
      scene,
      camera,
      controls,
      domElement,
    }: {
      scene: THREE.Scene;
      camera: THREE.PerspectiveCamera;
      controls: OrbitControls;
      domElement: HTMLCanvasElement;
    }) => {
      camera.position.set(5.4, 4.6, 6.0);
      controls.target.set(0, 1.0, 0);
      cameraRef.current = camera;
      controlsRef.current = controls;

      const grid = new THREE.GridHelper(4, 4, 0x64748b, 0xcbd5e1);
      scene.add(grid);

      const floorGeom = new THREE.PlaneGeometry(4, 4);
      const floorMat = new THREE.MeshStandardMaterial({ color: 0xf1f5f9, roughness: 0.9 });
      const floor = new THREE.Mesh(floorGeom, floorMat);
      floor.rotation.x = -Math.PI / 2;
      floor.position.y = -0.005;
      floor.receiveShadow = true;
      scene.add(floor);
      floorMeshRef.current = floor;

      const group = new THREE.Group();
      scene.add(group);
      groupRef.current = group;
      setSceneReadyTick((t) => t + 1);

      const raycaster = new THREE.Raycaster();
      const pointer = new THREE.Vector2();
      let downX = 0;
      let downY = 0;

      const onDown = (e: PointerEvent) => {
        downX = e.clientX;
        downY = e.clientY;
      };
      const onUp = (e: PointerEvent) => {
        if (Math.hypot(e.clientX - downX, e.clientY - downY) > 6) return;
        const rect = domElement.getBoundingClientRect();
        pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
        raycaster.setFromCamera(pointer, camera);

        const removeAction = toolModeRef.current === "remove" || e.shiftKey;
        const cubeHits = raycaster.intersectObjects(group.children, false);
        if (cubeHits.length > 0) {
          const hit = cubeHits[0];
          const coord = hit.object.userData.blockCoord as [number, number, number] | undefined;
          if (!coord) return;
          if (removeAction) {
            setBlocks((prev) =>
              prev.filter(([bx, by, bz]) => !(bx === coord[0] && by === coord[1] && bz === coord[2]))
            );
            return;
          }
          const n = hit.face?.normal;
          if (!n) return;
          const nx = coord[0] + Math.round(n.x);
          const ny = coord[1] + Math.round(n.y);
          const nz = coord[2] + Math.round(n.z);
          if (nx >= 0 && nx < 4 && ny >= 0 && ny < 4 && nz >= 0 && nz < 4) {
            setBlocks((prev) => {
              if (prev.some(([bx, by, bz]) => bx === nx && by === ny && bz === nz)) return prev;
              return [...prev, [nx, ny, nz] as const];
            });
          }
          return;
        }

        if (!removeAction && floorMeshRef.current) {
          const fHits = raycaster.intersectObject(floorMeshRef.current, false);
          if (fHits.length > 0) {
            const pt = fHits[0].point;
            const gx = Math.floor(pt.x + 2);
            const gz = Math.floor(pt.z + 2);
            if (gx >= 0 && gx < 4 && gz >= 0 && gz < 4) {
              setBlocks((prev) => {
                if (prev.some(([bx, by, bz]) => bx === gx && by === 0 && bz === gz)) return prev;
                return [...prev, [gx, 0, gz] as const];
              });
            }
          }
        }
      };

      domElement.addEventListener("pointerdown", onDown);
      domElement.addEventListener("pointerup", onUp);

      return () => {
        domElement.removeEventListener("pointerdown", onDown);
        domElement.removeEventListener("pointerup", onUp);
        groupRef.current = null;
      };
    },
    []
  );

  useEffect(() => {
    if (!groupRef.current) return;
    rebuildBlocks(groupRef.current, blocks);
  }, [blocks, rebuildBlocks, sceneReadyTick]);

  const setCameraPreset = (pos: [number, number, number]) => {
    if (!cameraRef.current || !controlsRef.current) return;
    cameraRef.current.position.set(...pos);
    controlsRef.current.target.set(0, 1.0, 0);
    controlsRef.current.update();
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(BLOCK_PRESETS).map(([k, item]) => (
            <Button
              key={k}
              size="sm"
              variant="outline"
              onClick={() => setBlocks(item.blocks)}
              className="h-7 text-xs"
            >
              {item.label}
            </Button>
          ))}
          <Button
            size="sm"
            variant="ghost"
            onClick={() => setBlocks([[1, 0, 1]])}
            className="h-7 text-xs text-slate-500"
          >
            <RotateCcw className="h-3 w-3" /> 清空只留 1 块
          </Button>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            size="sm"
            variant={toolMode === "add" ? "default" : "outline"}
            onClick={() => setToolMode("add")}
            className="h-7 text-xs"
          >
            <Blocks className="h-3 w-3" /> 点一下搭积木
          </Button>
          <Button
            size="sm"
            variant={toolMode === "remove" ? "destructive" : "outline"}
            onClick={() => setToolMode("remove")}
            className="h-7 text-xs"
          >
            <Trash2 className="h-3 w-3" /> 拆除模式
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <span className="font-bold text-slate-600">📷 一键切视角：</span>
        <Button size="sm" variant="outline" className="h-6 text-[11px]" onClick={() => setCameraPreset([5.4, 4.6, 6.0])}>
          立体视角
        </Button>
        <Button size="sm" variant="outline" className="h-6 text-[11px]" onClick={() => setCameraPreset([0, 1.4, 8.6])}>
          正视图（从前看）
        </Button>
        <Button size="sm" variant="outline" className="h-6 text-[11px]" onClick={() => setCameraPreset([-8.6, 1.4, 0])}>
          左视图（从左看）
        </Button>
        <Button size="sm" variant="outline" className="h-6 text-[11px]" onClick={() => setCameraPreset([0.01, 9.0, 0.01])}>
          俯视图（从上看）
        </Button>
      </div>

      <ThreeViewport
        onInit={handleInit}
        heightClass={heightClass}
        hintText="点击积木表面或底板即可叠加 1 cm³ 积木 · 按住 Shift 点击或切拆除模式可移除"
      />

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
        <div className="lg:col-span-5 rounded-xl border border-blue-100 bg-blue-50/50 p-3 flex flex-col justify-between gap-2">
          <div className="text-xs font-extrabold text-blue-900">
            📏 实时体积与表面积（每块 1×1×1 cm）
          </div>
          <div className="grid grid-cols-3 gap-2 text-center">
            <div className="rounded-lg bg-white p-2 border border-blue-100">
              <div className="text-lg font-black text-blue-700">{metrics.volume}</div>
              <div className="text-[10.5px] font-semibold text-slate-500">体积 (cm³)</div>
            </div>
            <div className="rounded-lg bg-white p-2 border border-teal-100">
              <div className="text-lg font-black text-teal-700">{metrics.totalSurfaceArea}</div>
              <div className="text-[10.5px] font-semibold text-slate-500">总表面积 (cm²)</div>
            </div>
            <div className="rounded-lg bg-white p-2 border border-amber-100">
              <div className="text-lg font-black text-amber-700">{metrics.exposedSurfaceArea}</div>
              <div className="text-[10.5px] font-semibold text-slate-500">露在外面的面</div>
            </div>
          </div>
          <div className="text-[11px] text-slate-600">
            🎨 不同层高颜色区分：第1层蓝 · 第2层青 · 第3层金 · 第4层粉，数层高不出错！
          </div>
        </div>

        <div className="lg:col-span-7 grid grid-cols-3 gap-2">
          <ProjectionGrid title="正视图 (前看)" grid={metrics.frontView} colorClass="bg-blue-500" />
          <ProjectionGrid title="左视图 (左看)" grid={metrics.leftView} colorClass="bg-teal-500" />
          <ProjectionGrid title="俯视图 (上看)" grid={metrics.topView} colorClass="bg-amber-400" />
        </div>
      </div>
    </div>
  );
}

/* ==================== Lab 3: 3D Cylinder Unroll & Cone 3:1 Pour ==================== */

function CylinderConeLab({
  heightClass,
  defaultSubMode = "unroll",
}: {
  heightClass: string;
  defaultSubMode?: "unroll" | "pour";
}) {
  const [subMode, setSubMode] = useState<"unroll" | "pour">(defaultSubMode);
  const [radius, setRadius] = useState(1.2);
  const [height, setHeight] = useState(2.6);
  const [unrollPct, setUnrollPct] = useState(30);
  const [autoUnroll, setAutoUnroll] = useState(false);
  const [pourCount, setPourCount] = useState(1);

  useEffect(() => {
    setSubMode(defaultSubMode);
  }, [defaultSubMode]);

  const metrics = useMemo(
    () => computeCylinderConeMetrics(radius, height, pourCount),
    [radius, height, pourCount]
  );

  const rootGroupRef = useRef<THREE.Group | null>(null);
  const [sceneReadyTick, setSceneReadyTick] = useState(0);
  const unrollDirRef = useRef(1);

  useEffect(() => {
    if (!autoUnroll || subMode !== "unroll") return;
    const id = window.setInterval(() => {
      setUnrollPct((prev) => {
        let next = prev + unrollDirRef.current * 2;
        if (next >= 100) {
          next = 100;
          unrollDirRef.current = -1;
        } else if (next <= 0) {
          next = 0;
          unrollDirRef.current = 1;
        }
        return next;
      });
    }, 35);
    return () => window.clearInterval(id);
  }, [autoUnroll, subMode]);

  const handleInit = useCallback(
    ({
      scene,
      camera,
      controls,
    }: {
      scene: THREE.Scene;
      camera: THREE.PerspectiveCamera;
      controls: OrbitControls;
    }) => {
      camera.position.set(0.8, 3.8, 7.6);
      controls.target.set(0, 1.2, 0);

      const grid = new THREE.GridHelper(12, 12, 0xcbd5e1, 0xe2e8f0);
      scene.add(grid);

      const group = new THREE.Group();
      scene.add(group);
      rootGroupRef.current = group;
      setSceneReadyTick((t) => t + 1);

      return () => {
        rootGroupRef.current = null;
      };
    },
    []
  );

  useEffect(() => {
    const group = rootGroupRef.current;
    if (!group) return;
    clearAndDisposeGroup(group);

    if (subMode === "unroll") {
      const t = unrollPct / 100;
      const segU = 56;
      const circumference = 2 * Math.PI * radius;
      const phi = 2 * Math.PI * (1 - t);

      const positions: number[] = [];
      const indices: number[] = [];
      for (let i = 0; i <= segU; i++) {
        const u = i / segU - 0.5;
        let x: number;
        let z: number;
        if (phi > 0.002) {
          const rEff = circumference / phi;
          const ang = u * phi;
          x = rEff * Math.sin(ang);
          z = -radius + rEff * (1 - Math.cos(ang));
        } else {
          x = u * circumference;
          z = -radius;
        }
        positions.push(x, 0, z);
        positions.push(x, height, z);
      }
      for (let i = 0; i < segU; i++) {
        const a = i * 2;
        const b = a + 1;
        const c = a + 2;
        const d = a + 3;
        indices.push(a, c, b, b, c, d);
      }

      const sideGeom = new THREE.BufferGeometry();
      sideGeom.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
      sideGeom.setIndex(indices);
      sideGeom.computeVertexNormals();

      const sideMat = new THREE.MeshStandardMaterial({
        color: 0x3b82f6,
        roughness: 0.35,
        metalness: 0.05,
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.88,
      });
      group.add(new THREE.Mesh(sideGeom, sideMat));

      const capGeom = new THREE.CylinderGeometry(radius, radius, 0.05, 48);
      const capMat = new THREE.MeshStandardMaterial({
        color: 0xf59e0b,
        roughness: 0.4,
        transparent: true,
        opacity: 0.9,
      });

      const topPivot = new THREE.Group();
      topPivot.position.set(0, height, -radius);
      topPivot.rotation.x = -t * (Math.PI / 2);
      const topCap = new THREE.Mesh(capGeom, capMat);
      topCap.position.set(0, 0, radius);
      topPivot.add(topCap);
      group.add(topPivot);

      const botPivot = new THREE.Group();
      botPivot.position.set(0, 0.03, -radius);
      botPivot.rotation.x = t * (Math.PI / 2);
      const botCap = new THREE.Mesh(capGeom, capMat);
      botCap.position.set(0, 0, radius);
      botPivot.add(botCap);
      group.add(botPivot);
    } else {
      const spacing = Math.max(radius * 2.5, 3.0);
      const cylX = -spacing / 2;
      const glassMat = new THREE.MeshPhysicalMaterial({
        color: 0xe0f2fe,
        transparent: true,
        opacity: 0.28,
        roughness: 0.1,
        metalness: 0.05,
        side: THREE.DoubleSide,
      });
      const cylMesh = new THREE.Mesh(
        new THREE.CylinderGeometry(radius, radius, height, 48, 1, false),
        glassMat
      );
      cylMesh.position.set(cylX, height / 2, 0);
      group.add(cylMesh);

      for (const frac of [1 / 3, 2 / 3, 1]) {
        const ring = new THREE.Mesh(
          new THREE.TorusGeometry(radius + 0.015, 0.02, 10, 48),
          new THREE.MeshBasicMaterial({
            color: pourCount / 3 >= frac - 0.01 ? 0x0284c7 : 0x94a3b8,
          })
        );
        ring.rotation.x = Math.PI / 2;
        ring.position.set(cylX, height * frac, 0);
        group.add(ring);
      }

      if (pourCount > 0) {
        const fillH = Math.max(0.05, height * (pourCount / 3));
        const waterMesh = new THREE.Mesh(
          new THREE.CylinderGeometry(radius - 0.04, radius - 0.04, fillH, 48),
          new THREE.MeshStandardMaterial({
            color: 0x0ea5e9,
            transparent: true,
            opacity: 0.78,
            roughness: 0.15,
          })
        );
        waterMesh.position.set(cylX, fillH / 2 + 0.02, 0);
        group.add(waterMesh);
      }

      const coneX = spacing / 2;
      const coneMesh = new THREE.Mesh(
        new THREE.ConeGeometry(radius, height, 48),
        new THREE.MeshStandardMaterial({
          color: 0xf97316,
          transparent: true,
          opacity: 0.82,
          roughness: 0.3,
        })
      );
      coneMesh.position.set(coneX, height / 2, 0);
      group.add(coneMesh);

      const baseRing = new THREE.Mesh(
        new THREE.TorusGeometry(radius + 0.02, 0.025, 10, 48),
        new THREE.MeshBasicMaterial({ color: 0xea580c })
      );
      baseRing.rotation.x = Math.PI / 2;
      baseRing.position.set(coneX, 0.03, 0);
      group.add(baseRing);
    }
  }, [subMode, radius, height, unrollPct, pourCount, sceneReadyTick]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant={subMode === "unroll" ? "default" : "outline"}
          onClick={() => setSubMode("unroll")}
          className="h-8 text-xs"
        >
          <Cylinder className="h-3.5 w-3.5" />
          圆柱侧面展开证明 (S侧 = 2πrh)
        </Button>
        <Button
          size="sm"
          variant={subMode === "pour" ? "teal" : "outline"}
          onClick={() => setSubMode("pour")}
          className="h-8 text-xs"
        >
          <Droplets className="h-3.5 w-3.5" />
          等底等高圆锥 3:1 倒水实验
        </Button>
      </div>

      <ThreeViewport
        onInit={handleInit}
        heightClass={heightClass}
        hintText="拖动鼠标 360° 观察圆柱侧面展开矩形与等底等高圆锥水位刻度"
      />

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 md:grid-cols-2">
        <div className="space-y-2 text-xs">
          <label className="block space-y-1">
            <span className="font-bold text-slate-700">底面半径 r = {radius.toFixed(1)} cm</span>
            <input
              type="range"
              min={0.8}
              max={2.2}
              step={0.2}
              value={radius}
              onChange={(e) => setRadius(Number(e.target.value))}
              className="w-full accent-blue-600"
            />
          </label>
          <label className="block space-y-1">
            <span className="font-bold text-slate-700">图形高度 h = {height.toFixed(1)} cm</span>
            <input
              type="range"
              min={1.4}
              max={4.0}
              step={0.2}
              value={height}
              onChange={(e) => setHeight(Number(e.target.value))}
              className="w-full accent-teal-600"
            />
          </label>
        </div>

        {subMode === "unroll" ? (
          <div className="space-y-2 text-xs">
            <div className="flex items-center justify-between font-bold text-blue-900">
              <span>📜 侧面展开进度：{unrollPct}%</span>
              <Button
                size="sm"
                variant={autoUnroll ? "destructive" : "default"}
                onClick={() => setAutoUnroll((v) => !v)}
                className="h-6 text-[11px]"
              >
                {autoUnroll ? "暂停" : "自动展开"}
              </Button>
            </div>
            <input
              type="range"
              min={0}
              max={100}
              value={unrollPct}
              onChange={(e) => {
                setAutoUnroll(false);
                setUnrollPct(Number(e.target.value));
              }}
              aria-label="圆柱展开进度"
              className="w-full accent-blue-600"
            />
            <div className="rounded-lg bg-white p-2 border border-blue-100 text-slate-700 space-y-0.5">
              <div>展开后长方形的长 = 底面周长 C = 2πr ≈ <strong>{metrics.circumference.toFixed(2)} cm</strong></div>
              <div>侧面积 S侧 = C × h ≈ <strong>{metrics.lateralArea.toFixed(2)} cm²</strong> ｜ 表面积 ≈ <strong>{metrics.surfaceArea.toFixed(2)} cm²</strong></div>
            </div>
          </div>
        ) : (
          <div className="space-y-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant="teal"
                disabled={pourCount >= 3}
                onClick={() => setPourCount((c) => Math.min(3, c + 1))}
                className="h-8 text-xs"
              >
                <Droplets className="h-3.5 w-3.5" />
                倒满第 {Math.min(3, pourCount + 1)} 锥水 ({pourCount}/3)
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setPourCount(0)}
                className="h-8 text-xs"
              >
                <RotateCcw className="h-3 w-3" /> 倒空重测
              </Button>
            </div>
            <div className="rounded-lg bg-white p-2.5 border border-teal-100 text-slate-700 space-y-1">
              <div>
                当前圆柱水位：
                <strong className="text-sky-700">
                  {pourCount === 0
                    ? "0（空）"
                    : pourCount === 3
                      ? "3/3 = 1（刚好倒满整整 1 个圆柱！）"
                      : `${pourCount}/3 满`}
                </strong>
              </div>
              <div>
                V圆柱 ≈ <strong>{metrics.cylinderVolume.toFixed(2)} cm³</strong> ｜ V圆锥 = ⅓ V圆柱 ≈{" "}
                <strong className="text-orange-700">{metrics.coneVolume.toFixed(2)} cm³</strong>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/* ==================== Lab 4: 3D Fraction Pizza (Compare & Add Modes) ==================== */

function createWedgeGeometry(
  innerR: number,
  outerR: number,
  startAng: number,
  endAng: number,
  depth: number
): THREE.ExtrudeGeometry {
  const shape = new THREE.Shape();
  shape.moveTo(Math.cos(startAng) * innerR, Math.sin(startAng) * innerR);
  shape.lineTo(Math.cos(startAng) * outerR, Math.sin(startAng) * outerR);
  shape.absarc(0, 0, outerR, startAng, endAng, false);
  shape.lineTo(Math.cos(endAng) * innerR, Math.sin(endAng) * innerR);
  shape.absarc(0, 0, innerR, endAng, startAng, true);
  return new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: true,
    bevelThickness: 0.03,
    bevelSize: 0.025,
    bevelSegments: 2,
  });
}

function Fraction3DLab({
  heightClass,
  defaultSubMode = "add",
}: {
  heightClass: string;
  defaultSubMode?: "compare" | "add";
}) {
  const [subMode, setSubMode] = useState<"compare" | "add">(defaultSubMode);
  // Add mode states
  const [denom, setDenom] = useState(8);
  const [partA, setPartA] = useState(3);
  const [partB, setPartB] = useState(1);
  const [showMisconception, setShowMisconception] = useState(true);
  // Compare mode states
  const [leftDen, setLeftDen] = useState(4);
  const [leftNum, setLeftNum] = useState(1);
  const [rightDen, setRightDen] = useState(8);
  const [rightNum, setRightNum] = useState(1);

  useEffect(() => {
    setSubMode(defaultSubMode);
  }, [defaultSubMode]);

  const safeA = Math.min(partA, denom - 1);
  const safeB = Math.min(partB, denom - safeA);
  const sumNum = safeA + safeB;
  const g = gcd(sumNum, denom);
  const simpNum = sumNum / g;
  const simpDen = denom / g;

  const safeLeftNum = Math.min(leftNum, leftDen);
  const safeRightNum = Math.min(rightNum, rightDen);
  const leftVal = safeLeftNum / leftDen;
  const rightVal = safeRightNum / rightDen;
  const cmpSymbol =
    Math.abs(leftVal - rightVal) < 1e-6 ? "=" : leftVal > rightVal ? ">" : "<";

  const groupRef = useRef<THREE.Group | null>(null);
  const [sceneReadyTick, setSceneReadyTick] = useState(0);

  const handleInit = useCallback(
    ({
      scene,
      camera,
      controls,
    }: {
      scene: THREE.Scene;
      camera: THREE.PerspectiveCamera;
      controls: OrbitControls;
    }) => {
      camera.position.set(0, 5.2, 5.4);
      controls.target.set(0, 0.2, 0);

      const group = new THREE.Group();
      scene.add(group);
      groupRef.current = group;
      setSceneReadyTick((t) => t + 1);

      return () => {
        groupRef.current = null;
      };
    },
    []
  );

  useEffect(() => {
    const group = groupRef.current;
    if (!group) return;
    clearAndDisposeGroup(group);

    const buildPie = (
      cx: number,
      totalSlices: number,
      aCount: number,
      bCount: number,
      radius: number,
      trayColor: number,
      colorA = 0x3b82f6,
      colorB = 0xf59e0b
    ) => {
      const pie = new THREE.Group();
      pie.position.set(cx, 0, 0);

      const tray = new THREE.Mesh(
        new THREE.CylinderGeometry(radius + 0.18, radius + 0.24, 0.12, 48),
        new THREE.MeshStandardMaterial({ color: trayColor, roughness: 0.65 })
      );
      tray.position.y = -0.06;
      pie.add(tray);

      const step = (Math.PI * 2) / totalSlices;
      const gap = 0.035;
      for (let i = 0; i < totalSlices; i++) {
        const start = i * step + gap / 2;
        const end = (i + 1) * step - gap / 2;
        const geom = createWedgeGeometry(0.08, radius, start, end, 0.34);
        const isA = i < aCount;
        const isB = i >= aCount && i < aCount + bCount;
        const mat = new THREE.MeshStandardMaterial({
          color: isA ? colorA : isB ? colorB : 0xe2e8f0,
          roughness: 0.35,
          transparent: !isA && !isB,
          opacity: isA || isB ? 0.96 : 0.42,
        });
        const mesh = new THREE.Mesh(geom, mat);
        mesh.rotation.x = -Math.PI / 2;
        mesh.position.y = isA || isB ? 0.08 : 0.02;
        pie.add(mesh);
      }
      group.add(pie);
    };

    if (subMode === "compare") {
      buildPie(-2.15, leftDen, safeLeftNum, 0, 1.65, 0xeff6ff, 0x2563eb);
      buildPie(2.15, rightDen, safeRightNum, 0, 1.65, 0xfffbeb, 0xf59e0b);
    } else if (showMisconception) {
      buildPie(-2.15, denom, safeA, safeB, 1.65, 0xfffbeb);
      buildPie(2.15, denom * 2, safeA, safeB, 1.65, 0xfff1f2);
    } else {
      buildPie(0, denom, safeA, safeB, 2.0, 0xfffbeb);
    }
  }, [
    subMode,
    denom,
    safeA,
    safeB,
    showMisconception,
    leftDen,
    safeLeftNum,
    rightDen,
    safeRightNum,
    sceneReadyTick,
  ]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            size="sm"
            variant={subMode === "compare" ? "default" : "outline"}
            onClick={() => setSubMode("compare")}
            className="h-7.5 text-xs"
          >
            ⚖️ 认识分数 & 双盘比大小
          </Button>
          <Button
            size="sm"
            variant={subMode === "add" ? "teal" : "outline"}
            onClick={() => setSubMode("add")}
            className="h-7.5 text-xs"
          >
            ➕ 同分母分数加法 & 避坑对比
          </Button>
        </div>

        {subMode === "add" && (
          <Button
            size="sm"
            variant={showMisconception ? "destructive" : "outline"}
            onClick={() => setShowMisconception((v) => !v)}
            className="h-7 text-xs"
          >
            🕵️ {showMisconception ? "已开启：对比小迷糊错解" : "开启对比：分母相加错在哪"}
          </Button>
        )}
      </div>

      <ThreeViewport
        onInit={handleInit}
        heightClass={heightClass}
        hintText={
          subMode === "compare"
            ? "左盘 vs 右盘 3D 立体比大小 · 看看为什么平均分得越多，每份反而越小！"
            : "左盘 = 正确同分母相加 · 右盘 = 错误「分母相加」导致每块缩小一半！"
        }
      />

      {subMode === "compare" ? (
        <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 md:grid-cols-3 text-xs">
          <div className="space-y-1.5">
            <div className="font-bold text-blue-700">
              🔵 左盘分数：{safeLeftNum}/{leftDen}
            </div>
            <label className="block">
              <span>平均切 {leftDen} 份（分母）</span>
              <input
                type="range"
                min={2}
                max={12}
                value={leftDen}
                onChange={(e) => {
                  const d = Number(e.target.value);
                  setLeftDen(d);
                  if (leftNum > d) setLeftNum(d);
                }}
                className="w-full accent-blue-600"
              />
            </label>
            <label className="block">
              <span>取 {safeLeftNum} 份（分子）</span>
              <input
                type="range"
                min={1}
                max={leftDen}
                value={safeLeftNum}
                onChange={(e) => setLeftNum(Number(e.target.value))}
                className="w-full accent-blue-600"
              />
            </label>
          </div>

          <div className="space-y-1.5">
            <div className="font-bold text-amber-700">
              🟠 右盘分数：{safeRightNum}/{rightDen}
            </div>
            <label className="block">
              <span>平均切 {rightDen} 份（分母）</span>
              <input
                type="range"
                min={2}
                max={12}
                value={rightDen}
                onChange={(e) => {
                  const d = Number(e.target.value);
                  setRightDen(d);
                  if (rightNum > d) setRightNum(d);
                }}
                className="w-full accent-amber-500"
              />
            </label>
            <label className="block">
              <span>取 {safeRightNum} 份（分子）</span>
              <input
                type="range"
                min={1}
                max={rightDen}
                value={safeRightNum}
                onChange={(e) => setRightNum(Number(e.target.value))}
                className="w-full accent-amber-500"
              />
            </label>
          </div>

          <div className="rounded-lg bg-white p-3 border border-slate-200 flex flex-col justify-center gap-1.5">
            <div className="text-base font-black text-center text-slate-900">
              <span className="text-blue-700">{safeLeftNum}/{leftDen}</span>{" "}
              <span className="rounded-lg bg-amber-100 px-2 py-0.5 text-amber-800">
                {cmpSymbol}
              </span>{" "}
              <span className="text-amber-700">{safeRightNum}/{rightDen}</span>
            </div>
            <div className="text-slate-600 leading-relaxed">
              💡 <strong>口诀：</strong>分子相同比「每份大小」，分母越大份数越多，每一块反而<strong>越小</strong>；分母相同比分子，拿的块多就更大！
            </div>
          </div>
        </div>
      ) : (
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="font-bold text-slate-700">🍕 平均切几份 (分母)：</span>
            {[4, 6, 8, 10, 12].map((d) => (
              <Button
                key={d}
                size="sm"
                variant={denom === d ? "default" : "outline"}
                onClick={() => {
                  setDenom(d);
                  setPartA((a) => Math.min(a, d - 1));
                  setPartB((b) => Math.min(b, Math.max(1, d - Math.min(partA, d - 1))));
                }}
                className="h-7 px-2.5 text-xs"
              >
                {d} 份
              </Button>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 md:grid-cols-2 text-xs">
            <div className="space-y-2">
              <label className="block space-y-1">
                <span className="font-bold text-blue-700">🔵 蓝色部分：{safeA}/{denom}</span>
                <input
                  type="range"
                  min={1}
                  max={Math.max(1, denom - 1)}
                  value={safeA}
                  onChange={(e) => {
                    const nextA = Number(e.target.value);
                    setPartA(nextA);
                    if (nextA + partB > denom) setPartB(Math.max(0, denom - nextA));
                  }}
                  className="w-full accent-blue-600"
                />
              </label>
              <label className="block space-y-1">
                <span className="font-bold text-amber-700">🟠 橙色部分：{safeB}/{denom}</span>
                <input
                  type="range"
                  min={0}
                  max={Math.max(0, denom - safeA)}
                  value={safeB}
                  onChange={(e) => setPartB(Number(e.target.value))}
                  className="w-full accent-amber-500"
                />
              </label>
            </div>

            <div className="space-y-1.5 rounded-lg bg-white p-2.5 border border-slate-200">
              <div className="font-extrabold text-green-700">
                ✅ 正确结果（左盘）：{safeA}/{denom} + {safeB}/{denom} = {sumNum}/{denom}
                {g > 1 ? ` = ${simpNum}/${simpDen}（已约分）` : ""}
              </div>
              {showMisconception && (
                <div className="text-rose-700">
                  ❌ 小迷糊错解（右盘）：分子分母乱相加 → {sumNum}/{denom * 2}（每块缩小一半，明显比左盘少！）
                </div>
              )}
              <div className="text-slate-500">
                💡 口诀：同分母分数相加，<strong>分母不变</strong>，只把<strong>分子相加</strong>！
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/* ==================== Lab 5: 3D Interactive Clock (时、分、秒) ==================== */

function Clock3DLab({ heightClass }: { heightClass: string }) {
  const [startHour, setStartHour] = useState(8);
  const [startMin, setStartMin] = useState(15);
  const [elapsedMin, setElapsedMin] = useState(25);
  const [seconds, setSeconds] = useState(0);
  const [running, setRunning] = useState(false);

  const totalEndMin = startHour * 60 + startMin + elapsedMin;
  const endHour = ((Math.floor(totalEndMin / 60) - 1 + 12) % 12) + 1;
  const endMin = totalEndMin % 60;

  const groupRef = useRef<THREE.Group | null>(null);
  const [sceneReadyTick, setSceneReadyTick] = useState(0);

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => {
      setSeconds((s) => {
        if (s >= 59) {
          setElapsedMin((m) => (m < 90 ? m + 1 : 0));
          return 0;
        }
        return s + 1;
      });
    }, 120);
    return () => window.clearInterval(id);
  }, [running]);

  const handleInit = useCallback(
    ({
      scene,
      camera,
      controls,
    }: {
      scene: THREE.Scene;
      camera: THREE.PerspectiveCamera;
      controls: OrbitControls;
    }) => {
      camera.position.set(0, 1.4, 6.2);
      controls.target.set(0, 0, 0);

      const group = new THREE.Group();
      scene.add(group);
      groupRef.current = group;
      setSceneReadyTick((t) => t + 1);

      return () => {
        groupRef.current = null;
      };
    },
    []
  );

  useEffect(() => {
    const group = groupRef.current;
    if (!group) return;
    clearAndDisposeGroup(group);

    // Outer 3D clock rim
    const rim = new THREE.Mesh(
      new THREE.CylinderGeometry(2.35, 2.45, 0.36, 64),
      new THREE.MeshStandardMaterial({ color: 0x2563eb, roughness: 0.35 })
    );
    rim.rotation.x = Math.PI / 2;
    rim.position.z = -0.18;
    group.add(rim);

    // Dial face with numbers
    const dialTex = makeClockDialTexture();
    const dial = new THREE.Mesh(
      new THREE.CircleGeometry(2.18, 64),
      new THREE.MeshStandardMaterial({
        map: dialTex || undefined,
        color: 0xffffff,
        roughness: 0.6,
      })
    );
    dial.position.z = 0.01;
    group.add(dial);

    // Elapsed minutes glowing sector on dial
    if (elapsedMin > 0) {
      const startAng = Math.PI / 2 - (startMin / 60) * Math.PI * 2;
      const sweep = Math.min(elapsedMin, 60) / 60 * Math.PI * 2;
      const secShape = new THREE.Shape();
      secShape.moveTo(0, 0);
      secShape.absarc(0, 0, 1.85, startAng, startAng - sweep, true);
      secShape.lineTo(0, 0);
      const secMesh = new THREE.Mesh(
        new THREE.ShapeGeometry(secShape, 48),
        new THREE.MeshBasicMaterial({
          color: 0x38bdf8,
          transparent: true,
          opacity: 0.32,
          side: THREE.DoubleSide,
        })
      );
      secMesh.position.z = 0.03;
      group.add(secMesh);
    }

    // Hour hand (continuous rotation linked to minutes)
    const hourAngle = -(((endHour % 12) + endMin / 60) / 12) * Math.PI * 2;
    const hourPivot = new THREE.Group();
    hourPivot.rotation.z = hourAngle;
    const hourHand = new THREE.Mesh(
      new THREE.BoxGeometry(0.14, 1.15, 0.06),
      new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.3 })
    );
    hourHand.position.set(0, 0.48, 0.08);
    hourPivot.add(hourHand);
    group.add(hourPivot);

    // Minute hand
    const minAngle = -((endMin + seconds / 60) / 60) * Math.PI * 2;
    const minPivot = new THREE.Group();
    minPivot.rotation.z = minAngle;
    const minHand = new THREE.Mesh(
      new THREE.BoxGeometry(0.09, 1.62, 0.06),
      new THREE.MeshStandardMaterial({ color: 0x2563eb, roughness: 0.3 })
    );
    minHand.position.set(0, 0.72, 0.14);
    minPivot.add(minHand);
    group.add(minPivot);

    // Second hand
    const secAngle = -(seconds / 60) * Math.PI * 2;
    const secPivot = new THREE.Group();
    secPivot.rotation.z = secAngle;
    const secHand = new THREE.Mesh(
      new THREE.BoxGeometry(0.04, 1.85, 0.04),
      new THREE.MeshStandardMaterial({ color: 0xe11d48, roughness: 0.3 })
    );
    secHand.position.set(0, 0.78, 0.2);
    secPivot.add(secHand);
    group.add(secPivot);

    // Center cap
    const cap = new THREE.Mesh(
      new THREE.CylinderGeometry(0.14, 0.14, 0.12, 24),
      new THREE.MeshStandardMaterial({ color: 0xf59e0b, metalness: 0.2, roughness: 0.3 })
    );
    cap.rotation.x = Math.PI / 2;
    cap.position.z = 0.22;
    group.add(cap);
  }, [startMin, elapsedMin, endHour, endMin, seconds, sceneReadyTick]);

  const fmtTime = (h: number, m: number) =>
    `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          <Button
            size="sm"
            variant={running ? "destructive" : "default"}
            onClick={() => setRunning((v) => !v)}
            className="h-7.5 text-xs"
          >
            {running ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
            {running ? "暂停走针" : "演示秒针转1圈=1分"}
          </Button>
          {[5, 15, 30, 60].map((step) => (
            <Button
              key={step}
              size="sm"
              variant="outline"
              onClick={() => setElapsedMin((m) => Math.min(90, m + step))}
              className="h-7.5 text-xs"
            >
              +{step}分
            </Button>
          ))}
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setRunning(false);
              setElapsedMin(0);
              setSeconds(0);
            }}
            className="h-7.5 text-xs text-slate-500"
          >
            <RotateCcw className="h-3 w-3" /> 归零
          </Button>
        </div>

        <Badge variant="default" className="text-xs font-mono">
          ⏰ {fmtTime(endHour, endMin)}:{String(seconds).padStart(2, "0")}
        </Badge>
      </div>

      <ThreeViewport
        onInit={handleInit}
        heightClass={heightClass}
        hintText="拖动观察立体表盘 · 红色细针=秒针（走1圈=1分） · 蓝色长针=分针 · 黑色短针=时针"
      />

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-blue-100 bg-blue-50/40 p-3 md:grid-cols-2 text-xs">
        <div className="space-y-2">
          <label className="block space-y-0.5">
            <span className="font-bold text-slate-700">开始时刻：{fmtTime(startHour, startMin)}</span>
            <div className="grid grid-cols-2 gap-2">
              <input
                type="range"
                min={1}
                max={12}
                value={startHour}
                onChange={(e) => setStartHour(Number(e.target.value))}
                className="w-full accent-slate-700"
                aria-label="开始小时"
              />
              <input
                type="range"
                min={0}
                max={55}
                step={5}
                value={startMin}
                onChange={(e) => setStartMin(Number(e.target.value))}
                className="w-full accent-blue-600"
                aria-label="开始分钟"
              />
            </div>
          </label>
          <label className="block space-y-0.5">
            <span className="font-bold text-sky-700">蓝色扇形 · 经过时间：{elapsedMin} 分钟</span>
            <input
              type="range"
              min={0}
              max={90}
              value={elapsedMin}
              onChange={(e) => setElapsedMin(Number(e.target.value))}
              className="w-full accent-sky-500"
              aria-label="经过分钟数"
            />
          </label>
        </div>

        <div className="rounded-lg bg-white p-2.5 border border-blue-100 space-y-1">
          <div className="font-extrabold text-blue-800">
            🕒 {fmtTime(startHour, startMin)} ＋ {elapsedMin} 分钟 ＝ {fmtTime(endHour, endMin)}
          </div>
          <div className="text-slate-600">
            1 时 = 60 分 ｜ 1 分 = 60 秒（秒针每走 1 大格 = 5 秒，走完 1 圈分针刚好前进 1 小格！）
          </div>
        </div>
      </div>
    </div>
  );
}

/* ==================== Lab 6: 3D Fence Perimeter & Tile Area Lab ==================== */

function PerimeterArea3DLab({
  heightClass,
  defaultFocus = "perimeter",
}: {
  heightClass: string;
  defaultFocus?: "perimeter" | "area";
}) {
  const [lengthA, setLengthA] = useState(5);
  const [widthB, setWidthB] = useState(3);
  const [focusView, setFocusView] = useState<"perimeter" | "area" | "both">(
    defaultFocus
  );

  useEffect(() => {
    setFocusView(defaultFocus);
  }, [defaultFocus]);

  const perimeter = 2 * (lengthA + widthB);
  const area = lengthA * widthB;
  const isSquare = lengthA === widthB;

  const groupRef = useRef<THREE.Group | null>(null);
  const [sceneReadyTick, setSceneReadyTick] = useState(0);

  const handleInit = useCallback(
    ({
      scene,
      camera,
      controls,
    }: {
      scene: THREE.Scene;
      camera: THREE.PerspectiveCamera;
      controls: OrbitControls;
    }) => {
      camera.position.set(0, 7.2, 6.8);
      controls.target.set(0, 0.2, 0);

      const grid = new THREE.GridHelper(12, 12, 0xcbd5e1, 0xe2e8f0);
      scene.add(grid);

      const group = new THREE.Group();
      scene.add(group);
      groupRef.current = group;
      setSceneReadyTick((t) => t + 1);

      return () => {
        groupRef.current = null;
      };
    },
    []
  );

  useEffect(() => {
    const group = groupRef.current;
    if (!group) return;
    clearAndDisposeGroup(group);

    // 1x1 cm square floor tiles (Area)
    const tileH = focusView === "area" ? 0.34 : 0.14;
    const tileGeom = new THREE.BoxGeometry(0.92, tileH, 0.92);
    const tileEdge = new THREE.EdgesGeometry(tileGeom);
    const edgeMat = new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.3 });

    for (let x = 0; x < lengthA; x++) {
      for (let z = 0; z < widthB; z++) {
        const mat = new THREE.MeshStandardMaterial({
          color: (x + z) % 2 === 0 ? 0x38bdf8 : 0x0ea5e9,
          roughness: 0.35,
          transparent: focusView === "perimeter",
          opacity: focusView === "perimeter" ? 0.32 : 0.95,
        });
        const tile = new THREE.Mesh(tileGeom, mat);
        tile.position.set(
          x - (lengthA - 1) / 2,
          tileH / 2,
          z - (widthB - 1) / 2
        );
        tile.add(new THREE.LineSegments(tileEdge, edgeMat));
        group.add(tile);
      }
    }

    // 3D Outer Fence Rails (Perimeter = 2a + 2b)
    const fenceH = focusView === "perimeter" ? 0.56 : 0.26;
    const fenceMat = new THREE.MeshStandardMaterial({
      color: 0xf97316,
      roughness: 0.35,
      transparent: focusView === "area",
      opacity: focusView === "area" ? 0.28 : 0.98,
    });
    const halfW = lengthA / 2;
    const halfD = widthB / 2;

    const topRail = new THREE.Mesh(new THREE.BoxGeometry(lengthA + 0.14, fenceH, 0.14), fenceMat);
    topRail.position.set(0, fenceH / 2, -halfD - 0.07);
    const botRail = topRail.clone();
    botRail.position.set(0, fenceH / 2, halfD + 0.07);

    const leftRail = new THREE.Mesh(new THREE.BoxGeometry(0.14, fenceH, widthB + 0.14), fenceMat);
    leftRail.position.set(-halfW - 0.07, fenceH / 2, 0);
    const rightRail = leftRail.clone();
    rightRail.position.set(halfW + 0.07, fenceH / 2, 0);

    group.add(topRail, botRail, leftRail, rightRail);
  }, [lengthA, widthB, focusView, sceneReadyTick]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          <Button
            size="sm"
            variant={focusView === "perimeter" ? "amber" : "outline"}
            onClick={() => setFocusView("perimeter")}
            className="h-7.5 text-xs"
          >
            🚧 聚焦周长（橙色围栏绕一圈）
          </Button>
          <Button
            size="sm"
            variant={focusView === "area" ? "default" : "outline"}
            onClick={() => setFocusView("area")}
            className="h-7.5 text-xs"
          >
            🧱 聚焦面积（蓝色铺满几块砖）
          </Button>
          <Button
            size="sm"
            variant={focusView === "both" ? "teal" : "outline"}
            onClick={() => setFocusView("both")}
            className="h-7.5 text-xs"
          >
            🔍 同时对比
          </Button>
        </div>

        <Button
          size="sm"
          variant="outline"
          onClick={() => setWidthB(Math.min(6, lengthA))}
          className="h-7.5 text-xs"
        >
          变成正方形 ({Math.min(6, lengthA)}×{Math.min(6, lengthA)})
        </Button>
      </div>

      <ThreeViewport
        onInit={handleInit}
        heightClass={heightClass}
        hintText="橙色立体围栏 = 周长（绕外框一圈） · 蓝色 1cm² 方砖总数 = 面积（铺满内部）"
      />

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 md:grid-cols-2 text-xs">
        <div className="space-y-2">
          <label className="block space-y-0.5">
            <span className="font-bold text-slate-700">长 a = {lengthA} cm</span>
            <input
              type="range"
              min={2}
              max={8}
              value={lengthA}
              onChange={(e) => setLengthA(Number(e.target.value))}
              className="w-full accent-orange-500"
            />
          </label>
          <label className="block space-y-0.5">
            <span className="font-bold text-slate-700">宽 b = {widthB} cm</span>
            <input
              type="range"
              min={2}
              max={6}
              value={widthB}
              onChange={(e) => setWidthB(Number(e.target.value))}
              className="w-full accent-blue-600"
            />
          </label>
        </div>

        <div className="rounded-lg bg-white p-2.5 border border-slate-200 space-y-1">
          <div className="font-extrabold text-orange-700">
            🚧 {isSquare ? "正方形" : "长方形"}周长 C ={" "}
            {isSquare ? `${lengthA} × 4` : `(${lengthA} + ${widthB}) × 2`} = {perimeter} cm
          </div>
          <div className="font-extrabold text-blue-700">
            🧱 {isSquare ? "正方形" : "长方形"}面积 S = {lengthA} × {widthB} = {area} cm²（共 {area} 块方砖）
          </div>
          <div className="text-slate-500">
            💡 口诀：<strong>周长是一条线（围栏长度），面积是一大片（地砖块数）</strong>，千万别混用单位！
          </div>
        </div>
      </div>
    </div>
  );
}

/* ==================== Lab 7: 3D Base-10 Place Value & Multiplication Array ==================== */

function Base10Blocks3DLab({
  heightClass,
  defaultSubMode = "place",
}: {
  heightClass: string;
  defaultSubMode?: "place" | "multiply";
}) {
  const [subMode, setSubMode] = useState<"place" | "multiply">(defaultSubMode);
  const [value, setValue] = useState(135);
  const [colsA, setColsA] = useState(4);
  const [rowsB, setRowsB] = useState(3);

  useEffect(() => {
    setSubMode(defaultSubMode);
  }, [defaultSubMode]);

  const hundreds = Math.floor(value / 100);
  const tens = Math.floor((value % 100) / 10);
  const ones = value % 10;

  const groupRef = useRef<THREE.Group | null>(null);
  const [sceneReadyTick, setSceneReadyTick] = useState(0);

  const handleInit = useCallback(
    ({
      scene,
      camera,
      controls,
    }: {
      scene: THREE.Scene;
      camera: THREE.PerspectiveCamera;
      controls: OrbitControls;
    }) => {
      camera.position.set(0, 6.2, 8.2);
      controls.target.set(0, 0.5, 0);

      const grid = new THREE.GridHelper(14, 14, 0xcbd5e1, 0xe2e8f0);
      scene.add(grid);

      const group = new THREE.Group();
      scene.add(group);
      groupRef.current = group;
      setSceneReadyTick((t) => t + 1);

      return () => {
        groupRef.current = null;
      };
    },
    []
  );

  useEffect(() => {
    const group = groupRef.current;
    if (!group) return;
    clearAndDisposeGroup(group);

    if (subMode === "place") {
      // Hundreds flat plates (green, left)
      const hGeom = new THREE.BoxGeometry(2.2, 0.24, 2.2);
      const hMat = new THREE.MeshStandardMaterial({ color: 0x10b981, roughness: 0.35 });
      for (let i = 0; i < hundreds; i++) {
        const mesh = new THREE.Mesh(hGeom, hMat);
        mesh.position.set(-3.2, 0.14 + i * 0.28, 0);
        group.add(mesh);
      }

      // Tens rods (blue, center)
      const tGeom = new THREE.BoxGeometry(0.24, 0.24, 2.2);
      const tMat = new THREE.MeshStandardMaterial({ color: 0x3b82f6, roughness: 0.35 });
      for (let i = 0; i < tens; i++) {
        const mesh = new THREE.Mesh(tGeom, tMat);
        mesh.position.set(-0.9 + i * 0.32, 0.14, 0);
        group.add(mesh);
      }

      // Ones unit cubes (amber, right)
      const oGeom = new THREE.BoxGeometry(0.26, 0.26, 0.26);
      const oMat = new THREE.MeshStandardMaterial({ color: 0xf59e0b, roughness: 0.35 });
      for (let i = 0; i < ones; i++) {
        const row = Math.floor(i / 5);
        const col = i % 5;
        const mesh = new THREE.Mesh(oGeom, oMat);
        mesh.position.set(2.5 + col * 0.36, 0.15, -0.4 + row * 0.45);
        group.add(mesh);
      }
    } else {
      // 3D Multiplication Array (rowsB groups of colsA)
      const rowPalette = [0x3b82f6, 0x10b981, 0xf59e0b, 0x8b5cf6, 0xec4899, 0x06b6d4, 0xf97316, 0x84cc16];
      const cubeGeom = new THREE.BoxGeometry(0.76, 0.52, 0.76);
      const edgeGeom = new THREE.EdgesGeometry(cubeGeom);
      const edgeMat = new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.35 });

      for (let r = 0; r < rowsB; r++) {
        const mat = new THREE.MeshStandardMaterial({
          color: rowPalette[r % rowPalette.length],
          roughness: 0.35,
        });
        for (let c = 0; c < colsA; c++) {
          const mesh = new THREE.Mesh(cubeGeom, mat);
          mesh.position.set(
            (c - (colsA - 1) / 2) * 0.9,
            0.28,
            (r - (rowsB - 1) / 2) * 0.96
          );
          mesh.add(new THREE.LineSegments(edgeGeom, edgeMat));
          group.add(mesh);
        }
      }
    }
  }, [subMode, hundreds, tens, ones, colsA, rowsB, sceneReadyTick]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          <Button
            size="sm"
            variant={subMode === "place" ? "default" : "outline"}
            onClick={() => setSubMode("place")}
            className="h-7.5 text-xs"
          >
            🧱 十进制百/十/个数位积木
          </Button>
          <Button
            size="sm"
            variant={subMode === "multiply" ? "teal" : "outline"}
            onClick={() => setSubMode("multiply")}
            className="h-7.5 text-xs"
          >
            ✖️ 乘法阵列 & 倍的认识
          </Button>
        </div>

        {subMode === "place" ? (
          <div className="flex flex-wrap gap-1">
            <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => setValue((v) => Math.min(499, v + 1))}>
              +1（试满十进一）
            </Button>
            <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => setValue((v) => Math.min(499, v + 10))}>
              +10
            </Button>
            <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => setValue(129)}>
              预置 129
            </Button>
          </div>
        ) : (
          <Button
            size="sm"
            variant="outline"
            className="h-7 text-xs"
            onClick={() => {
              const nextCols = rowsB;
              const nextRows = Math.min(8, colsA);
              setColsA(nextCols);
              setRowsB(nextRows);
            }}
          >
            🔄 交换行列（验证交换律）
          </Button>
        )}
      </div>

      <ThreeViewport
        onInit={handleInit}
        heightClass={heightClass}
        hintText={
          subMode === "place"
            ? "绿板=百位(100) · 蓝棒=十位(10) · 橙块=个位(1)，点 +1 观察满十进一！"
            : "每种颜色代表 1 份（一行），直观理解「几个几相加 = 乘法」与倍的关系！"
        }
      />

      {subMode === "place" ? (
        <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 md:grid-cols-2 text-xs">
          <label className="space-y-1">
            <span className="font-bold text-slate-700">当前数值：{value}</span>
            <input
              type="range"
              min={1}
              max={499}
              value={value}
              onChange={(e) => setValue(Number(e.target.value))}
              className="w-full accent-blue-600"
            />
          </label>
          <div className="rounded-lg bg-white p-2.5 border border-slate-200 font-bold text-slate-800">
            {value} ＝ <span className="text-emerald-700">{hundreds} 个百</span> ＋{" "}
            <span className="text-blue-700">{tens} 个十</span> ＋{" "}
            <span className="text-amber-700">{ones} 个一</span>（满 10 个一自动合成 1 条十位棒！）
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 md:grid-cols-2 text-xs">
          <div className="space-y-2">
            <label className="block space-y-0.5">
              <span className="font-bold text-slate-700">每份有几个：{colsA} 个</span>
              <input
                type="range"
                min={1}
                max={9}
                value={colsA}
                onChange={(e) => setColsA(Number(e.target.value))}
                className="w-full accent-teal-600"
              />
            </label>
            <label className="block space-y-0.5">
              <span className="font-bold text-slate-700">共有几份（倍数）：{rowsB} 份</span>
              <input
                type="range"
                min={1}
                max={8}
                value={rowsB}
                onChange={(e) => setRowsB(Number(e.target.value))}
                className="w-full accent-blue-600"
              />
            </label>
          </div>
          <div className="rounded-lg bg-white p-2.5 border border-slate-200 space-y-1">
            <div className="font-extrabold text-teal-800">
              ✖️ {rowsB} 个 {colsA} 相加 ＝ {colsA} × {rowsB} ＝ {colsA * rowsB}
            </div>
            <div className="text-slate-600">
              💡 对应除法：{colsA * rowsB} ÷ {rowsB} = {colsA}（平均分），{colsA * rowsB} 是 {colsA} 的 {rowsB} 倍！
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/* ==================== Main Studio Wrapper ==================== */

interface Math3DLabStudioProps {
  knowledgeKey?: string;
  knowledgeKeys?: string[];
  unitTitle?: string;
  sectionTitle?: string;
  initialMode?: Math3DMode;
  expanded?: boolean;
}

const LAB_TABS: Array<{
  id: Math3DMode;
  label: string;
  icon: typeof Box;
}> = [
  { id: "cube_net", label: "正方体/长方体展开", icon: Box },
  { id: "cube_blocks", label: "搭积木三视图", icon: Blocks },
  { id: "cylinder_cone", label: "圆柱展开 & 圆锥倒水", icon: Cylinder },
  { id: "fraction_3d", label: "3D 分数切块", icon: PieChart },
  { id: "perimeter_area_3d", label: "3D 周长与面积", icon: Grid2x2 },
  { id: "clock_3d", label: "3D 联动钟表", icon: Clock },
  { id: "base10_3d", label: "3D 数位与乘法阵列", icon: SquareStack },
];

export default function Math3DLabStudio({
  knowledgeKey,
  knowledgeKeys,
  unitTitle,
  sectionTitle,
  initialMode,
  expanded = false,
}: Math3DLabStudioProps) {
  const matched = useMemo(
    () =>
      matchLessonTo3DLab({
        knowledgeKey,
        knowledgeKeys,
        unitTitle,
        sectionTitle,
      }),
    [knowledgeKey, knowledgeKeys, unitTitle, sectionTitle]
  );

  const [mode, setMode] = useState<Math3DMode>(
    initialMode || matched.mode || "cube_net"
  );
  const [showAllTools, setShowAllTools] = useState(!matched.matched);

  useEffect(() => {
    const nextMode = initialMode || matched.mode || "cube_net";
    setMode(nextMode);
    setShowAllTools(!matched.matched);
  }, [initialMode, matched.mode, matched.matched]);

  const heightClass = expanded ? "h-[520px]" : "h-[360px]";

  return (
    <div className="space-y-3" data-testid="math-3d-lab-studio">
      {/* Lesson-synced banner + optional toolbox switcher */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {matched.matched && mode === matched.mode ? (
            <Badge variant="default" className="text-[11px] font-bold">
              🎯 本节同步教具：{matched.matchLabel}
            </Badge>
          ) : (
            <Badge variant="amber" className="text-[11px] font-bold">
              🧰 自由探索模式（当前浏览其它 3D 教具）
            </Badge>
          )}
          <Badge variant="teal" className="text-[10.5px]">
            <Sparkles className="h-3 w-3 mr-1" />
            Three.js 本地渲染 · ¥0
          </Badge>
        </div>

        <div className="flex items-center gap-1.5">
          {matched.matched && mode !== matched.mode && (
            <Button
              size="sm"
              variant="default"
              onClick={() => {
                setMode(matched.mode!);
                setShowAllTools(false);
              }}
              className="h-7 text-xs"
            >
              回到本课专属教具
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            onClick={() => setShowAllTools((v) => !v)}
            className="h-7 text-xs"
          >
            <Wrench className="h-3 w-3" />
            {showAllTools ? "收起全部 3D 教具栏" : "切换其它 3D 教具"}
          </Button>
        </div>
      </div>

      {/* Full 7-tool selector (collapsed by default when lesson already has an exact match!) */}
      {showAllTools && (
        <div className="flex flex-wrap gap-1.5 rounded-xl border border-slate-200/80 bg-slate-50/70 p-2">
          {LAB_TABS.map((tab) => {
            const Icon = tab.icon;
            const active = mode === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setMode(tab.id)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-bold transition-all cursor-pointer",
                  active
                    ? "border-blue-600 bg-blue-600 text-white shadow-xs"
                    : "border-slate-200 bg-white text-slate-700 hover:border-blue-300 hover:bg-blue-50"
                )}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
      )}

      {/* Active 3D Lab */}
      {mode === "cube_net" && (
        <CubeNetLab
          heightClass={heightClass}
          defaultCuboid={matched.subPreset === "cuboid"}
        />
      )}
      {mode === "cube_blocks" && <CubeBlocksLab heightClass={heightClass} />}
      {mode === "cylinder_cone" && (
        <CylinderConeLab
          heightClass={heightClass}
          defaultSubMode={matched.subPreset === "pour" ? "pour" : "unroll"}
        />
      )}
      {mode === "fraction_3d" && (
        <Fraction3DLab
          heightClass={heightClass}
          defaultSubMode={
            matched.subPreset === "fraction_compare" ? "compare" : "add"
          }
        />
      )}
      {mode === "perimeter_area_3d" && (
        <PerimeterArea3DLab
          heightClass={heightClass}
          defaultFocus={matched.subPreset === "area" ? "area" : "perimeter"}
        />
      )}
      {mode === "clock_3d" && <Clock3DLab heightClass={heightClass} />}
      {mode === "base10_3d" && (
        <Base10Blocks3DLab
          heightClass={heightClass}
          defaultSubMode={
            matched.subPreset === "base10_multiply" ? "multiply" : "place"
          }
        />
      )}

      <div className="flex items-center gap-1.5 text-[11px] text-slate-500">
        <Layers className="h-3.5 w-3.5 text-indigo-500 shrink-0" />
        <span>
          已按本课知识点与标题精准匹配专属 3D 教具，支持鼠标 360° 拖拽、滚轮缩放与触屏互动。
        </span>
      </div>
    </div>
  );
}
