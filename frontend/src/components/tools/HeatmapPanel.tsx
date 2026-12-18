/**
 * HeatmapPanel.tsx  -  the Heatmap tab (Phase 7): where do the edit checks
 * point, and do they agree?
 *
 * WHAT IT DOES (one card, redesigned 2026-12-18 to be easy to read):
 *   The heatmap itself lies over the photo above, with an opacity slider
 *   (see ImageStage's `overlay`), and each area is outlined there. This
 *   card gives, top to bottom:
 *     1. The answer in one box: checks agree on an area (the strong case),
 *        one check alone marks an area, or nothing stands out. It also says
 *        how many points the agreement added to the risk score.
 *     2. The four checks, one row each, in plain words: "nothing marked",
 *        "marks area 1", or "could not check this image". A row opens that
 *        check's own tab, where its details and findings are.
 *     3. The areas (only when there are any): which checks point at each,
 *        how strong and how big. Pointing at one outlines it on the photo.
 *     4. The colour scale, and "How to read this" folded away.
 *
 *   Backend: backend/app/services/forensics/heatmap.py. The heatmap makes
 *   no findings of its own.
 */

import type { TabId } from "@/lib/result-tabs";
import type { AnalysisResult, HeatmapRegion } from "@/types/api";

import { NotApplicable, ToolPanel } from "./PanelParts";

const INTRO =
  "Four edit checks laid on top of each other. Each has its own false alarms, in different places; a pasted or retouched area tends to fool several of them in the SAME place. Where they agree, the map turns red.";

/** The four checks, in the order of their tabs: backend name, tab, label. */
const CHECKS: { tool: string; tab: TabId; label: string; what: string }[] = [
  { tool: "ela", tab: "ela", label: "ELA", what: "error levels" },
  { tool: "noise", tab: "noise", label: "Noise", what: "sensor grain" },
  { tool: "copy-move", tab: "copymove", label: "Copy-move", what: "copied areas" },
  { tool: "jpeg-ghost", tab: "ghosts", label: "JPEG ghosts", what: "saving history" },
];
const labelOf = (tool: string) => CHECKS.find((c) => c.tool === tool)?.label ?? tool;

