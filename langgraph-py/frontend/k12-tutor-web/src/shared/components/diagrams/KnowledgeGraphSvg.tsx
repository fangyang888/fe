import type { GraphNeighbors } from "@/shared/api/types";

interface KnowledgeGraphSvgProps {
  centerTitle: string;
  neighbors?: GraphNeighbors;
  onSelectTopic: (topicKey: string) => void;
}

function shortText(s: string, maxLen: number): string {
  if (!s) return "";
  return s.length > maxLen ? `${s.slice(0, maxLen)}…` : s;
}

export function KnowledgeGraphSvg({
  centerTitle,
  neighbors,
  onSelectTopic,
}: KnowledgeGraphSvgProps) {
  const pre = (neighbors?.prereq || []).slice(0, 3);
  const con = (neighbors?.contrast || []).slice(0, 2);
  const ext = (neighbors?.extension || []).slice(0, 3);
  const cx = 210;
  const cy = 75;

  return (
    <svg viewBox="0 0 420 164" className="w-full max-w-[420px] h-auto">
      <defs>
        <linearGradient id="k12HubGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#4f46e5" />
          <stop offset="100%" stopColor="#0d9488" />
        </linearGradient>
        <marker
          id="k12ArrBlue"
          markerWidth="6"
          markerHeight="6"
          refX="5"
          refY="3"
          orient="auto"
        >
          <path d="M0,0 L6,3 L0,6 Z" fill="#3b82f6" />
        </marker>
        <marker
          id="k12ArrGreen"
          markerWidth="6"
          markerHeight="6"
          refX="5"
          refY="3"
          orient="auto"
        >
          <path d="M0,0 L6,3 L0,6 Z" fill="#10b981" />
        </marker>
      </defs>

      {/* Prerequisites (Left) */}
      {pre.map((p, idx) => {
        const py =
          pre.length === 1
            ? 75
            : pre.length === 2
              ? idx === 0
                ? 46
                : 104
              : 26 + idx * 48;
        return (
          <g key={`pre-${p.key}`}>
            <line
              x1="124"
              y1={py}
              x2="152"
              y2={cy}
              stroke="#3b82f6"
              strokeWidth="2"
              markerEnd="url(#k12ArrBlue)"
            />
            <g
              className="cursor-pointer transition-opacity hover:opacity-80"
              onClick={() => onSelectTopic(p.key)}
            >
              <rect
                x="8"
                y={py - 16}
                width="116"
                height="32"
                rx="9"
                fill="#eff6ff"
                stroke="#3b82f6"
                strokeWidth="1.6"
              />
              <text
                x="66"
                y={py + 4}
                textAnchor="middle"
                fontSize="11"
                fontWeight="700"
                fill="#1d4ed8"
              >
                {`🧱 ${shortText(p.title, 7)}`}
              </text>
            </g>
          </g>
        );
      })}

      {/* Extensions (Right) */}
      {ext.map((e, idx) => {
        const ey =
          ext.length === 1
            ? 75
            : ext.length === 2
              ? idx === 0
                ? 46
                : 104
              : 26 + idx * 48;
        return (
          <g key={`ext-${e.key}`}>
            <line
              x1="268"
              y1={cy}
              x2="296"
              y2={ey}
              stroke="#10b981"
              strokeWidth="2"
              markerEnd="url(#k12ArrGreen)"
            />
            <g
              className="cursor-pointer transition-opacity hover:opacity-80"
              onClick={() => onSelectTopic(e.key)}
            >
              <rect
                x="296"
                y={ey - 16}
                width="116"
                height="32"
                rx="9"
                fill="#ecfdf5"
                stroke="#10b981"
                strokeWidth="1.6"
              />
              <text
                x="354"
                y={ey + 4}
                textAnchor="middle"
                fontSize="11"
                fontWeight="700"
                fill="#047857"
              >
                {`🚀 ${shortText(e.title, 7)}`}
              </text>
            </g>
          </g>
        );
      })}

      {/* Contrasts (Bottom) */}
      {con.map((c, idx) => {
        const tx = con.length === 1 ? 210 : idx === 0 ? 142 : 278;
        return (
          <g key={`con-${c.key}`}>
            <line
              x1={cx}
              y1="98"
              x2={tx}
              y2="124"
              stroke="#f59e0b"
              strokeWidth="2"
              strokeDasharray="4 3"
            />
            <g
              className="cursor-pointer transition-opacity hover:opacity-80"
              onClick={() => onSelectTopic(c.key)}
            >
              <rect
                x={tx - 60}
                y="124"
                width="120"
                height="30"
                rx="9"
                fill="#fffbeb"
                stroke="#f59e0b"
                strokeWidth="1.6"
              />
              <text
                x={tx}
                y="143"
                textAnchor="middle"
                fontSize="11"
                fontWeight="700"
                fill="#b45309"
              >
                {`⚖️ ${shortText(c.title, 7)}`}
              </text>
            </g>
          </g>
        );
      })}

      {/* Center Hub */}
      <rect x="150" y="52" width="120" height="46" rx="12" fill="url(#k12HubGrad)" />
      <text
        x="210"
        y="72"
        textAnchor="middle"
        fontSize="11"
        fill="#e0e7ff"
        fontWeight="700"
      >
        ⭐ 当前核心
      </text>
      <text
        x="210"
        y="89"
        textAnchor="middle"
        fontSize="12.5"
        fill="#ffffff"
        fontWeight="800"
      >
        {shortText(centerTitle, 7)}
      </text>
    </svg>
  );
}
