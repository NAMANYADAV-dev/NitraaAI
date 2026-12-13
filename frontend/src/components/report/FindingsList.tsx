/**
 * FindingsList.tsx  -  the numbered list of everything the tools found.
 *
 * WHAT IT DOES:
 *   Shows each Finding as: a saffron numbered tag, a title, a severity WORD
 *   (not just a colour) and a plain-language explanation.
 *
 *   The numbers are not decoration: when a finding points at a spot on the
 *   image (see lib/markers.ts), a tag with the SAME number is drawn on the
 *   image, so you can match each finding to its location.
 *
 *   With `onSelect`, every finding becomes a button (the results screen uses
 *   this to jump to the tab of the tool that made the finding).
 *   `compact` hides the long explanations (for the narrow findings column).
 */

import { SEVERITY } from "@/lib/severity";
import type { Finding } from "@/types/api";

/** The saffron evidence tag. Also drawn on the image. */
export function EvidenceTag({ number, className = "" }: { number: number; className?: string }) {
  return (
    <span
      className={`grid size-6 shrink-0 place-items-center rounded-full bg-tag text-xs font-bold text-tag-ink ${className}`}
    >
      {number}
    </span>
  );
}

interface FindingsListProps {
  findings: Finding[];
  onSelect?: (finding: Finding) => void;
  compact?: boolean;
  /** The number to show for each finding. Default: its place in this list.
   *  A filtered list passes the number from the FULL list, so it matches
   *  the tag on the image. */
  numberOf?: (finding: Finding, index: number) => number;
  /** Text when the list is empty. */
  empty?: string;
}

export default function FindingsList({ findings, onSelect, compact = false, numberOf, empty = "No findings." }: FindingsListProps) {
  if (findings.length === 0) {
    return <p className="border-t border-line pt-4 text-sm leading-relaxed text-muted">{empty}</p>;
  }

  return (
    <ol className="flex flex-col">
      {findings.map((finding, index) => {
        const severity = SEVERITY[finding.severity];
        const content = (
          <>
            <EvidenceTag number={numberOf ? numberOf(finding, index) : index + 1} />
            <span className="block">
              <span className="block text-sm font-semibold text-ink">
                {finding.title} <span className={`ml-1 font-semibold ${severity.text}`}>{severity.label}</span>
              </span>
              {!compact && <span className="mt-0.5 block text-sm leading-relaxed text-muted">{finding.detail}</span>}
            </span>
          </>
        );
        return (
          <li key={`${finding.tool}-${index}`} className="border-t border-line">
            {onSelect ? (
              <button
                type="button"
                onClick={() => onSelect(finding)}
                className="grid w-full grid-cols-[1.5rem_1fr] gap-3 rounded-sm py-3 text-left transition-colors hover:bg-iris-soft/50"
              >
                {content}
              </button>
            ) : (
              <div className="grid grid-cols-[1.5rem_1fr] gap-3 py-3">{content}</div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
