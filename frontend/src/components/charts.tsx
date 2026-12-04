"use client";

import { useId, useState } from "react";
import { cn } from "@/lib/utils";

/**
 * Graphiques SVG légers (aucune librairie) : une seule série, une seule teinte (bleu signal),
 * barres fines à extrémités arrondies, ligne 2px, marqueurs 8px, grille discrète,
 * infobulle au survol / focus clavier, et tableau de données accessible.
 */

export interface Point {
  key: string;
  label: string; // libellé court (axe)
  fullLabel?: string; // libellé complet (infobulle, tableau)
  value: number | null;
}

const W = 640;
const H = 220;
const PAD = { top: 16, right: 12, bottom: 28, left: 36 };

function Tooltip({ x, y, title, value }: { x: number; y: number; title: string; value: string }) {
  // x, y en % du conteneur
  return (
    <div
      className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border border-line bg-card px-2.5 py-1.5 text-xs shadow-[0_8px_24px_-12px_rgba(11,29,58,0.35)]"
      style={{ left: `${x}%`, top: `calc(${y}% - 10px)` }}
    >
      <p className="font-semibold text-ink">{title}</p>
      <p className="tabular text-muted-foreground">{value}</p>
    </div>
  );
}

function yTicks(max: number): number[] {
  if (max <= 4) return Array.from({ length: max + 1 }, (_, i) => i);
  const step = Math.ceil(max / 4);
  return [0, step, step * 2, step * 3, step * 4];
}

export function ColumnChart({
  data,
  formatValue,
  title,
  maxValue,
}: {
  data: Point[];
  formatValue: (v: number | null) => string;
  title: string;
  maxValue?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const values = data.map((d) => d.value ?? 0);
  const rawMax = maxValue ?? Math.max(1, ...values);
  const ticks = maxValue ? [0, maxValue / 4, maxValue / 2, (3 * maxValue) / 4, maxValue] : yTicks(Math.ceil(rawMax));
  const max = ticks[ticks.length - 1] ?? 1;
  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const slot = innerW / Math.max(1, data.length);
  const barW = Math.min(28, Math.max(6, slot * 0.55));
  const y = (v: number) => PAD.top + innerH - (v / max) * innerH;
  const labelEvery = Math.ceil(data.length / 8);

  const active = hover != null ? data[hover] : undefined;

  return (
    <figure className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={title}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} stroke="#e3e8f0" strokeWidth={1} />
            <text x={PAD.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="fill-[#52607a] text-[11px] tabular">
              {Number.isInteger(t) ? t : t.toFixed(0)}
            </text>
          </g>
        ))}
        {data.map((d, i) => {
          const cx = PAD.left + slot * i + slot / 2;
          const v = d.value ?? 0;
          const top = y(v);
          const h = Math.max(0, PAD.top + innerH - top);
          return (
            <g
              key={d.key}
              tabIndex={0}
              role="img"
              aria-label={`${d.fullLabel ?? d.label} : ${formatValue(d.value)}`}
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
              className="outline-none"
            >
              {/* zone de survol plus large que la barre */}
              <rect x={cx - slot / 2} y={PAD.top} width={slot} height={innerH} fill="transparent" />
              {h > 0 ? (
                <path
                  d={`M${cx - barW / 2},${PAD.top + innerH} V${top + Math.min(4, h)} q0,-${Math.min(4, h)} ${Math.min(4, barW / 2)},-${Math.min(4, h)} H${cx + barW / 2 - Math.min(4, barW / 2)} q${Math.min(4, barW / 2)},0 ${Math.min(4, barW / 2)},${Math.min(4, h)} V${PAD.top + innerH} Z`}
                  className={cn("transition-[fill]", hover === i ? "fill-[#2448c4]" : "fill-[#2f5bea]")}
                />
              ) : null}
              {i % labelEvery === 0 ? (
                <text x={cx} y={H - 8} textAnchor="middle" className="fill-[#52607a] text-[11px]">
                  {d.label}
                </text>
              ) : null}
            </g>
          );
        })}
        <line x1={PAD.left} x2={W - PAD.right} y1={PAD.top + innerH} y2={PAD.top + innerH} stroke="#c3cddd" strokeWidth={1} />
      </svg>
      {active && hover != null ? (
        <Tooltip
          x={((PAD.left + slot * hover + slot / 2) / W) * 100}
          y={(y(active.value ?? 0) / H) * 100}
          title={active.fullLabel ?? active.label}
          value={formatValue(active.value)}
        />
      ) : null}
    </figure>
  );
}

