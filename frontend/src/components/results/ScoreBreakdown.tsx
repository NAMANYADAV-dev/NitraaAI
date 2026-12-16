/**
 * ScoreBreakdown.tsx  -  how the risk score was made, and how far to trust it.
 *
 * WHAT IT SHOWS (from `result.score_breakdown`, made by the score engine):
 *   1. One row per Σ section (File & metadata, Location, Provenance, Edit
 *      detection, Hidden data, Steganography, Lookups): a bar for its own
 *      0-100 score, how many of its tools ran, and its strongest findings.
 *   2. Confidence (High / Medium / Low) and the three things behind it:
 *      tools that ran, how much this file lets the tools see (reliability,
 *      with the reasons it went down), and whether the sections agree.
 *
 * WHY:
 *   The one big number hides WHERE the worry comes from. A 60 from edit
 *   detection reads very differently from a 60 from hidden data. And a clean
 *   result from a squeezed WhatsApp copy is worth less than one from the
 *   camera original, so the confidence says that out loud.
 *
 * Colour is never the only signal: every bar has its number next to it.
 * `ConfidenceBadge` is also used in the results header, next to the verdict.
 */

import type { ConfidenceLevel, ScoreBreakdown as Breakdown, SectionScore } from "@/types/api";

export const CONFIDENCE: Record<ConfidenceLevel, { label: string; text: string; dots: number; meaning: string }> = {
  high: {
    label: "High",
    text: "text-ok",
    dots: 3,
    meaning: "Most checks could run and this file shows them enough to trust the result.",
  },
  medium: {
    label: "Medium",
    text: "text-warn",
    dots: 2,
    meaning: "Treat the result with some care: something below limits what the checks can see.",
  },
  low: {
    label: "Low",
    text: "text-bad",
    dots: 1,
    meaning: "The checks could see little of this file. A clean result here proves very little.",
  },
};

/** Bar colour by section score, using the same lines as the verdict bands. */
function barColour(score: number): string {
  if (score >= 60) return "bg-bad";
  if (score >= 25) return "bg-warn";
  return "bg-iris";
}

const percent = (share: number) => `${Math.round(share * 100)}%`;

/** "High confidence" with three small dots, two of them filled, etc. */
export function ConfidenceBadge({ level }: { level: ConfidenceLevel }) {
  const info = CONFIDENCE[level];
  return (
    <span className={`inline-flex items-center gap-1.5 font-semibold ${info.text}`}>
      <span aria-hidden className="inline-flex gap-0.5">
        {[1, 2, 3].map((n) => (
          <span key={n} className={`size-1.5 rounded-full ${n <= info.dots ? "bg-current" : "bg-line"}`} />
        ))}
      </span>
      {info.label} confidence
    </span>
  );
}

function SectionRow({ section }: { section: SectionScore }) {
  const planned = section.tools_total === 0;
  const ran =
    section.coverage === null || planned ? null : `${section.tools_ran.length} of ${section.tools_total} checks ran`;

  return (
    <li className="grid grid-cols-[9.5rem_1fr_2.5rem] items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
      <span className="font-semibold text-ink">{section.name}</span>

      {planned ? (
        <span className="col-span-2 text-muted">Coming in a later phase</span>
      ) : (
        <>
          <span
            role="meter"
            aria-label={`${section.name} score`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={section.score}
            className="h-2 overflow-hidden rounded-full bg-line/70"
          >
            <span
              className={`block h-full rounded-full ${barColour(section.score)}`}
              style={{ width: `${Math.max(section.score, section.score > 0 ? 2 : 0)}%` }}
            />
          </span>
          <span className="text-right font-semibold tabular-nums text-ink">{section.score}</span>

          <span className="col-start-2 col-end-4 text-xs text-muted">
            {section.reasons.length > 0 ? section.reasons.join(" · ") : "Nothing found"}
            {ran && <span className="whitespace-nowrap"> — {ran}</span>}
          </span>
        </>
      )}
    </li>
  );
}

export default function ScoreBreakdown({ breakdown }: { breakdown: Breakdown }) {
  const info = CONFIDENCE[breakdown.confidence_level];
  const agreeText =
    breakdown.agreement >= 1
      ? "The sections point the same way."
      : "Only one section raises a flag; no other section backs it up.";

  return (
    <section aria-label="Score by section" className="mt-8">
      <h3 className="flex items-baseline justify-between pb-2 font-display text-lg font-bold">
        Score by section
        <span className="text-sm font-normal text-muted">each 0-100</span>
      </h3>

      <ul className="divide-y divide-line rounded-md border border-line">
        {breakdown.sections.map((section) => (
          <SectionRow key={section.id} section={section} />
        ))}
      </ul>

      {/* ---------- How far to trust it ---------- */}
      <div className="mt-4 rounded-md border border-line bg-paper px-4 py-3 text-sm">
        <p className="flex flex-wrap items-baseline gap-x-2">
          <ConfidenceBadge level={breakdown.confidence_level} />
          <span className="text-muted">{info.meaning}</span>
        </p>
        <dl className="mt-2 grid grid-cols-[9.5rem_1fr] gap-x-3 gap-y-1 text-muted">
          <dt className="font-semibold text-ink">Checks that ran</dt>
          <dd>{breakdown.coverage === null ? "Unknown" : percent(breakdown.coverage)}</dd>

          <dt className="font-semibold text-ink">File reliability</dt>
          <dd>
            {percent(breakdown.reliability)}
            {breakdown.reliability_notes.length === 0 ? (
              " — nothing in this file hides editing traces."
            ) : (
              <ul className="mt-0.5 list-disc pl-4">
                {breakdown.reliability_notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            )}
          </dd>

          <dt className="font-semibold text-ink">Agreement</dt>
          <dd>{agreeText}</dd>
        </dl>
        <p className="mt-2 text-xs text-muted">
          Confidence says how far to trust the result. It never changes the verdict or the score.
        </p>
      </div>
    </section>
  );
}
