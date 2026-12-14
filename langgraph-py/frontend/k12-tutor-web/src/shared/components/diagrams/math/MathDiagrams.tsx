import React, { useEffect, useState } from "react";
import type { VisualDiagramSpec } from "@/shared/api/types";

export type DiagramComponent = React.FC<{ spec: VisualDiagramSpec }>;

function gcd(a: number, b: number): number {
  let x = Math.abs(Math.round(a));
  let y = Math.abs(Math.round(b));
  while (y !== 0) {
    const t = y;
    y = x % y;
    x = t;
  }
  return x || 1;
}

function FractionPieBarSvg({ spec }: { spec: VisualDiagramSpec }) {
  const isAdd = spec.kind === "fraction_add";
  const initDen = Math.max(2, Math.min(12, Number(spec.denominator || 4)));
  const initA = Number(isAdd ? (spec.part_a ?? 1) : (spec.filled ?? 1));
  const initB = Number(isAdd ? (spec.part_b ?? 3) : 0);

  const [den, setDen] = useState(initDen);
  const [a, setA] = useState(initA);
  const [b, setB] = useState(initB);
  const [compareWrong, setCompareWrong] = useState(false);
  const [showSimplify, setShowSimplify] = useState(false);

  useEffect(() => {
    setDen(Math.max(2, Math.min(12, Number(spec.denominator || 4))));
    setA(Number(isAdd ? (spec.part_a ?? 1) : (spec.filled ?? 1)));
    setB(Number(isAdd ? (spec.part_b ?? 3) : 0));
    setCompareWrong(false);
    setShowSimplify(false);
  }, [spec.denominator, spec.part_a, spec.part_b, spec.filled, isAdd]);

  const sum = Math.min(den, a + b);
  const g = gcd(sum, den);
  const simpNum = sum / g;
  const simpDen = den / g;

  const cx = 85;
  const cy = 82;
  const r = 60;
  const barW = 220;
  const segW = barW / den;

  const handleSliceClick = (idx: number) => {
    if (!isAdd) {
      setA(idx < a ? idx : idx + 1);
      return;
    }
    if (idx < a) {
      setA(Math.max(0, a - 1));
    } else if (idx < a + b) {
      setB(Math.max(0, b - 1));
    } else if (a + b < den) {
      setB(b + 1);
    }
  };

  const renderPie = (
    centerX: number,
    centerY: number,
    radius: number,
    n: number,
    countA: number,
    countB: number,
    interactive: boolean
  ) =>
    Array.from({ length: n }, (_, i) => {
      const a0 = ((-90 + (360 * i) / n) * Math.PI) / 180;
      const a1 = ((-90 + (360 * (i + 1)) / n) * Math.PI) / 180;
      const x0 = centerX + radius * Math.cos(a0);
      const y0 = centerY + radius * Math.sin(a0);
      const x1 = centerX + radius * Math.cos(a1);
      const y1 = centerY + radius * Math.sin(a1);
      const large = 360 / n > 180 ? 1 : 0;
      const fill = i < countA ? "#fb7185" : i < countA + countB ? "#2dd4bf" : "#f1f5f9";
      const hideCut = showSimplify && interactive && g > 1 && i % g !== 0;
      return (
        <path
          key={i}
          d={`M ${centerX} ${centerY} L ${x0.toFixed(1)} ${y0.toFixed(1)} A ${radius} ${radius} 0 ${large} 1 ${x1.toFixed(1)} ${y1.toFixed(1)} Z`}
          fill={fill}
          stroke={hideCut ? fill : "#ffffff"}
          strokeWidth={hideCut ? "0.5" : "2"}
          className={interactive ? "cursor-pointer transition-opacity hover:opacity-85" : ""}
          onClick={interactive ? () => handleSliceClick(i) : undefined}
        />
      );
    });

  const bars = Array.from({ length: den }, (_, i) => {
    const fill = i < a ? "#fb7185" : i < a + b ? "#2dd4bf" : "#e2e8f0";
    return (
      <rect
        key={i}
        x={175 + i * segW}
        y={58}
        width={Math.max(2, segW - 2)}
        height={34}
        rx={5}
        fill={fill}
        className="cursor-pointer transition-opacity hover:opacity-85"
        onClick={() => handleSliceClick(i)}
      />
    );
  });

  return (
    <div className="w-full space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/80 bg-white px-2.5 py-1.5 text-[11.5px] text-slate-700">
        <label className="flex items-center gap-1.5 font-semibold">
          <span>分母</span>
          <input
            type="range"
            min={2}
            max={12}
            value={den}
            onChange={(e) => {
              const nextDen = Number(e.target.value);
              setDen(nextDen);
              const nextA = Math.min(a, Math.max(1, Math.floor(nextDen / 2)));
              setA(nextA);
              setB(Math.min(b, Math.max(0, nextDen - nextA)));
            }}
            className="w-16 accent-blue-600 cursor-pointer"
          />
          <span className="font-mono font-bold text-blue-700 w-4">{den}</span>
        </label>

        {isAdd && (
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setCompareWrong((v) => !v)}
              className={`rounded-md border px-2 py-0.5 text-[11px] font-bold transition-colors cursor-pointer ${
                compareWrong
                  ? "border-rose-500 bg-rose-50 text-rose-700"
                  : "border-slate-200 bg-slate-50 text-slate-600 hover:border-rose-300"
              }`}
            >
              {compareWrong ? "✓ 正在对比错解" : `🔍 对比 ${sum}/${den * 2} 错解`}
            </button>
            {g > 1 && (
              <button
                type="button"
                onClick={() => setShowSimplify((v) => !v)}
                className={`rounded-md border px-2 py-0.5 text-[11px] font-bold transition-colors cursor-pointer ${
                  showSimplify
                    ? "border-teal-600 bg-teal-50 text-teal-700"
                    : "border-slate-200 bg-slate-50 text-slate-600 hover:border-teal-300"
                }`}
              >
                {showSimplify ? `✨ 已约分 = ${simpNum}/${simpDen}` : `✨ 约分合线`}
              </button>
            )}
          </div>
        )}
      </div>

      <svg viewBox="0 0 415 162" className="w-full max-w-[430px] mx-auto h-auto select-none">
        {renderPie(cx, cy, r, den, a, b, true)}
        <circle cx={cx} cy={cy} r={r} fill="none" stroke="#94a3b8" strokeWidth="1.5" />

        {compareWrong && isAdd ? (
          <>
            {renderPie(295, cy, r, den * 2, sum, 0, false)}
            <circle cx={295} cy={cy} r={r} fill="none" stroke="#f43f5e" strokeWidth="1.8" />
            <text x="85" y="156" textAnchor="middle" fontSize="11.5" fontWeight="800" fill="#0f766e">
              {`正确：${sum}/${den}${g > 1 ? ` (= ${simpNum}/${simpDen})` : ""}`}
            </text>
            <text x="295" y="156" textAnchor="middle" fontSize="11.5" fontWeight="800" fill="#e11d48">
              {`❌ 错解：${sum}/${den * 2}（面积少一半！）`}
            </text>
          </>
        ) : (
          <>
            {bars}
            {isAdd ? (
              <>
                <text x="175" y="42" fontSize="13" fill="#0f172a" fontWeight="800">
                  {`${a}/${den} + ${b}/${den} = ${sum}/${den}${g > 1 ? ` = ${simpNum}/${simpDen}` : ""}`}
                </text>
                <circle cx="182" cy="118" r="6" fill="#fb7185" />
                <text x="194" y="122" fontSize="12" fill="#334155" fontWeight="600">
                  {`粉块 ${a}/${den}`}
                </text>
                <circle cx="288" cy="118" r="6" fill="#2dd4bf" />
                <text x="300" y="122" fontSize="12" fill="#334155" fontWeight="600">
                  {`青块 ${b}/${den}`}
                </text>
                <text x="175" y="145" fontSize="11" fill="#64748b">
                  👆 直接点击西瓜瓣或方块增减涂色份数
                </text>
              </>
            ) : (
              <>
                <text x="175" y="42" fontSize="14" fill="#0f172a" fontWeight="800">
                  {`均分 ${den} 份，取 ${a} 份 = ${a}/${den}${g > 1 ? ` = ${simpNum}/${simpDen}` : ""}`}
                </text>
                <text x="175" y="120" fontSize="12" fill="#475569">
                  {`涂色：${a} 格 ｜ 空白：${den - a} 格（点击扇形可改份数）`}
                </text>
              </>
            )}
          </>
        )}
      </svg>
    </div>
  );
}

