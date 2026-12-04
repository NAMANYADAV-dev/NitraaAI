/**
 * NoisePanel.tsx  -  the Noise tab (Phase 3): is the sensor grain even?
 *
 * WHAT IT DOES:
 *   The noise map is shown in the image area above, with the
 *   Original <-> Noise map slider (see ResultsView). This panel gives:
 *     1. The answer in one box: smooth area(s) found, grain even, or
 *        "too little grain to compare" (an honest "cannot tell").
 *     2. The numbers: typical grain, share of smooth squares, square size.
 *     3. Each smooth area with its marker number, how much grain it has
 *        compared with similar parts, and how big it is.
 *     4. How to read the noise map.
 */

import { EvidenceTag } from "@/components/report/FindingsList";
import type { AnalysisResult } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

const INTRO =
  "A camera sensor adds fine grain evenly to the whole photo. Blurring, healing, cloning or pasting from another picture usually removes that grain, leaving a smooth island.";

export default function NoisePanel({ result }: { result: AnalysisResult }) {
  const noise = result.noise;

  if (!noise?.applicable) {
    return (
      <ToolPanel title="Noise" intro={INTRO}>
        <NotApplicable reason="The image is too small or could not be read for the grain check." />
      </ToolPanel>
    );
  }

  // Marker numbers = position of each noise finding in the full findings list.
  const areas = result.findings
    .map((finding, index) => ({ finding, number: index + 1 }))
    .filter(({ finding }) => finding.tool === "noise" && finding.evidence?.marker);
  // The tool's own summary when no area was marked ("even", "too little grain" ...).
  const summary = noise.findings.find((f) => f.severity === "info");

  const answer =
    areas.length > 0
      ? {
          tone: areas.some(({ finding }) => finding.severity === "medium") ? "border-warn/40 bg-warn/5" : "border-line bg-paper",
          colour: areas.some(({ finding }) => finding.severity === "medium") ? "text-warn" : "text-ink",
          title: areas.length === 1 ? "One area has unusually little grain" : `${areas.length} areas have unusually little grain`,
          text: "Marked on the image. Drag the slider above towards \"Noise map\": smooth areas look dark next to grainy surroundings.",
        }
      : summary?.title === "Grain is even across the image"
        ? { tone: "border-ok/40 bg-ok/5", colour: "text-ok", title: summary.title, text: summary.detail }
        : { tone: "border-line bg-paper", colour: "text-ink", title: summary?.title ?? "No result", text: summary?.detail ?? "" };

  return (
    <ToolPanel title="Noise" intro={INTRO}>
      {/* ---- 1. The answer ---- */}
      <div className={`rounded-md border px-5 py-4 ${answer.tone}`}>
        <p className={`font-display text-lg font-bold ${answer.colour}`}>{answer.title}</p>
        <p className="mt-1 text-sm leading-relaxed text-ink">{answer.text}</p>
      </div>

      {/* ---- 2. The numbers ---- */}
      <dl className="mt-4 grid grid-cols-4 gap-x-8">
        <Stat label="Typical grain" value={noise.typical_noise === null ? "n/a" : `${noise.typical_noise.toFixed(2)} / 255`} />
        <Stat
          label="Smooth squares"
          value={noise.smooth_share === null ? "n/a" : `${(noise.smooth_share * 100).toFixed(1)}%`}
        />
        <Stat label="Square size" value={noise.square_size ? `${noise.square_size} px` : "n/a"} />
        <Stat
          label="Analysed size"
          value={`${noise.analysed_width} × ${noise.analysed_height}${noise.downscaled ? " (scaled down)" : ""}`}
        />
      </dl>

      {/* ---- 3. Each smooth area ---- */}
      {areas.length > 0 && (
        <>
          <h3 className="mt-8 font-display text-lg font-bold">Smooth areas</h3>
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {areas.map(({ finding, number }) => {
              const ratio = Number(finding.evidence?.ratio ?? 0);
              const share = Number(finding.evidence?.area_share ?? 0);
              return (
                <li key={number} className="flex items-center gap-4 py-3 text-sm">
                  <EvidenceTag number={number} />
                  <span className="font-semibold text-ink">{finding.title}</span>
                  <span className="text-muted">
                    {Math.round(ratio * 100)}% of the usual grain · covers {(share * 100).toFixed(1)}% of the photo
                  </span>
                  <span className={`ml-auto text-xs font-semibold uppercase ${finding.severity === "medium" ? "text-warn" : "text-muted"}`}>
                    {finding.severity}
                  </span>
                </li>
              );
            })}
          </ul>
        </>
      )}

      <HowToRead>
        In the noise map, <strong className="text-ink">bright</strong> means more grain and{" "}
        <strong className="text-ink">dark</strong> means smoother. Each square is compared only with squares of similar
        brightness and detail, so a calm sky is never blamed for being calmer than grass. A dark island inside a
        bright area is the sign to look for. Naturally smooth things (car paint, screens, water) can be dark too, and
        phones often smooth flat areas on purpose; when the whole photo is smoothed, the check says so instead of
        guessing.
      </HowToRead>
    </ToolPanel>
  );
}
