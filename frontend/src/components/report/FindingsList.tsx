/**
 * FindingsList.tsx  -  the numbered list of everything the tools found.
 *
 * WHAT IT DOES:
 *   Shows each Finding as: a yellow numbered tag, a title, a severity WORD
 *   (not just a colour) and a plain-language explanation.
 *
 *   The numbers are not decoration: when a finding points at a spot on the
 *   image (see lib/markers.ts), a tag with the SAME number is drawn on the
 *   image, so you can match each finding to its location.
 */

import type { Finding, Severity } from "@/types/api";

const SEVERITY: Record<Severity, { label: string; classes: string }> = {
  info: { label: "Info", classes: "text-muted" },
  low: { label: "Low", classes: "text-ok" },
  medium: { label: "Medium", classes: "text-warn" },
  high: { label: "High", classes: "text-bad" },
  critical: { label: "Critical", classes: "text-bad" },
};

/** The yellow evidence tag. Also used on the image (see page.tsx). */
export function EvidenceTag({ number, className = "" }: { number: number; className?: string }) {
  return (
    <span
      className={`grid size-6 shrink-0 place-items-center rounded-full bg-tag text-xs font-bold text-tag-ink ${className}`}
    >
      {number}
    </span>
  );
}

export default function FindingsList({ findings }: { findings: Finding[] }) {
  if (findings.length === 0) {
    return (
      <p className="border-t border-line pt-4 text-sm leading-relaxed text-muted">
        No analysis tools are connected yet, so there are no findings. They will appear here as the tools are
        added.
      </p>
    );
  }

  return (
    <ol className="flex flex-col">
      {findings.map((finding, index) => {
        const severity = SEVERITY[finding.severity];
        return (
          <li key={`${finding.tool}-${index}`} className="grid grid-cols-[1.5rem_1fr] gap-3 border-t border-line py-3">
            <EvidenceTag number={index + 1} />
            <div>
              <h3 className="text-sm font-semibold">
                {finding.title} <span className={`ml-1 font-semibold ${severity.classes}`}>{severity.label}</span>
              </h3>
              <p className="mt-0.5 text-sm leading-relaxed text-muted">{finding.detail}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