function PlaceValueAddSvg({ spec }: { spec: VisualDiagramSpec }) {
  const [a, setA] = useState(Number(spec.a ?? 380));
  const [b, setB] = useState(Number(spec.b ?? 550));
  const [step, setStep] = useState<number>(3); // 1=个位, 2=十位, 3=全部

  useEffect(() => {
    setA(Number(spec.a ?? 380));
    setB(Number(spec.b ?? 550));
    setStep(3);
  }, [spec.a, spec.b]);

  const res = a + b;
  const sA = String(a).padStart(3, " ");
  const sB = String(b).padStart(3, " ");
  const sR = String(res).padStart(3, " ");
  const carryTen = (a % 10) + (b % 10) >= 10;
  const carryHun =
    Math.floor((a % 100) / 10) + Math.floor((b % 100) / 10) + (carryTen ? 1 : 0) >= 10;
  const cols = ["百位", "十位", "个位"];
  const colFills = ["#dbeafe", "#ccfbf1", "#fef3c7"];
  const xs = [135, 195, 255];

  return (
    <div className="w-full space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/80 bg-white px-2.5 py-1.5 text-[11.5px] text-slate-700">
        <div className="flex items-center gap-2 font-semibold">
          <label className="flex items-center gap-1">
            数A
            <input
              type="number"
              min={10}
              max={499}
              value={a}
              onChange={(e) => setA(Math.max(0, Math.min(499, Number(e.target.value) || 0)))}
              className="w-14 rounded border border-slate-200 px-1.5 py-0.5 font-mono text-xs"
            />
          </label>
          <span>+</span>
          <label className="flex items-center gap-1">
            数B
            <input
              type="number"
              min={10}
              max={499}
              value={b}
              onChange={(e) => setB(Math.max(0, Math.min(499, Number(e.target.value) || 0)))}
              className="w-14 rounded border border-slate-200 px-1.5 py-0.5 font-mono text-xs"
            />
          </label>
        </div>
        <div className="flex items-center gap-1">
          {[1, 2, 3].map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStep(st)}
              className={`rounded-md border px-2 py-0.5 text-[11px] font-bold cursor-pointer ${
                step === st
                  ? "border-blue-600 bg-blue-600 text-white"
                  : "border-slate-200 bg-slate-50 text-slate-600"
              }`}
            >
              {st === 1 ? "①算个位" : st === 2 ? "②算十位" : "③全算完"}
            </button>
          ))}
        </div>
      </div>

      <svg viewBox="0 0 415 162" className="w-full max-w-[430px] mx-auto h-auto">
        {cols.map((c, i) => {
          const revealed = (i === 2 && step >= 1) || (i === 1 && step >= 2) || (i === 0 && step >= 3);
          const activeCol = (i === 2 && step === 1) || (i === 1 && step === 2) || (i === 0 && step === 3);
          return (
            <g key={c}>
              {activeCol && (
                <rect
                  x={xs[i] - 26}
                  y={10}
                  width={52}
                  height={142}
                  rx={10}
                  fill="#eff6ff"
                  stroke="#93c5fd"
                  strokeDasharray="3 2"
                />
              )}
              <rect x={xs[i] - 24} y={14} width={48} height={24} rx={7} fill={colFills[i]} />
              <text x={xs[i]} y={31} textAnchor="middle" fontSize="12" fontWeight="700" fill="#1e293b">
                {c}
              </text>
              <text x={xs[i]} y={68} textAnchor="middle" fontSize="24" fontWeight="800" fill="#0f172a">
                {sA[i]}
              </text>
              <text x={xs[i]} y={102} textAnchor="middle" fontSize="24" fontWeight="800" fill="#2563eb">
                {sB[i]}
              </text>
              <text
                x={xs[i]}
                y={144}
                textAnchor="middle"
                fontSize="26"
                fontWeight="900"
                fill={revealed ? "#0d9488" : "#cbd5e1"}
              >
                {revealed ? sR[i] : "?"}
              </text>
            </g>
          );
        })}
        <text x="86" y="102" fontSize="24" fontWeight="800" fill="#e11d48">
          +
        </text>
        <line x1="78" y1="114" x2="282" y2="114" stroke="#334155" strokeWidth="2.5" strokeLinecap="round" />
        {carryTen && step >= 1 && (
          <g>
            <circle cx="195" cy="114" r="9" fill="#ffe4e6" stroke="#e11d48" strokeWidth="1.5" />
            <text x="195" y="118" textAnchor="middle" fontSize="11" fontWeight="800" fill="#e11d48">
              1
            </text>
          </g>
        )}
        {carryHun && step >= 2 && (
          <g>
            <circle cx="135" cy="114" r="9" fill="#ffe4e6" stroke="#e11d48" strokeWidth="1.5" />
            <text x="135" y="118" textAnchor="middle" fontSize="11" fontWeight="800" fill="#e11d48">
              1
            </text>
          </g>
        )}
        <rect x="295" y="48" width="108" height="84" rx="10" fill="#fffbeb" stroke="#fcd34d" />
        <text x="349" y="72" textAnchor="middle" fontSize="12" fontWeight="800" fill="#b45309">
          竖式口诀
        </text>
        <text x="349" y="92" textAnchor="middle" fontSize="11.5" fill="#78350f">
          ① 数位对齐
        </text>
        <text x="349" y="109" textAnchor="middle" fontSize="11.5" fill="#78350f">
          ② 从个位算
        </text>
        <text x="349" y="125" textAnchor="middle" fontSize="11.5" fill="#e11d48" fontWeight="700">
          ③ 满十进 1
        </text>
      </svg>
    </div>
  );
}

