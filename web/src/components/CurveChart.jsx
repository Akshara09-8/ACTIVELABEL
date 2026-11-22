// Learning curve: macro-F1 and accuracy against labelled clips, one point per round.
// Plain SVG (no chart library) so the dashboard stays fast on phones.
// Colours validated for the dark surface; accuracy is also dashed, so colour is never the only cue.
import { useEffect, useRef, useState } from "react";

export const SERIES = [
  { key: "macro_f1", name: "Macro-F1", color: "#6A86F2", dash: undefined },
  { key: "accuracy", name: "Accuracy", color: "#1FA678", dash: "6 4" },
];
const HEIGHT = 300;
const M = { top: 36, right: 112, bottom: 44, left: 40 };
const Y_TICKS = [0, 0.2, 0.4, 0.6, 0.8, 1];

function niceTicks(min, max, count = 5) {
  if (min === max) return [min];
  const step0 = (max - min) / count;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= step0);
  const ticks = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) ticks.push(Math.round(v));
  return ticks;
}

export default function CurveChart({ rows }) {
  const wrap = useRef(null);
  const [width, setWidth] = useState(640);
  const [hover, setHover] = useState(null);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.max(280, Math.floor(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const xs = rows.map((r) => r.n_labelled);
  const xMin = Math.min(...xs);
  const xMax = Math.max(...xs);
  const innerW = width - M.left - M.right;
  const innerH = HEIGHT - M.top - M.bottom;
  const x = (v) => M.left + (xMax === xMin ? innerW / 2 : ((v - xMin) / (xMax - xMin)) * innerW);
  const y = (v) => M.top + (1 - v) * innerH;

  const last = rows[rows.length - 1];
  const higher = last.macro_f1 >= last.accuracy ? "macro_f1" : "accuracy";

  function onMove(e) {
    const box = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * width;
    let best = 0;
    rows.forEach((r, i) => {
      if (Math.abs(x(r.n_labelled) - px) < Math.abs(x(rows[best].n_labelled) - px)) best = i;
    });
    setHover(best);
  }

  const h = hover == null ? null : rows[hover];
  return (
    <div ref={wrap} className="relative w-full" data-testid="curve-chart">
      <svg
        width={width}
        height={HEIGHT}
        viewBox={`0 0 ${width} ${HEIGHT}`}
        role="img"
        aria-label={`Learning curve over ${rows.length} rounds. Latest macro-F1 ${last.macro_f1.toFixed(2)}, accuracy ${last.accuracy.toFixed(2)}.`}
        className="block max-w-full"
      >
        {/* legend */}
        <g transform={`translate(${width - M.right - 170}, 10)`} fontSize="13" fill="#E7EBF3">
          {SERIES.map((s, i) => (
            <g key={s.key} transform={`translate(${i * 95}, 0)`}>
              <line x1="0" x2="18" y1="8" y2="8" stroke={s.color} strokeWidth="2" strokeDasharray={s.dash} />
              <text x="24" y="12">{s.name}</text>
            </g>
          ))}
        </g>
        {/* grid and axes */}
        {Y_TICKS.map((t) => (
          <g key={t}>
            <line x1={M.left} x2={width - M.right} y1={y(t)} y2={y(t)} stroke="#252E42" />
            <text x={M.left - 8} y={y(t) + 4} textAnchor="end" fontSize="12" fill="#A3AEC2">
              {t.toFixed(1)}
            </text>
          </g>
        ))}
        {niceTicks(xMin, xMax).map((t) => (
          <text key={t} x={x(t)} y={HEIGHT - M.bottom + 18} textAnchor="middle" fontSize="12" fill="#A3AEC2">
            {t}
          </text>
        ))}
        <text x={M.left + innerW / 2} y={HEIGHT - 6} textAnchor="middle" fontSize="12" fill="#A3AEC2">
          Clips labelled
        </text>
        {h && <line x1={x(h.n_labelled)} x2={x(h.n_labelled)} y1={M.top} y2={M.top + innerH} stroke="#A3AEC2" strokeDasharray="3 3" />}
        {/* lines, dots, end labels */}
        {SERIES.map((s) => (
          <g key={s.key}>
            <polyline
              fill="none"
              stroke={s.color}
              strokeWidth="2"
              strokeDasharray={s.dash}
              points={rows.map((r) => `${x(r.n_labelled)},${y(r[s.key])}`).join(" ")}
            />
            {rows.map((r, i) => (
              <circle
                key={r.round}
                className="dot"
                cx={x(r.n_labelled)}
                cy={y(r[s.key])}
                r={hover === i ? 6 : 4}
                fill={s.color}
                stroke="#181F2E"
                strokeWidth="2"
              />
            ))}
            <text
              x={x(last.n_labelled) + 10}
              y={y(last[s.key]) + (s.key === higher ? -8 : 16)}
              fontSize="12"
              fill="#E7EBF3"
            >
              {s.name} {last[s.key].toFixed(2)}
            </text>
          </g>
        ))}
        {/* hover target, bigger than the marks */}
        <rect
          x={M.left - 10}
          y={M.top}
          width={innerW + 20}
          height={innerH}
          fill="transparent"
          onPointerMove={onMove}
          onPointerLeave={() => setHover(null)}
        />
      </svg>
      {h && (
        <div
          className="pointer-events-none absolute rounded-[10px] border border-border bg-raised px-3 py-2 text-sm shadow-lg"
          style={{
            left: Math.min(x(h.n_labelled) + 12, width - 200),
            top: M.top,
          }}
        >
          <div className="mb-1 text-muted">
            Round {h.round} · {h.n_labelled} labelled
          </div>
          {SERIES.map((s) => (
            <div key={s.key} className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full" style={{ background: s.color }} aria-hidden="true" />
              <span>{s.name}</span>
              <span className="ml-auto pl-4 font-semibold tabular-nums">{h[s.key].toFixed(3)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
