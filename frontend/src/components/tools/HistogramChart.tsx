"use client";
/**
 * HistogramChart.tsx  -  one histogram drawn as an area chart (plain SVG).
 *
 * WHAT IT DOES:
 *   Draws how many pixels have each brightness 0-255, as a thin line with a
 *   light fill. Used by the Histogram tab: one large chart (brightness) and
 *   three small ones (red, green, blue), each its own chart with its own
 *   title, so two colours never have to be told apart by colour alone.
 *
 *   - Comb evidence: a short saffron tick under the axis at every gap or
 *     spike the backend found. Saffron is NetraAI's evidence colour.
 *   - Hover / keyboard: a crosshair snaps to the nearest brightness value
 *     and a tooltip shows its pixel count. The chart can be focused with
 *     Tab and stepped with the arrow keys (Shift = 10 at a time).
 *   - Height scale: the pure-black and pure-white ends (0-1, 254-255) are
 *     left OUT of the scale, so a blown-out sky does not flatten the rest of
 *     the curve. Such an end is drawn to the top edge; the tooltip still
 *     gives its real count.
 *
 * WHY "use client": the crosshair position is state that follows the pointer.
 */

import { useState, type KeyboardEvent, type PointerEvent } from "react";

interface HistogramChartProps {
  title: string;
  /** 256 pixel counts, brightness 0-255. */
  counts: number[];
  /** Line colour (fill is the same colour, faint). */
  colour: string;
  /** Brightness values to tick as comb evidence (gaps and spikes). */
  gaps?: number[];
  spikes?: number[];
  size?: "large" | "small";
}

const SAFFRON = "#ff9f1c";
const LINE = "#dde2ec";
const MUTED = "#5a6478";