function RulerSvg({ spec }: { spec: VisualDiagramSpec }) {
  const maxCm = Number(spec.max_cm ?? 5);
  const [hlMm, setHlMm] = useState(Number(spec.highlight_mm ?? 26));

  useEffect(() => {
    setHlMm(Number(spec.highlight_mm ?? 26));
  }, [spec.highlight_mm]);

  const x0 = 26;
  const mmW = 7.2;
  const hlX = x0 + hlMm * mmW;
  const cmPart = Math.floor(hlMm / 10);
  const mmPart = hlMm % 10;

  const ticks = Array.from({ length: maxCm * 10 + 1 }, (_, m) => {
    const x = x0 + m * mmW;
    const h = m % 10 === 0 ? 28 : m % 5 === 0 ? 20 : 12;
    return (
      <g key={m}>
        <line x1={x} y1={68} x2={x} y2={68 + h} stroke="#78350f" strokeWidth={m % 10 === 0 ? 2 : 1} />
        {m % 10 === 0 && (
          <text x={x} y={114} textAnchor="middle" fontSize="13" fontWeight="800" fill="#78350f">
            {`${m / 10}cm`}
          </text>
        )}
      </g>
    );
  });

  return (
    <div className="w-full space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/80 bg-white px-2.5 py-1.5 text-[11.5px] text-slate-700">
        <label className="flex items-center gap-2 font-semibold flex-1 min-w-[160px]">
          <span>✏️ 拖动拉长铅笔</span>
          <input
            type="range"
            min={5}
            max={maxCm * 10}
            value={hlMm}
            onChange={(e) => setHlMm(Number(e.target.value))}
            className="flex-1 accent-rose-500 cursor-pointer"
          />
        </label>
        <span className="font-mono font-bold text-rose-600">
          {cmPart} 厘米 {mmPart} 毫米 = {hlMm} 毫米
        </span>
      </div>

      <svg viewBox="0 0 415 152" className="w-full max-w-[430px] mx-auto h-auto">
        <rect x={x0} y={28} width={hlMm * mmW} height={24} rx={6} fill="#fb7185" />
        <polygon
          points={`${hlX.toFixed(1)},28 ${(hlX + 14).toFixed(1)},40 ${hlX.toFixed(1)},52`}
          fill="#fde68a"
          stroke="#d97706"
        />
        <text
          x={Math.max(x0 + 38, x0 + (hlMm * mmW) / 2)}
          y={44}
          textAnchor="middle"
          fontSize="11.5"
          fontWeight="800"
          fill="#fff"
        >
          {`${cmPart}cm ${mmPart}mm`}
        </text>
        <rect x="14" y="68" width="387" height="58" rx="8" fill="#fef3c7" stroke="#f59e0b" strokeWidth="2" />
        {ticks}
        <line x1={hlX} y1={54} x2={hlX} y2={128} stroke="#e11d48" strokeWidth="1.8" strokeDasharray="4 3" />
      </svg>
    </div>
  );
}

