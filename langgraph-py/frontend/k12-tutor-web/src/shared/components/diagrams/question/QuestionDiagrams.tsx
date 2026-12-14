import type { VisualDiagramSpec } from "@/shared/api/types";
import type { DiagramComponent } from "../math/MathDiagrams";

function QFractionPartSvg({ spec }: { spec: VisualDiagramSpec }) {
  const den = Math.max(2, Math.min(12, Number(spec.denominator ?? 4)));
  const filled = Math.max(1, Math.min(den - 1, Number(spec.filled ?? 1)));
  const shape = String(spec.shape || "mooncake");

  if (shape === "ribbon") {
    const w = 224;
    const segW = w / den;
    return (
      <svg viewBox="0 0 256 116" className="w-full max-w-[256px] h-auto">
        <text x="128" y="24" textAnchor="middle" fontSize="12" fontWeight="800" fill="#1e3a8a">
          {`✂️ 平均剪成 ${den} 等段`}
        </text>
        {Array.from({ length: den }, (_, i) => (
          <rect
            key={i}
            x={16 + i * segW}
            y="44"
            width={Math.max(2, segW - 2)}
            height="32"
            rx="4"
            fill={i < filled ? "#fb7185" : "#fef3c7"}
            stroke="#f59e0b"
            strokeWidth="1.4"
          />
        ))}
        <text
          x={16 + (filled * segW) / 2}
          y="65"
          textAnchor="middle"
          fontSize="13"
          fontWeight="900"
          fill="#fff"
        >
          ?
        </text>
        <text x="128" y="100" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="#be123c">
          {`涂色 ${filled} 段占整根彩带的 ( ? )`}
        </text>
      </svg>
    );
  }

  if (shape === "chocolate") {
    const w = 216;
    const segW = w / den;
    return (
      <svg viewBox="0 0 256 116" className="w-full max-w-[256px] h-auto">
        <text x="128" y="24" textAnchor="middle" fontSize="12" fontWeight="800" fill="#78350f">
          {`🍫 巧克力平均分成 ${den} 小块`}
        </text>
        {Array.from({ length: den }, (_, i) => (
          <rect
            key={i}
            x={20 + i * segW}
            y="42"
            width={Math.max(2, segW - 3)}
            height="38"
            rx="4"
            fill={i < filled ? "#d97706" : "#78350f"}
            stroke="#fef3c7"
            strokeWidth="1.5"
          />
        ))}
        <text x="128" y="102" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="#b45309">
          {`浅色 ${filled} 块 = 整块的 ( ? )`}
        </text>
      </svg>
    );
  }

  const cx = 76;
  const cy = 62;
  const r = 46;
  return (
    <svg viewBox="0 0 256 122" className="w-full max-w-[256px] h-auto">
      <circle
        cx={cx}
        cy={cy}
        r={r + 4}
        fill="#fef3c7"
        stroke="#f59e0b"
        strokeWidth="2"
        strokeDasharray="4 3"
      />
      {Array.from({ length: den }, (_, i) => {
        const a0 = ((-90 + (360 * i) / den) * Math.PI) / 180;
        const a1 = ((-90 + (360 * (i + 1)) / den) * Math.PI) / 180;
        const x0 = cx + r * Math.cos(a0);
        const y0 = cy + r * Math.sin(a0);
        const x1 = cx + r * Math.cos(a1);
        const y1 = cy + r * Math.sin(a1);
        const large = 360 / den > 180 ? 1 : 0;
        return (
          <path
            key={i}
            d={`M ${cx} ${cy} L ${x0.toFixed(1)} ${y0.toFixed(1)} A ${r} ${r} 0 ${large} 1 ${x1.toFixed(1)} ${y1.toFixed(1)} Z`}
            fill={i < filled ? "#fb923c" : "#fde68a"}
            stroke="#ffffff"
            strokeWidth="2.5"
          />
        );
      })}
      <text x="142" y="42" fontSize="12.5" fontWeight="800" fill="#92400e">
        {`🥮 平均分成 ${den} 份`}
      </text>
      <rect
        x="142"
        y="54"
        width="96"
        height="44"
        rx="10"
        fill="#fff7ed"
        stroke="#fb923c"
        strokeWidth="1.5"
      />
      <text x="190" y="73" textAnchor="middle" fontSize="11.5" fill="#9a3412">
        {`高亮 ${filled} 份占`}
      </text>
      <text x="190" y="91" textAnchor="middle" fontSize="14" fontWeight="900" fill="#ea580c">
        几分之几 ( ? )
      </text>
    </svg>
  );
}

