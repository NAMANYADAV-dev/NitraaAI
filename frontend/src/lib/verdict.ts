/**
 * verdict.ts  -  the word, colour and meaning of each overall verdict.
 *
 * Used by the results screen header. (Moved here from page.tsx so every
 * screen shows verdicts the same way.)
 */

import type { Verdict } from "@/types/api";

export const VERDICT: Record<Verdict, { label: string; colour: string; meaning: string }> = {
  unchecked: {
    label: "No verdict yet",
    colour: "text-muted",
    meaning:
      "The checks ran (see the findings), but the scoring that turns them into one verdict is not built yet. This is not an all-clear.",
  },
  authentic: { label: "Authentic", colour: "text-ok", meaning: "No signs of editing or hidden data were found." },
  suspicious: { label: "Suspicious", colour: "text-warn", meaning: "Some findings need a closer look." },
  manipulated: { label: "Manipulated", colour: "text-bad", meaning: "There are strong signs this image was edited." },
  malicious: {
    label: "Malicious",
    colour: "text-bad",
    meaning: "This file hides dangerous content. Do not open it outside a safe environment.",
  },
};