function ClockSvg({ spec }: { spec: VisualDiagramSpec }) {
  const cx = 105;
  const cy = 82;
  const r = 64;
  const startHour = Number(spec.start_hour ?? 8);
  const [startMin, setStartMin] = useState(Number(spec.start_min ?? 15));
  const [dur, setDur] = useState(Number(spec.duration_min ?? 25));

  useEffect(() => {
    setStartMin(Number(spec.start_min ?? 15));
    setDur(Number(spec.duration_min ?? 25));
  }, [spec.start_min, spec.duration_min]);

  const totalEndMin = startHour * 60 + startMin + dur;
  const endHour = Math.floor(totalEndMin / 60) % 24;
  const endMin = totalEndMin % 60;
  const crossedHour = startMin + dur >= 60;

  const a0 = ((startMin * 6 - 90) * Math.PI) / 180;
  const a1 = (((startMin + dur) * 6 - 90) * Math.PI) / 180;
  const hourAng = (((startHour % 12) * 30 + startMin * 0.5 - 90) * Math.PI) / 180;
  const sx0 = cx + 56 * Math.cos(a0);
  const sy0 = cy + 56 * Math.sin(a0);
  const sx1 = cx + 56 * Math.cos(a1);
  const sy1 = cy + 56 * Math.sin(a1);
  const largeArc = dur > 30 ? 1 : 0;

  const pad = (n: number) => String(n).padStart(2, "0");

  return (
    <div className="w-full space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/80 bg-white px-2.5 py-1.5 text-[11.5px] text-slate-700">
        <label className="flex items-center gap-1.5 font-semibold">
          <span>开始</span>
          <input
            type="range"
            min={0}
            max={55}
            step={5}
            value={startMin}
            onChange={(e) => setStartMin(Number(e.target.value))}
            className="w-16 accent-blue-600 cursor-pointer"
          />
          <span className="font-mono">{`${startHour}:${pad(startMin)}`}</span>
        </label>
        <label className="flex items-center gap-1.5 font-semibold">
          <span>经过</span>
          <input
            type="range"
            min={5}
            max={55}
            step={5}
            value={dur}
            onChange={(e) => setDur(Number(e.target.value))}
            className="w-16 accent-teal-600 cursor-pointer"
          />
          <span className="font-mono text-teal-700">{dur} 分</span>
        </label>
      </div>

      <svg viewBox="0 0 415 164" className="w-full max-w-[430px] mx-auto h-auto">
        <circle cx={cx} cy={cy} r={r} fill="#fff" stroke="#2563eb" strokeWidth="4" />
        <path
          d={`M ${cx} ${cy} L ${sx0.toFixed(1)} ${sy0.toFixed(1)} A 56 56 0 ${largeArc} 1 ${sx1.toFixed(1)} ${sy1.toFixed(1)} Z`}
          fill="rgba(45,212,191,0.35)"
        />
        {Array.from({ length: 12 }, (_, idx) => {
          const h = idx + 1;
          const ang = ((h * 30 - 90) * Math.PI) / 180;
          return (
            <text
              key={h}
              x={cx + 50 * Math.cos(ang)}
              y={cy + 50 * Math.sin(ang) + 4}
              textAnchor="middle"
              fontSize="11"
              fontWeight="700"
              fill="#334155"
            >
              {h}
            </text>
          );
        })}
        <line
          x1={cx}
          y1={cy}
          x2={cx + 34 * Math.cos(hourAng)}
          y2={cy + 34 * Math.sin(hourAng)}
          stroke="#0f172a"
          strokeWidth="4"
          strokeLinecap="round"
        />
        <line x1={cx} y1={cy} x2={sx0} y2={sy0} stroke="#2563eb" strokeWidth="3" strokeLinecap="round" />
        <line x1={cx} y1={cy} x2={sx1} y2={sy1} stroke="#0d9488" strokeWidth="2.5" strokeDasharray="4 3" />
        <circle cx={cx} cy={cy} r="4.5" fill="#e11d48" />
        <rect x="195" y="26" width="208" height="112" rx="12" fill="#f0fdfa" stroke="#5eead4" />
        <text x="209" y="52" fontSize="13" fontWeight="800" fill="#0f766e">
          {`⏰ ${startHour}:${pad(startMin)} → ${endHour}:${pad(endMin)}`}
        </text>
        <text x="209" y="76" fontSize="12" fill="#334155">
          {`绿色扇形 = 经过 ${dur} 分钟（${dur / 5} 大格）`}
        </text>
        <text x="209" y="102" fontSize="12" fontWeight="700" fill={crossedHour ? "#e11d48" : "#2563eb"}>
          {crossedHour ? "💡 满 60 分已向「时」进 1！" : "经过时间 = 结束 − 开始"}
        </text>
        <text x="209" y="124" fontSize="11" fill="#64748b">
          拨动上方滑块体验跨整点进位
        </text>
      </svg>
    </div>
  );
}

