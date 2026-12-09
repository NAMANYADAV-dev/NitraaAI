"use client";
/**
 * PcaPanel.tsx  -  the PCA tab (Phase 3): the photo's colours split into
 * three components.
 *
 * WHAT IT DOES:
 *   The chosen component's grey picture is shown in the image area above,
 *   with the Original <-> Component slider (see ResultsView, which keeps the
 *   choice so the slider and these buttons stay in step). This panel gives:
 *     1. A plain statement that this is a view to LOOK at, not a verdict
 *        (or that the image has almost no colour, so 2 and 3 are noise).
 *     2. Three buttons, one per component, each with a small copy of its
 *        picture, its name and its share of all colour variation.
 *        Arrow keys move between them (a standard radio group).
 *     3. What the chosen component means in words: "lighter = more blue,
 *        less red", read from its direction in (R, G, B).
 *     4. What to look for, and what fools the view.
 */

import type { KeyboardEvent } from "react";

import type { AnalysisResult, PcaComponent } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

const INTRO =
  "Splits the photo's colours into three components. The first is close to plain brightness. The second and third hide what is in the picture and keep its colour “fingerprint” from the camera, light and processing, where a pasted, recoloured or retouched area can show as a patch that does not match.";

const NAMES: Record<number, string> = {
  1: "Brightness",
  2: "Main colour change",
  3: "What is left",
};

const CHANNELS = ["red", "green", "blue"];

/** Share of variation as a short percentage: "99.6%", "0.38%", "<0.1%". */
function share(value: number): string {
  const pct = value * 100;
  if (pct >= 10) return `${pct.toFixed(1)}%`;
  if (pct >= 0.1) return `${pct.toFixed(2)}%`;
  return "<0.1%";
}

/** What lighter grey means for a component, from its (R, G, B) direction. */
function meaning(axis: number[]): string {
  const most = axis.indexOf(Math.max(...axis));
  const least = axis.indexOf(Math.min(...axis));
  // All channels the same way round: lighter = more of everything.
  if (axis[least] > -0.2) return "Lighter = brighter, darker = darker. Close to the photo in black and white.";
  return `Lighter = more ${CHANNELS[most]} and less ${CHANNELS[least]}; darker = the other way round. Mid-grey = the photo's average colour.`;
}

interface PcaPanelProps {
  result: AnalysisResult;
  /** The component shown on the slider (1, 2 or 3). */
  chosen: number;
  onChoose: (number: number) => void;
}