function QFractionAddSvg({ spec }: { spec: VisualDiagramSpec }) {
  const den = Math.max(2, Math.min(12, Number(spec.denominator ?? 8)));
  const a = Number(spec.part_a ?? 1);
  const b = Number(spec.part_b ?? 3);
  const barW = 224;
  const segW = barW / den;
  const c1 = spec.theme === "garden" ? "#34d399" : "#fb7185";
  const c2 = spec.theme === "garden" ? "#38bdf8" : "#2dd4bf";
  const icon =
    spec.theme === "book"
      ? "📖 绘本进度条"
      : spec.theme === "garden"
        ? "🥬 菜地浇水图"
        : "🧩 分数条示意图";
  const sumW = (a + b) * segW;

  return (
    <svg viewBox="0 0 256 118" className="w-full max-w-[256px] h-auto">
      <text x="16" y="24" fontSize="12" fontWeight="800" fill="#1e3a8a">
        {`${icon}（共 ${den} 格）`}
      </text>
      <circle cx="152" cy="20" r="5" fill={c1} />
      <text x="160" y="24" fontSize="11.5" fontWeight="700" fill="#334155">
        {String(spec.label_a || `${a}/${den}`)}
      </text>
      <circle cx="204" cy="20" r="5" fill={c2} />
      <text x="212" y="24" fontSize="11.5" fontWeight="700" fill="#334155">
        {String(spec.label_b || `${b}/${den}`)}
      </text>
      {Array.from({ length: den }, (_, i) => (
        <rect
          key={i}
          x={16 + i * segW}
          y="44"
          width={Math.max(2, segW - 2)}
          height="32"
          rx="4"
          fill={i < a ? c1 : i < a + b ? c2 : "#e2e8f0"}
        />
      ))}
      <path
        d={`M 16 84 L 16 91 L ${(16 + sumW - 2).toFixed(1)} 91 L ${(16 + sumW - 2).toFixed(1)} 84`}
        fill="none"
        stroke="#2563eb"
        strokeWidth="2"
      />
      <text
        x={16 + sumW / 2}
        y="108"
        textAnchor="middle"
        fontSize="12.5"
        fontWeight="900"
        fill="#2563eb"
      >
        合起来 = ?
      </text>
    </svg>
  );
}

function QRectSvg({ spec }: { spec: VisualDiagramSpec }) {
  const L = String(spec.length ?? "6");
  const W = String(spec.width ?? "4");
  const u = String(spec.unit || "厘米");
  const isArea = spec.ask === "area";
  const askText = isArea ? `面积 = ? 平方${u}` : `绕一圈周长 = ? ${u}`;

  return (
    <svg viewBox="0 0 256 124" className="w-full max-w-[256px] h-auto">
      <rect
        x="44"
        y="30"
        width="136"
        height="62"
        rx="4"
        fill="#dbeafe"
        stroke="#2563eb"
        strokeWidth="3"
        strokeDasharray={isArea ? undefined : "6 3"}
      />
      <text x="112" y="22" textAnchor="middle" fontSize="12.5" fontWeight="800" fill="#1d4ed8">
        {`长 = ${L} ${u}`}
      </text>
      <text x="190" y="65" fontSize="12.5" fontWeight="800" fill="#0d9488">
        {`宽 ${W}${u}`}
      </text>
      <text x="112" y="66" textAnchor="middle" fontSize="13" fontWeight="900" fill="#e11d48">
        {askText}
      </text>
      <text x="112" y="112" textAnchor="middle" fontSize="11" fill="#64748b">
        提示：长方形有 2 条长 + 2 条宽
      </text>
    </svg>
  );
}

function QSquareSvg({ spec }: { spec: VisualDiagramSpec }) {
  const S = String(spec.side ?? "15");
  const u = String(spec.unit || "厘米");
  const decorative = Boolean(spec.decorative);
  const label = decorative
    ? "🎀 四周花边 = ?"
    : spec.ask === "area"
      ? "面积 = ?"
      : "周长 = ?";

  return (
    <svg viewBox="0 0 256 120" className="w-full max-w-[256px] h-auto">
      {decorative && (
        <rect
          x="64"
          y="16"
          width="84"
          height="84"
          rx="10"
          fill="none"
          stroke="#f43f5e"
          strokeWidth="3"
          strokeDasharray="5 4"
        />
      )}
      <rect
        x="70"
        y="22"
        width="72"
        height="72"
        rx="6"
        fill="#fef3c7"
        stroke="#d97706"
        strokeWidth="2.5"
      />
      <text x="106" y="62" textAnchor="middle" fontSize="12" fontWeight="800" fill="#b45309">
        正方形
      </text>
      <text x="164" y="52" fontSize="12.5" fontWeight="800" fill="#0f766e">
        {`边长 = ${S} ${u}`}
      </text>
      <text x="164" y="76" fontSize="12.5" fontWeight="900" fill="#e11d48">
        {label}
      </text>
      <text x="106" y="112" textAnchor="middle" fontSize="11" fill="#64748b">
        4 条边一样长
      </text>
    </svg>
  );
}

function QCircleSvg({ spec }: { spec: VisualDiagramSpec }) {
  const val = String(spec.value ?? "2");
  const u = String(spec.unit || "厘米");
  const mt = String(spec.measure_type || "半径");

  return (
    <svg viewBox="0 0 256 120" className="w-full max-w-[256px] h-auto">
      <circle cx="88" cy="60" r="44" fill="#eff6ff" stroke="#2563eb" strokeWidth="3" />
      <circle cx="88" cy="60" r="3.5" fill="#e11d48" />
      <line
        x1="88"
        y1="60"
        x2="132"
        y2="60"
        stroke="#e11d48"
        strokeWidth="2.5"
        strokeDasharray="4 2"
      />
      <text x="148" y="54" fontSize="12.5" fontWeight="800" fill="#1d4ed8">
        {`${mt} = ${val}${u}`}
      </text>
      <text x="148" y="78" fontSize="12.5" fontWeight="900" fill="#e11d48">
        求结果 = ?
      </text>
    </svg>
  );
}