function GeometryRectSvg({ spec }: { spec: VisualDiagramSpec }) {
  const [L, setL] = useState(Number(spec.length ?? 6));
  const [W, setW] = useState(Number(spec.width ?? 4));
  const [showGrid, setShowGrid] = useState(Boolean(spec.show_grid || spec.kind === "area"));
  const u = String(spec.unit || "厘米");

  useEffect(() => {
    setL(Number(spec.length ?? 6));
    setW(Number(spec.width ?? 4));
    setShowGrid(Boolean(spec.show_grid || spec.kind === "area"));
  }, [spec.length, spec.width, spec.show_grid, spec.kind]);

  const maxDim = Math.max(L, W, 1);
  const scale = Math.min(28, 196 / maxDim, 98 / Math.max(W, 1));
  const rw = Math.max(48, L * scale);
  const rh = Math.max(36, W * scale);
  const rx = 185 - rw / 2;
  const ry = 84 - rh / 2;

  return (
    <div className="w-full space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/80 bg-white px-2.5 py-1.5 text-[11.5px] text-slate-700">
        <div className="flex items-center gap-2.5 font-semibold">
          <label className="flex items-center gap-1">
            长
            <input
              type="range"
              min={2}
              max={10}
              value={L}
              onChange={(e) => setL(Number(e.target.value))}
              className="w-14 accent-blue-600 cursor-pointer"
            />
            <span className="font-mono text-blue-700">{L}</span>
          </label>
          <label className="flex items-center gap-1">
            宽
            <input
              type="range"
              min={2}
              max={8}
              value={W}
              onChange={(e) => setW(Number(e.target.value))}
              className="w-14 accent-teal-600 cursor-pointer"
            />
            <span className="font-mono text-teal-700">{W}</span>
          </label>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setShowGrid(false)}
            className={`rounded-md border px-2 py-0.5 text-[11px] font-bold cursor-pointer ${
              !showGrid
                ? "border-blue-600 bg-blue-600 text-white"
                : "border-slate-200 bg-slate-50 text-slate-600"
            }`}
          >
            周长绕圈
          </button>
          <button
            type="button"
            onClick={() => setShowGrid(true)}
            className={`rounded-md border px-2 py-0.5 text-[11px] font-bold cursor-pointer ${
              showGrid
                ? "border-teal-600 bg-teal-600 text-white"
                : "border-slate-200 bg-slate-50 text-slate-600"
            }`}
          >
            面积方格
          </button>
        </div>
      </div>

      <svg viewBox="0 0 415 168" className="w-full max-w-[430px] mx-auto h-auto">
        <rect
          x={rx}
          y={ry}
          width={rw}
          height={rh}
          rx="4"
          fill={showGrid ? "#ccfbf1" : "#eff6ff"}
          fillOpacity={showGrid ? 0.55 : 1}
          stroke={showGrid ? "#0d9488" : "#2563eb"}
          strokeWidth={showGrid ? "2.5" : "4"}
        />
        {showGrid &&
          Array.from({ length: Math.max(0, L - 1) }, (_, idx) => {
            const i = idx + 1;
            return (
              <line
                key={`v-${i}`}
                x1={rx + (rw * i) / L}
                y1={ry}
                x2={rx + (rw * i) / L}
                y2={ry + rh}
                stroke="#14b8a6"
                strokeOpacity="0.6"
                strokeWidth="1"
              />
            );
          })}
        {showGrid &&
          Array.from({ length: Math.max(0, W - 1) }, (_, idx) => {
            const j = idx + 1;
            return (
              <line
                key={`h-${j}`}
                x1={rx}
                y1={ry + (rh * j) / W}
                x2={rx + rw}
                y2={ry + (rh * j) / W}
                stroke="#14b8a6"
                strokeOpacity="0.6"
                strokeWidth="1"
              />
            );
          })}
        <text x={rx + rw / 2} y={Math.max(18, ry - 9)} textAnchor="middle" fontSize="13.5" fontWeight="800" fill="#1d4ed8">
          {`长 = ${L} ${u}`}
        </text>
        <text x={rx + rw + 10} y={ry + rh / 2 + 4} fontSize="13.5" fontWeight="800" fill="#0d9488">
          {`宽 = ${W} ${u}`}
        </text>
        <text x="207" y="158" textAnchor="middle" fontSize="12.5" fontWeight="800" fill="#e11d48">
          {showGrid
            ? `面积(里面小方格) = ${L} × ${W} = ${L * W} 平方${u} ｜ 周长 = ${(L + W) * 2} ${u}`
            : `周长(外面边框一圈) = (${L} + ${W}) × 2 = ${(L + W) * 2} ${u} ｜ 面积 = ${L * W} 平方${u}`}
        </text>
      </svg>
    </div>
  );
}

