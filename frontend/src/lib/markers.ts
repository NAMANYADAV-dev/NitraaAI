/**
 * markers.ts  -  where a finding points on the image.
 *
 * WHAT IT DOES:
 *   Some tools (ELA, copy-move, hidden-pixel finder ...) can say WHERE on the
 *   image they found something. They put it in the finding's `evidence` like:
 *       evidence: { marker: { x: 0.62, y: 0.31 } }
 *   x and y are fractions of the image: 0 = left/top edge, 1 = right/bottom.
 *   Fractions (not pixels) keep the marker in the right place at any display
 *   size.
 *
 *   `getMarker` reads that safely. Findings without a position (like "file
 *   hash") return `null` and get no marker on the image.
 *
 *   This is the contract between the backend tools and the light table: a
 *   tool only has to add `marker` to its evidence and the yellow numbered tag
 *   appears on the image, matching the finding's number in the list.
 */

import type { Finding } from "@/types/api";

export interface Marker {
  x: number;
  y: number;
}

export function getMarker(finding: Finding): Marker | null {
  return readPoint(finding.evidence?.marker);
}

/** Copy-move findings point at TWO places: the marker on one copy and
 *  `other_copy` on its twin. Both get the same numbered tag. */
export function getOtherCopy(finding: Finding): Marker | null {
  return readPoint(finding.evidence?.other_copy);
}

function readPoint(raw: unknown): Marker | null {
  if (typeof raw !== "object" || raw === null) return null;

  const { x, y } = raw as Record<string, unknown>;
  const valid = (n: unknown): n is number => typeof n === "number" && n >= 0 && n <= 1;
  return valid(x) && valid(y) ? { x, y } : null;
}