export default function HistogramChart({ title, counts, colour, gaps = [], spikes = [], size = "large" }: HistogramChartProps) {
  const [active, setActive] = useState<number | null>(null);

  // ---- Geometry (viewBox units; the SVG scales to its column width) ----
  const large = size === "large";
  const width = large ? 680 : 230;
  const height = large ? 190 : 120;
  // Bottom room for the saffron comb ticks only; the axis numbers are HTML
  // below the SVG, so they keep their size when the chart is scaled down.
  const pad = { left: 8, right: 8, top: 10, bottom: 14 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const base = pad.top + plotH;

  const total = counts.reduce((sum, c) => sum + c, 0);
  const scale = Math.max(1, Math.max(...counts.slice(2, 254)) * 1.08);
  const x = (value: number) => pad.left + (value / 255) * plotW;
  const y = (count: number) => base - (Math.min(count, scale) / scale) * plotH;

  const points = counts.map((c, i) => `${x(i).toFixed(1)},${y(c).toFixed(1)}`).join(" L ");
  const area = `M ${x(0)},${base} L ${points} L ${x(255)},${base} Z`;
  const line = `M ${points}`;
  const gapSet = new Set(gaps);
  const spikeSet = new Set(spikes);
  const marks = [...gaps, ...spikes];

  // ---- Hover and keyboard ----
  const onPointerMove = (event: PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const fraction = ((event.clientX - box.left) / box.width) * width;
    const value = Math.round(((fraction - pad.left) / plotW) * 255);
    setActive(Math.min(255, Math.max(0, value)));
  };
  const onKeyDown = (event: KeyboardEvent<SVGSVGElement>) => {
    const stepBy = event.shiftKey ? 10 : 1;
    const current = active ?? 128;
    const next =
      event.key === "ArrowRight" ? current + stepBy
        : event.key === "ArrowLeft" ? current - stepBy
          : event.key === "Home" ? 0
            : event.key === "End" ? 255
              : null;
    if (next === null) return;
    event.preventDefault();
    setActive(Math.min(255, Math.max(0, next)));
  };

  const tooltip =
    active === null
      ? null
      : {
          left: (x(active) / width) * 100,
          count: counts[active] ?? 0,
          note: gapSet.has(active) ? "Gap: far fewer than its neighbours" : spikeSet.has(active) ? "Spike: far more than its neighbours" : null,
        };

  return (
    <figure className="min-w-0">
      {/* Small charts put the gap/spike counts on their own line (narrow column). */}
      <figcaption className={large ? "flex items-baseline justify-between gap-3" : "flex flex-col"}>
        <span className={`font-display font-bold text-ink ${large ? "text-base" : "text-sm"}`}>{title}</span>
        {marks.length > 0 && (
          <span className="text-xs text-muted">
            {gaps.length > 0 && `${gaps.length} gap${gaps.length === 1 ? "" : "s"}`}
            {gaps.length > 0 && spikes.length > 0 && " · "}
            {spikes.length > 0 && `${spikes.length} spike${spikes.length === 1 ? "" : "s"}`}
          </span>
        )}
      </figcaption>

      <div className="relative mt-2">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="block w-full cursor-crosshair rounded-sm outline-offset-2"
          role="img"
          tabIndex={0}
          aria-label={`${title} histogram: pixel count for each brightness from 0 (black) to 255 (white)${
            marks.length ? `, with ${gaps.length} gaps and ${spikes.length} spikes marked` : ""
          }. Use the arrow keys to read values.`}
          onPointerMove={onPointerMove}
          onPointerLeave={() => setActive(null)}
          onKeyDown={onKeyDown}
          onFocus={() => setActive((v) => v ?? 128)}
          onBlur={() => setActive(null)}
        >
          {/* The curve: a faint fill and a 2px line. */}
          <path d={area} fill={colour} fillOpacity={0.14} />
          <path d={line} fill="none" stroke={colour} strokeWidth={2} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />

          {/* Baseline (hairline). */}
          <line x1={pad.left} x2={width - pad.right} y1={base} y2={base} stroke={LINE} strokeWidth={1} vectorEffect="non-scaling-stroke" />

          {/* Comb evidence: saffron ticks just under the axis. */}
          {marks.map((v) => (
            <line key={v} x1={x(v)} x2={x(v)} y1={base + 3} y2={base + 11} stroke={SAFFRON} strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
          ))}

          {/* Crosshair. */}
          {tooltip && active !== null && (
            <>
              <line x1={x(active)} x2={x(active)} y1={pad.top} y2={base} stroke={MUTED} strokeWidth={1} vectorEffect="non-scaling-stroke" />
              <circle cx={x(active)} cy={y(tooltip.count)} r={4} fill={colour} stroke="#ffffff" strokeWidth={2} />
            </>
          )}
        </svg>

        {/* Axis numbers, in HTML so they never shrink with the chart. */}
        <div aria-hidden className="relative h-4 text-[11px] text-muted" style={{ fontVariantNumeric: "tabular-nums" }}>
          {[0, 64, 128, 192, 255].map((v) => (
            <span
              key={v}
              className="absolute top-0"
              style={{
                left: `${(x(v) / width) * 100}%`,
                transform: v === 0 ? "none" : v === 255 ? "translateX(-100%)" : "translateX(-50%)",
              }}
            >
              {v}
            </span>
          ))}
        </div>

        {tooltip && active !== null && (
          <div
            // Large chart: beside the crosshair, inside the plot (room enough).
            // Small charts are about as narrow as the tooltip, so it sits ABOVE
            // the chart, pinned to its left or right edge, and never spills
            // out of its column.
            className="pointer-events-none absolute top-0 z-10 w-max max-w-[14rem] rounded-sm border border-line bg-surface px-3 py-2 text-xs shadow-sm"
            style={
              large
                ? {
                    left: `${tooltip.left}%`,
                    transform: tooltip.left > 60 ? "translateX(calc(-100% - 10px))" : "translateX(10px)",
                  }
                : tooltip.left < 50
                  ? { left: 0, transform: "translateY(calc(-100% - 8px))" }
                  : { right: 0, transform: "translateY(calc(-100% - 8px))" }
            }
          >
            <p className="text-sm font-semibold text-ink">{tooltip.count.toLocaleString()} pixels</p>
            <p className="text-muted">
              Brightness {active}
              {total > 0 && ` · ${((tooltip.count / total) * 100).toFixed(2)}%`}
            </p>
            {tooltip.note && <p className="mt-1 font-semibold text-warn">{tooltip.note}</p>}
          </div>
        )}
      </div>
    </figure>
  );
}