function TapeModelSvg({ spec }: { spec: VisualDiagramSpec }) {
  const [mult, setMult] = useState(Math.max(2, Math.min(5, Number(spec.multiplier ?? 3))));
  const [baseVal, setBaseVal] = useState(Number(spec.base_val ?? 4));

  useEffect(() => {
    setMult(Math.max(2, Math.min(5, Number(spec.multiplier ?? 3))));
    setBaseVal(Number(spec.base_val ?? 4));
  }, [spec.multiplier, spec.base_val]);

  const segW = Math.min(68, Math.floor(270 / mult) - 4);

  return (
    <div className="w-full space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/80 bg-white px-2.5 py-1.5 text-[11.5px] text-slate-700">
        <label className="flex items-center gap-1.5 font-semibold">
          <span>1 份数量</span>
          <input
            type="range"
            min={2}
            max={12}
            value={baseVal}
            onChange={(e) => setBaseVal(Number(e.target.value))}
            className="w-16 accent-rose-500 cursor-pointer"
          />
          <span className="font-mono text-rose-600">{baseVal}</span>
        </label>
        <label className="flex items-center gap-1.5 font-semibold">
          <span>倍数</span>
          <input
            type="range"
            min={2}
            max={5}
            value={mult}
            onChange={(e) => setMult(Number(e.target.value))}
            className="w-16 accent-teal-600 cursor-pointer"
          />
          <span className="font-mono text-teal-700">{mult} 倍</span>
        </label>
      </div>

      <svg viewBox="0 0 415 152" className="w-full max-w-[430px] mx-auto h-auto">
        <text x="18" y="54" fontSize="13" fontWeight="700" fill="#334155">
          {String(spec.base_label || "1 份")}
        </text>
        <rect x="120" y="32" width={segW} height="34" rx="8" fill="#fb7185" stroke="#be123c" strokeWidth="1.5" />
        <text x={120 + segW / 2} y="54" textAnchor="middle" fontSize="13" fontWeight="800" fill="#fff">
          {baseVal}
        </text>
        <text x="18" y="108" fontSize="13" fontWeight="700" fill="#334155">
          {`${mult} 倍`}
        </text>
        {Array.from({ length: mult }, (_, i) => (
          <g key={i}>
            <rect
              x={120 + i * (segW + 4)}
              y="86"
              width={segW}
              height="34"
              rx="8"
              fill="#2dd4bf"
              stroke="#0f766e"
              strokeWidth="1.5"
            />
            <text x={120 + i * (segW + 4) + segW / 2} y="108" textAnchor="middle" fontSize="13" fontWeight="800" fill="#fff">
              {baseVal}
            </text>
          </g>
        ))}
        <text x="120" y="142" fontSize="12.5" fontWeight="800" fill="#1d4ed8">
          {`一共 ${mult} 份 = ${baseVal} × ${mult} = ${baseVal * mult}（合起来共 ${baseVal * (mult + 1)}）`}
        </text>
      </svg>
    </div>
  );
}

