/**
 * severity.ts  -  how each finding severity looks, in ONE place.
 *
 * WHAT IT DOES:
 *   Gives every severity a word, a text colour and a dot colour, plus a
 *   rank so we can find the most serious finding of a tool (for the small
 *   dot on each results tab). The word is always shown next to the colour,
 *   so meaning never depends on colour alone.
 */

import type { Finding, Severity } from "@/types/api";

export const SEVERITY: Record<Severity, { label: string; text: string; dot: string; rank: number }> = {
  info: { label: "Info", text: "text-muted", dot: "bg-muted", rank: 0 },
  low: { label: "Low", text: "text-iris", dot: "bg-iris", rank: 1 },
  medium: { label: "Medium", text: "text-warn", dot: "bg-warn", rank: 2 },
  high: { label: "High", text: "text-bad", dot: "bg-bad", rank: 3 },
  critical: { label: "Critical", text: "text-bad", dot: "bg-bad", rank: 4 },
};

/** The most serious severity among some findings, or null if there are none. */
export function worstSeverity(findings: Finding[]): Severity | null {
  let worst: Severity | null = null;
  for (const finding of findings) {
    if (worst === null || SEVERITY[finding.severity].rank > SEVERITY[worst].rank) worst = finding.severity;
  }
  return worst;
}