export default function PcaPanel({ result, chosen, onChoose }: PcaPanelProps) {
  const pca = result.pca;

  if (!pca?.applicable || pca.components.length === 0) {
    return (
      <ToolPanel title="PCA" intro={INTRO}>
        <NotApplicable
          reason={
            pca?.applicable
              ? "The image is a single flat colour, so there is nothing to split into components."
              : "The image is too small or could not be read for the colour components."
          }
        />
      </ToolPanel>
    );
  }

  const components = pca.components;
  const current: PcaComponent = components.find((c) => c.number === chosen) ?? components[1] ?? components[0];

  // Radio group keys: arrows move AND choose, like any radio group.
  const onKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    const index = components.findIndex((c) => c.number === current.number);
    const step = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1
      : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1
        : 0;
    if (!step) return;
    event.preventDefault();
    const next = components[(index + step + components.length) % components.length];
    onChoose(next.number);
    document.getElementById(`pca-choice-${next.number}`)?.focus();
  };

  const [r, g, b] = pca.mean_colour ?? [128, 128, 128];

  return (
    <ToolPanel title="PCA" intro={INTRO}>
      {/* ---- 1. What this is ---- */}
      <div className="rounded-md border border-line bg-paper px-5 py-4">
        <p className="font-display text-lg font-bold text-ink">
          {pca.grey_like ? "This image has almost no colour" : "A view to look at, not a verdict"}
        </p>
        <p className="mt-1 text-sm leading-relaxed text-ink">
          {pca.grey_like
            ? "It is grey, a single tint such as sepia, or very washed out, so components 2 and 3 show mostly noise. Component 1 is just the brightness."
            : "Strong colours and coloured lights also stand out here, so this check never changes the result. Pick a component below, drag the slider above towards it, and look for a patch with straight or sharp edges that does not follow the picture."}
        </p>
      </div>

      {/* ---- 2. Pick a component ---- */}
      <h3 className="mt-6 font-display text-lg font-bold text-ink" id="pca-choose">
        Component shown
      </h3>
      <div role="radiogroup" aria-labelledby="pca-choose" className="mt-2 grid grid-cols-3 gap-3">
        {components.map((c) => {
          const on = c.number === current.number;
          return (
            <button
              key={c.number}
              id={`pca-choice-${c.number}`}
              type="button"
              role="radio"
              aria-checked={on}
              tabIndex={on ? 0 : -1}
              onClick={() => onChoose(c.number)}
              onKeyDown={onKey}
              className={`flex flex-col rounded-md border p-2 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal ${
                on ? "border-ink bg-paper" : "border-line hover:border-muted"
              }`}
            >
              {c.image && (
                // A data: URL made by the backend; next/image adds nothing here.
                // eslint-disable-next-line @next/next/no-img-element
                <img src={c.image} alt="" className="aspect-[3/2] w-full rounded-sm bg-line object-cover" />
              )}
              <span className="mt-2 text-sm font-semibold text-ink">{c.number}</span>
              <span className="text-xs leading-snug text-muted">{NAMES[c.number]}</span>
              <span className="mt-1 text-xs tabular-nums text-muted">{share(c.variance_share)} of colour</span>
            </button>
          );
        })}
      </div>
      <p className="mt-3 text-sm leading-relaxed text-ink">
        <strong>Component {current.number}:</strong> {meaning(current.axis)}
      </p>

      {/* ---- 3. What to look for ---- */}
      <div className="mt-6 text-sm leading-relaxed text-ink">
        <h3 className="font-display text-lg font-bold">What to look for</h3>
        <ol className="mt-2 list-decimal space-y-1.5 pl-5">
          <li>Start with component 2, then 3. Component 1 mostly repeats the photo.</li>
          <li>
            Look for a patch of different grey, or with different grain, that does not follow the shapes in the
            photo, especially one with straight or sharp edges.
          </li>
          <li>Then check the same place in the ELA, Noise and Copy-move tabs.</li>
        </ol>
      </div>

      {/* ---- 4. The numbers ---- */}
      <dl className="mt-6 grid grid-cols-2 gap-x-8 gap-y-4">
        <Stat
          label="Average colour"
          value={
            <span className="inline-flex items-center gap-2">
              <span aria-hidden className="size-4 rounded-sm border border-line" style={{ background: `rgb(${r} ${g} ${b})` }} />
              <span className="tabular-nums">
                {Math.round(r)}, {Math.round(g)}, {Math.round(b)}
              </span>
            </span>
          }
        />
        <Stat label="Colour left over" value={`${pca.colour_left?.toFixed(1)} levels`} />
        <Stat
          label="Analysed size"
          value={`${pca.analysed_width} × ${pca.analysed_height}${pca.downscaled ? " (scaled down)" : ""}`}
        />
        <Stat label="In the score" value="No, view only" />
      </dl>

      <HowToRead>
        Several things stand out in components 2 and 3 without any editing:{" "}
        <strong className="text-ink">strongly coloured objects</strong> (a red car, blue sky),{" "}
        <strong className="text-ink">coloured light</strong> (a lamp beside daylight), and{" "}
        <strong className="text-ink">deep shadows and blown highlights</strong>, where the camera loses colour.
        These follow the shapes in the picture. A pasted or recoloured area usually does not: its edge cuts across
        the picture. One odd patch alone proves nothing; use it together with the other tabs.
      </HowToRead>
    </ToolPanel>
  );
}
