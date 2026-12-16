/**
 * confidence.ts  -  how each confidence level looks and reads, in ONE place.
 *
 * WHAT IT DOES:
 *   Gives High / Medium / Low a word, a text colour, a number of filled
 *   dots (3 / 2 / 1) and one sentence on what it means. The results screen
 *   (components/results/ScoreBreakdown.tsx) and the PDF / JSON report
 *   (lib/report-data.ts) both use it, so they always say the same thing.
 *
 *   Confidence comes from the score engine (backend combiner.py). It says
 *   how far to trust the result; it never changes the verdict or the score.
 */

import type { ConfidenceLevel } from "@/types/api";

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