export function DefaultStepsSvg({ spec }: { spec: VisualDiagramSpec }) {
  const rawSteps = Array.isArray(spec.steps)
    ? (spec.steps as { icon?: string; label?: string; desc?: string }[])
    : [
        { icon: "👀", label: "① 圈条件", desc: "标出数字与单位" },
        { icon: "✏️", label: "② 巧列式", desc: "画图理清关系" },
        { icon: "✅", label: "③ 细验算", desc: "查约分单位答句" },
      ];
  const colors = ["#dbeafe", "#ccfbf1", "#fef3c7"];
  const borders = ["#3b82f6", "#14b8a6", "#f59e0b"];

  return (
    <svg viewBox="0 0 415 148" className="w-full max-w-[415px] h-auto">
      {rawSteps.slice(0, 3).map((st, idx) => {
        const x = 14 + idx * 136;
        return (
          <g key={idx}>
            <rect
              x={x}
              y="28"
              width="114"
              height="96"
              rx="14"
              fill={colors[idx % 3]}
              stroke={borders[idx % 3]}
              strokeWidth="2"
            />
            <text x={x + 57} y="58" textAnchor="middle" fontSize="22">
              {st.icon || "✨"}
            </text>
            <text x={x + 57} y="84" textAnchor="middle" fontSize="13" fontWeight="800" fill="#0f172a">
              {st.label || ""}
            </text>
            <text x={x + 57} y="106" textAnchor="middle" fontSize="11" fill="#475569">
              {st.desc || ""}
            </text>
            {idx < 2 && (
              <text x={x + 125} y="82" textAnchor="middle" fontSize="18" fontWeight="800" fill="#64748b">
                →
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

export const MATH_DIAGRAM_REGISTRY: Record<string, DiagramComponent> = {
  fraction_add: FractionPieBarSvg,
  fraction_pie: FractionPieBarSvg,
  place_value_add: PlaceValueAddSvg,
  ruler: RulerSvg,
  clock: ClockSvg,
  geometry_rect: GeometryRectSvg,
  area: GeometryRectSvg,
  tape_model: TapeModelSvg,
};