function QTimelineSvg({ spec }: { spec: VisualDiagramSpec }) {
  const a = Number(spec.seg_a ?? 40);
  const b = Number(spec.seg_b ?? 25);

  return (
    <svg viewBox="0 0 256 112" className="w-full max-w-[256px] h-auto">
      <text x="16" y="24" fontSize="12" fontWeight="800" fill="#0f766e">
        ⏰ 时间线段示意图
      </text>
      <rect x="16" y="38" width="124" height="30" rx="7" fill="#60a5fa" />
      <text x="78" y="57" textAnchor="middle" fontSize="12" fontWeight="800" fill="#fff">
        {`${a} 分钟`}
      </text>
      <rect x="144" y="38" width="94" height="30" rx="7" fill="#2dd4bf" />
      <text x="191" y="57" textAnchor="middle" fontSize="12" fontWeight="800" fill="#fff">
        {`${b} 分钟`}
      </text>
      <path d="M 16 76 L 16 84 L 238 84 L 238 76" fill="none" stroke="#e11d48" strokeWidth="2" />
      <text x="128" y="102" textAnchor="middle" fontSize="12.5" fontWeight="900" fill="#e11d48">
        合起来一共 = ? 分钟
      </text>
    </svg>
  );
}

function QNumberBondSvg({ spec }: { spec: VisualDiagramSpec }) {
  return (
    <svg viewBox="0 0 256 112" className="w-full max-w-[256px] h-auto">
      <circle cx="52" cy="56" r="26" fill="#dbeafe" stroke="#2563eb" strokeWidth="2.5" />
      <text x="52" y="61" textAnchor="middle" fontSize="16" fontWeight="800" fill="#1e3a8a">
        {String(spec.a ?? "")}
      </text>
      <text x="98" y="62" textAnchor="middle" fontSize="20" fontWeight="900" fill="#e11d48">
        {String(spec.op ?? "+")}
      </text>
      <circle cx="144" cy="56" r="26" fill="#ccfbf1" stroke="#0d9488" strokeWidth="2.5" />
      <text x="144" y="61" textAnchor="middle" fontSize="16" fontWeight="800" fill="#0f766e">
        {String(spec.b ?? "")}
      </text>
      <text x="188" y="62" textAnchor="middle" fontSize="18" fontWeight="900" fill="#475569">
        =
      </text>
      <circle
        cx="222"
        cy="56"
        r="24"
        fill="#fef3c7"
        stroke="#f59e0b"
        strokeWidth="2.5"
        strokeDasharray="4 3"
      />
      <text x="222" y="62" textAnchor="middle" fontSize="18" fontWeight="900" fill="#d97706">
        ?
      </text>
    </svg>
  );
}

function QGroupModelSvg({ spec }: { spec: VisualDiagramSpec }) {
  return (
    <svg viewBox="0 0 256 112" className="w-full max-w-[256px] h-auto">
      <rect x="20" y="24" width="216" height="64" rx="14" fill="#fffbeb" stroke="#f59e0b" strokeWidth="2" />
      <text x="128" y="54" textAnchor="middle" fontSize="18" fontWeight="900" fill="#b45309">
        {`${String(spec.a ?? "")} ${String(spec.op ?? "×")} ${String(spec.b ?? "")} = ?`}
      </text>
      <text x="128" y="76" textAnchor="middle" fontSize="11.5" fill="#78350f">
        仔细列式，算完记得倒推验算哦！
      </text>
    </svg>
  );
}

function QThinkingBadgeSvg({ spec }: { spec: VisualDiagramSpec }) {
  return (
    <svg viewBox="0 0 256 110" className="w-full max-w-[256px] h-auto">
      <rect x="16" y="16" width="224" height="78" rx="14" fill="#f5f3ff" stroke="#8b5cf6" strokeWidth="2" />
      <text x="128" y="48" textAnchor="middle" fontSize="24">
        💡
      </text>
      <text x="128" y="76" textAnchor="middle" fontSize="12.5" fontWeight="800" fill="#5b21b6">
        {String(spec.label || "动脑说理挑战")}
      </text>
    </svg>
  );
}

export const QUESTION_DIAGRAM_REGISTRY: Record<string, DiagramComponent> = {
  q_fraction_part: QFractionPartSvg,
  q_fraction_add: QFractionAddSvg,
  q_rect: QRectSvg,
  q_square: QSquareSvg,
  q_circle: QCircleSvg,
  q_timeline: QTimelineSvg,
  q_number_bond: QNumberBondSvg,
  q_group_model: QGroupModelSvg,
  q_thinking_badge: QThinkingBadgeSvg,
};