export function LineChart({
  data,
  formatValue,
  title,
  maxValue = 100,
}: {
  data: Point[];
  formatValue: (v: number | null) => string;
  title: string;
  maxValue?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const clipId = useId();
  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const ticks = [0, maxValue / 4, maxValue / 2, (3 * maxValue) / 4, maxValue];
  const x = (i: number) => PAD.left + (data.length <= 1 ? innerW / 2 : (i / (data.length - 1)) * innerW);
  const y = (v: number) => PAD.top + innerH - (v / maxValue) * innerH;
  const pts = data.map((d, i) => (d.value == null ? null : ([x(i), y(d.value)] as const)));
  const path = pts.reduce((acc, p, i) => {
    if (!p) return acc;
    const prev = i > 0 ? pts[i - 1] : null;
    return `${acc}${prev ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)} `;
  }, "");
  const labelEvery = Math.ceil(data.length / 8);
  const active = hover != null ? data[hover] : undefined;

  return (
    <figure className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={title}>
        <defs>
          <clipPath id={clipId}>
            <rect x={PAD.left - 6} y={PAD.top - 6} width={innerW + 12} height={innerH + 12} />
          </clipPath>
        </defs>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} stroke="#e3e8f0" strokeWidth={1} />
            <text x={PAD.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="fill-[#52607a] text-[11px] tabular">
              {t}
            </text>
          </g>
        ))}
        {hover != null && pts[hover] ? (
          <line x1={pts[hover]![0]} x2={pts[hover]![0]} y1={PAD.top} y2={PAD.top + innerH} stroke="#c3cddd" strokeWidth={1} />
        ) : null}
        <path d={path} fill="none" stroke="#2f5bea" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" clipPath={`url(#${clipId})`} />
        {data.map((d, i) => {
          const p = pts[i];
          return (
            <g
              key={d.key}
              tabIndex={p ? 0 : -1}
              role="img"
              aria-label={`${d.fullLabel ?? d.label} : ${formatValue(d.value)}`}
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
              className="outline-none"
            >
              <rect
                x={x(i) - innerW / Math.max(2, data.length) / 2}
                y={PAD.top}
                width={innerW / Math.max(2, data.length)}
                height={innerH}
                fill="transparent"
              />
              {p ? <circle cx={p[0]} cy={p[1]} r={hover === i ? 5.5 : 4} fill="#2f5bea" stroke="#fff" strokeWidth={2} /> : null}
              {i % labelEvery === 0 ? (
                <text x={x(i)} y={H - 8} textAnchor="middle" className="fill-[#52607a] text-[11px]">
                  {d.label}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
      {active && hover != null && pts[hover] ? (
        <Tooltip x={(pts[hover]![0] / W) * 100} y={(pts[hover]![1] / H) * 100} title={active.fullLabel ?? active.label} value={formatValue(active.value)} />
      ) : null}
    </figure>
  );
}

/** Tableau de données repliable : alternative textuelle à chaque graphique. */
export function DataTable({
  caption,
  columns,
  rows,
}: {
  caption: string;
  columns: [string, string];
  rows: Array<[string, string]>;
}) {
  return (
    <details className="mt-3 text-sm">
      <summary className="cursor-pointer rounded font-semibold text-signal hover:underline">Voir les données en tableau</summary>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full min-w-[16rem] border-collapse text-left">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr className="border-b border-line text-muted-foreground">
              <th scope="col" className="py-1.5 pr-4 font-semibold">{columns[0]}</th>
              <th scope="col" className="py-1.5 font-semibold">{columns[1]}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([a, b]) => (
              <tr key={a} className="border-b border-line/70">
                <td className="py-1.5 pr-4">{a}</td>
                <td className="tabular py-1.5">{b}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
