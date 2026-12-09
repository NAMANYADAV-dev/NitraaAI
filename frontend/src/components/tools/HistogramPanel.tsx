/**
 * HistogramPanel.tsx  -  the Histogram tab (Phase 3): the photo's brightness
 * spread, and signs that brightness or contrast was adjusted afterwards.
 *
 * WHAT IT DOES:
 *   Unlike the other tabs, the evidence here is a CHART, not a picture, so
 *   the image area above just shows the photo. This panel gives:
 *     1. The answer in one box: comb found (edited), smooth, "JPEG hides
 *        this sign", or "not a photo".
 *     2. The charts: brightness large, then red / green / blue small (each
 *        its own chart, so colours are never told apart by colour alone),
 *        with saffron ticks at the gaps and spikes.
 *     3. The numbers: comb share per colour, clipped shadows / highlights.
 *     4. "Show the numbers": all 256 counts in a table (every value is
 *        readable without hovering).
 *     5. How to read it, honestly (JPEG hides the comb; resizing too).
 */

import type { AnalysisResult, ChannelComb } from "@/types/api";

import HistogramChart from "./HistogramChart";
import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

const INTRO =
  "A histogram counts how many pixels have each brightness, from black (0) to white (255). A camera gives a smooth curve. Changing brightness or contrast on the finished picture leaves a “comb” of regular gaps or spikes.";

// Series colours: each colour channel drawn in its own hue, brightness in ink.
const COLOURS = { luminance: "#0e1630", red: "#d2485a", green: "#3c9a5f", blue: "#3a6fd8" } as const;

function percent(share: number | null): string {
  if (share === null) return "n/a";
  return share > 0 && share < 0.001 ? "<0.1%" : `${(share * 100).toFixed(1)}%`;
}

export default function HistogramPanel({ result }: { result: AnalysisResult }) {
  const hist = result.histogram;

  if (!hist?.applicable) {
    return (
      <ToolPanel title="Histogram" intro={INTRO}>
        <NotApplicable reason="The image is too small or could not be read for the histogram." />
      </ToolPanel>
    );
  }

  const channel = (name: ChannelComb["channel"]) => hist.channels.find((c) => c.channel === name);
  const adjusted = hist.findings.find((f) => f.severity !== "info");
  const note = hist.findings.find((f) => f.severity === "info" && f.title !== "Part of the photo is clipped");

  const answer = adjusted
    ? { tone: "border-line bg-paper", colour: "text-ink", title: adjusted.title, text: adjusted.detail }
    : note?.title === "Histogram is smooth"
      ? { tone: "border-ok/40 bg-ok/5", colour: "text-ok", title: note.title, text: note.detail }
      : { tone: "border-line bg-paper", colour: "text-ink", title: note?.title ?? "No result", text: note?.detail ?? "" };

  return (
    <ToolPanel title="Histogram" intro={INTRO}>
      {/* ---- 1. The answer ---- */}
      <div className={`rounded-md border px-5 py-4 ${answer.tone}`}>
        <p className={`font-display text-lg font-bold ${answer.colour}`}>
          {answer.title}
          {adjusted && <span className="ml-2 align-middle text-xs font-semibold uppercase text-muted">low</span>}
        </p>
        <p className="mt-1 text-sm leading-relaxed text-ink">{answer.text}</p>
      </div>

      {/* ---- 2. The charts ---- */}
      <div className="mt-6">
        <HistogramChart title="Brightness" counts={hist.luminance} colour={COLOURS.luminance} />
      </div>
      <div className="mt-6 grid grid-cols-3 gap-6">
        {(["red", "green", "blue"] as const).map((name) => {
          const comb = channel(name);
          return (
            <HistogramChart
              key={name}
              size="small"
              title={name[0].toUpperCase() + name.slice(1)}
              counts={hist[name]}
              colour={COLOURS[name]}
              // Ticks only when a comb was found: a few stray values on their
              // own are not evidence and would only confuse.
              gaps={hist.combed ? comb?.gaps : undefined}
              spikes={hist.combed ? comb?.spikes : undefined}
            />
          );
        })}
      </div>
      {hist.combed && (
        <p className="mt-3 flex items-center gap-2 text-xs text-muted">
          <span aria-hidden className="inline-block h-2.5 w-0.5 bg-tag" />
          Saffron ticks under a chart mark its gaps and spikes. Hover a chart, or focus it and use the arrow keys, to
          read any value.
        </p>
      )}

      {/* ---- 3. The numbers ---- */}
      <dl className="mt-6 grid grid-cols-5 gap-x-6">
        {hist.photo_like && hist.comb_visible ? (
          (["red", "green", "blue"] as const).map((name) => (
            <Stat
              key={name}
              label={`${name[0].toUpperCase() + name.slice(1)} comb`}
              value={channel(name) ? `${(channel(name)!.comb_share * 100).toFixed(1)}%` : "n/a"}
            />
          ))
        ) : (
          <Stat
            label="Comb check"
            value={hist.photo_like === false ? "Not a photo" : "Hidden by JPEG"}
          />
        )}
        <Stat label="Pure black" value={percent(hist.shadows_clipped)} />
        <Stat label="Pure white" value={percent(hist.highlights_clipped)} />
        {!(hist.photo_like && hist.comb_visible) && (
          <Stat label="Pixels read" value={`${hist.pixels_read.toLocaleString()}${hist.sampled ? " (every n-th)" : ""}`} />
        )}
      </dl>

      {/* ---- 4. Every value, without hovering ---- */}
      <details className="mt-6 rounded-md border border-line">
        <summary className="cursor-pointer px-4 py-2.5 text-sm font-semibold text-ink">Show the numbers</summary>
        <div className="max-h-72 overflow-y-auto border-t border-line">
          <table className="w-full text-right text-sm" style={{ fontVariantNumeric: "tabular-nums" }}>
            <thead className="sticky top-0 bg-surface text-xs text-muted">
              <tr>
                <th scope="col" className="px-4 py-2 text-left font-semibold">Brightness</th>
                <th scope="col" className="px-4 py-2 font-semibold">All</th>
                <th scope="col" className="px-4 py-2 font-semibold">Red</th>
                <th scope="col" className="px-4 py-2 font-semibold">Green</th>
                <th scope="col" className="px-4 py-2 font-semibold">Blue</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {hist.luminance.map((count, value) => (
                <tr key={value}>
                  <th scope="row" className="px-4 py-1 text-left font-normal text-muted">{value}</th>
                  <td className="px-4 py-1 text-ink">{count.toLocaleString()}</td>
                  <td className="px-4 py-1 text-ink">{hist.red[value].toLocaleString()}</td>
                  <td className="px-4 py-1 text-ink">{hist.green[value].toLocaleString()}</td>
                  <td className="px-4 py-1 text-ink">{hist.blue[value].toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>

      <HowToRead>
        Look at the <strong className="text-ink">shape of the edges</strong>, not the height. A smooth curve is
        normal. A <strong className="text-ink">comb</strong> (many thin gaps or spikes at regular steps) means
        brightness, contrast, levels or curves were changed on the finished picture: editing, but usually an innocent
        fix, so it is only a hint. Saving as <strong className="text-ink">JPEG</strong> fills the gaps in again, and
        so does resizing, so the comb can only be seen in lossless files such as PNG. A tall pile at the very left or
        right edge is <strong className="text-ink">clipping</strong>: pure black or white with the detail lost.
      </HowToRead>
    </ToolPanel>
  );
}