/** "ELA", "ELA and Noise", "ELA, Noise and JPEG ghosts". */
function listOf(tools: string[]): string {
  const names = tools.map(labelOf);
  return names.length < 2 ? (names[0] ?? "") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/** Plain-words strength of an area's hottest point. */
function strength(region: HeatmapRegion): string {
  return region.peak >= 0.9 ? "Strong" : region.peak >= 0.65 ? "Clear" : "Weak";
}

interface HeatmapPanelProps {
  result: AnalysisResult;
  /** The area pointed at in the list (its outline is highlighted above). */
  pointed: number | null;
  onPoint: (index: number | null) => void;
  /** Open another tab (a check's own view). */
  onOpen: (tab: TabId) => void;
}

export default function HeatmapPanel({ result, pointed, onPoint, onOpen }: HeatmapPanelProps) {
  const heatmap = result.heatmap;

  if (!heatmap?.applicable) {
    return (
      <ToolPanel title="Heatmap" intro={INTRO}>
        <NotApplicable
          reason={
            heatmap === undefined
              ? "This server does not make a heatmap yet."
              : "None of the four edit checks could read this image area by area, so there is nothing to lay on top of each other."
          }
        />
      </ToolPanel>
    );
  }

  const regions = heatmap.regions;
  const agreeing = regions.filter((r) => r.agreeing >= 2);
  const boost = result.score_breakdown?.region_boost ?? 0;

  // ---- 1. The answer ----
  const answer =
    agreeing.length > 0
      ? {
          tone: "border-warn/40 bg-warn/5",
          colour: "text-warn",
          icon: "!",
          title: agreeing.length === 1 ? "Checks agree on one area" : `Checks agree on ${agreeing.length} areas`,
          text: `${listOf(agreeing[0].tools)} point at the same spot, outlined on the photo. That is a stronger hint than any one check alone.`,
        }
      : regions.length > 0
        ? {
            tone: "border-line bg-paper",
            colour: "text-ink",
            icon: "•",
            title: regions.length === 1 ? `Only ${labelOf(regions[0].tools[0])} marks an area` : `${regions.length} areas, each marked by one check`,
            text: "No other check backs it up, so it is a weaker hint. Open that check below to see what it found.",
          }
        : {
            tone: "border-ok/40 bg-ok/5",
            colour: "text-ok",
            icon: "✓",
            title: "No area stands out",
            text: "None of the four checks marks a spot, alone or together. That is what an unedited photo usually looks like, but careful edits can still pass every check.",
          };

  // ---- 2. What each check says ----
  const rows = CHECKS.map((check) => {
    const missing = heatmap.tools_missing.includes(check.tool) || !heatmap.tools_used.includes(check.tool);
    const areas = regions.flatMap((r, i) => (r.tools.includes(check.tool) ? [i + 1] : []));
    return { ...check, missing, areas };
  });

  return (
    <ToolPanel title="Heatmap" intro={INTRO}>
      <div className={`rounded-md border px-5 py-4 ${answer.tone}`}>
        <p className={`flex items-center gap-2 font-display text-lg font-bold ${answer.colour}`}>
          <span aria-hidden className="grid size-6 place-items-center rounded-full border border-current text-sm">
            {answer.icon}
          </span>
          {answer.title}
        </p>
        <p className="mt-1.5 text-sm leading-relaxed text-ink">{answer.text}</p>
        {boost > 0 && (
          <p className="mt-2 text-sm font-semibold text-warn">+{boost.toFixed(0)} points added to the risk score</p>
        )}
      </div>

      <h3 className="mt-6 text-sm font-semibold text-muted">What each check says</h3>
      <ul className="mt-2 divide-y divide-line rounded-md border border-line">
        {rows.map((row) => (
          <li key={row.tool}>
            <button
              type="button"
              onClick={() => onOpen(row.tab)}
              className="flex w-full items-center gap-4 px-4 py-3 text-left text-sm transition-colors hover:bg-iris-soft"
            >
              <span className="w-28 shrink-0 font-semibold text-ink">{row.label}</span>
              <span className="hidden w-28 shrink-0 text-muted sm:block">{row.what}</span>
              {row.missing ? (
                <span className="text-muted">Could not check this image</span>
              ) : row.areas.length > 0 ? (
                <span className="flex items-center gap-2 font-semibold text-warn">
                  <span aria-hidden className="size-2 rounded-full bg-warn" />
                  Marks area {row.areas.join(", ")}
                </span>
              ) : (
                <span className="flex items-center gap-2 text-ok">
                  <span aria-hidden>✓</span>
                  Nothing marked
                </span>
              )}
              <span aria-hidden className="ml-auto text-muted">→</span>
              <span className="sr-only">Open the {row.label} tab</span>
            </button>
          </li>
        ))}
      </ul>

      {/* ---- 3. The areas ---- */}
      {regions.length > 0 && (
        <>
          <h3 className="mt-6 text-sm font-semibold text-muted">Areas on the photo</h3>
          <ol className="mt-2 divide-y divide-line rounded-md border border-line" onMouseLeave={() => onPoint(null)}>
            {regions.map((region, index) => {
              const agree = region.agreeing >= 2;
              return (
                <li
                  key={index}
                  // Pointing or tabbing to a row outlines the area above.
                  tabIndex={0}
                  onMouseEnter={() => onPoint(index)}
                  onFocus={() => onPoint(index)}
                  onBlur={() => onPoint(null)}
                  aria-label={`Area ${index + 1}: ${listOf(region.tools)}, ${(region.area_share * 100).toFixed(1)}% of the photo`}
                  className={`flex items-center gap-4 px-4 py-3 text-sm outline-none transition-colors focus-visible:bg-iris-soft ${
                    pointed === index ? "bg-iris-soft" : ""
                  }`}
                >
                  <span className="grid size-6 shrink-0 place-items-center rounded-full bg-ink font-mono text-xs font-bold text-white">
                    {index + 1}
                  </span>
                  <span className="min-w-0">
                    <span className="block font-semibold text-ink">{listOf(region.tools)}</span>
                    <span className="block text-muted">
                      {strength(region)} · covers {(region.area_share * 100).toFixed(1)}% of the photo
                    </span>
                  </span>
                  <span
                    className={`ml-auto shrink-0 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                      agree ? "bg-warn/10 text-warn" : "bg-paper text-muted"
                    }`}
                  >
                    {agree ? `${region.agreeing} checks agree` : "One check"}
                  </span>
                </li>
              );
            })}
          </ol>
          <p className="mt-2 text-xs text-muted">Point at an area to outline it on the photo.</p>
        </>
      )}

      {/* ---- 4. Colour scale + how to read ---- */}
      <div className="mt-6 flex items-center gap-3 text-xs text-muted">
        <span>Clear = calm</span>
        <span
          aria-hidden
          className="h-2.5 flex-1 rounded-full border border-line"
          style={{ background: "linear-gradient(90deg, rgb(255 205 40 / 0), rgb(255 205 40 / 0.6), rgb(225 30 30 / 0.85))" }}
        />
        <span>Red = checks agree</span>
      </div>

      <details className="mt-4 rounded-md bg-paper px-5 py-3 text-sm leading-relaxed text-muted">
        <summary className="cursor-pointer select-none font-semibold text-ink">How to read this</summary>
        <p className="mt-2">
          <strong className="text-ink">Yellow</strong> is a weak or lone hint. <strong className="text-ink">Red</strong>{" "}
          means two or more checks agree on that spot, or a copied area was found. One check alone counts only as much as
          its own findings do: ELA least (sharp edges and text light it up too), then Noise, JPEG ghosts, and Copy-move
          fully (an exact twin is near-proof).
        </p>
        <p className="mt-2">
          Points are added to the risk score only when two or more checks that made a finding agree on one spot. The
          heatmap uses measurements only, no AI. A clear map is not proof that nothing was edited.
        </p>
      </details>
    </ToolPanel>
  );
}
