/**
 * verdict.ts  -  the word, colour and meaning of each overall verdict.
 *
 * Used by the results screen header. (Moved here from page.tsx so every
 * screen shows verdicts the same way.)
 *
 * The backend's scoring engine (scoring.py) also sends its own one-line
 * summary; the results screen shows that when present. `meaning` here is
 * the fallback for results without one.
 *
 * "authentic" is shown as "No signs found", not "Authentic": the checks
 * found nothing, which is not proof the image is real.
 */

import type { Verdict } from "@/types/api";

export const VERDICT: Record<Verdict, { label: string; colour: string; meaning: string }> = {
  unchecked: {
    label: "No verdict yet",
    colour: "text-muted",
    meaning: "The checks ran (see the findings), but no overall verdict was given. This is not an all-clear.",
  },
  authentic: {
    label: "No signs found",
    colour: "text-ok",
    meaning: "The checks that ran found no sign of editing or hidden data. That is not proof the image is real.",
  },
  suspicious: { label: "Suspicious", colour: "text-warn", meaning: "Some findings need a closer look." },
  manipulated: { label: "Manipulated", colour: "text-bad", meaning: "There are strong signs this image was edited." },
  malicious: {
    label: "Malicious",
    colour: "text-bad",
    meaning: "This file hides dangerous content. Do not open it outside a safe environment.",
  },
};
