/**
 * ElaPanel.tsx  -  details of Error Level Analysis (the ELA tab).
 *
 * WHAT IT DOES:
 *   The ELA picture itself is shown in the image area above (with the
 *   Original <-> ELA slider). This panel explains the numbers: re-save
 *   quality, biggest and average change, each hotspot with its marker
 *   number, and an honest "how to read this" note (edges light up too).
 */

import { EvidenceTag } from "@/components/report/FindingsList";
import type { AnalysisResult } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

export default function ElaPanel({ result }: { result: AnalysisResult }) {
  const ela = result.ela;
  const intro =
    "Re-saves the image at a known JPEG quality and shows how much each part changed. Edited areas often change by a different amount from the rest of the photo.";

  if (!ela?.applicable) {
    return (
      <ToolPanel title="Error level analysis" intro={intro}>
        <NotApplicable reason="The image could not be re-saved for error level analysis." />
      </ToolPanel>
    );
  }

  // Marker numbers = position of each ELA finding in the full findings list.
  const hotspotFindings = result.findings
    .map((finding, index) => ({ finding, number: index + 1 }))
    .filter(({ finding }) => finding.tool === "ela" && finding.evidence?.marker);

  return (
    <ToolPanel title="Error level analysis" intro={intro}>
      <dl className="grid grid-cols-4 gap-x-8">
        <Stat label="Re-saved at quality" value={ela.resave_quality} />
        <Stat label="Biggest change" value={`${ela.max_error} / 255`} />
        <Stat label="Average change" value={ela.mean_error} />
        <Stat label="Analysed size" value={`${ela.analysed_width} × ${ela.analysed_height}${ela.downscaled ? " (scaled down)" : ""}`} />
      </dl>

      <h3 className="mt-8 font-display text-lg font-bold">Areas that stand out</h3>
      {hotspotFindings.length === 0 ? (
        <p className="mt-2 text-sm text-muted">No area stands out from the rest of the image.</p>
      ) : (
        <ul className="mt-3 divide-y divide-line border-y border-line">
          {hotspotFindings.map(({ finding, number }) => {
            const marker = finding.evidence?.marker as { x: number; y: number };
            return (
              <li key={number} className="flex items-center gap-4 py-3 text-sm">
                <EvidenceTag number={number} />
                <span className="font-semibold text-ink">{finding.title}</span>
                <span className="text-muted">
                  at {Math.round(marker.x * 100)}% across, {Math.round(marker.y * 100)}% down
                </span>
                <span className="ml-auto text-muted">strength {String(finding.evidence?.strength ?? "")}</span>
              </li>
            );
          })}
        </ul>
      )}

      <HowToRead>
        Drag the slider above to compare. In the ELA picture, bright means &ldquo;changed a lot when re-saved&rdquo;.
        Look for an area that is much brighter or darker than similar areas: a pasted object next to the same kind
        of background, for example. Sharp edges, text and fine texture are naturally bright, so a bright edge on
        its own is not proof of editing.
      </HowToRead>
    </ToolPanel>
  );
}
