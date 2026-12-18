/**
 * OverviewPanel.tsx  -  the first main tab: the whole case at a glance.
 *
 * WHAT IT DOES:
 *   1. What the verdict means, and which findings decided it.
 *   1b. The score by section, and how far to trust it (ScoreBreakdown).
 *   2. The real findings (low and up), numbered like the tags on the image;
 *      the Info notes folded into one "N notes, nothing suspicious" line
 *      (changed 2026-12-18: the full list was too long to read). Click one
 *      to open the check that found it.
 *   3. One card per main tab (Camera & file, Edits, Hidden data, Location):
 *      its question, and one row per check with its most serious finding
 *      (or a calm one-line summary). Click a row to open that check.
 */

import FindingsList from "@/components/report/FindingsList";
import ScoreBreakdown from "@/components/results/ScoreBreakdown";
import { SEVERITY, worstSeverity } from "@/lib/severity";
import { GROUPS, tabForTool, tabInfo, type TabId } from "@/lib/result-tabs";
import type { AnalysisResult, Finding } from "@/types/api";

import { ToolPanel } from "./PanelParts";

/** One line that sums up a tool when it has no findings worth showing. */
function quietSummary(id: TabId, r: AnalysisResult): string {
  switch (id) {
    case "location": {
      const gps = r.gps;
      if (!gps?.has_gps_block) return "No GPS location";
      if (gps.latitude === null) return "GPS block without a position";
      const where = gps.address?.status === "found" ? (gps.address.city ?? gps.address.country) : null;
      const clocks = gps.clocks_agree === false ? " · clocks disagree" : "";
      return `${where ? `Near ${where}` : "GPS position found"}${clocks}`;
    }
    case "text": {
      const ocr = r.ocr;
      if (!ocr || ocr.status === "unavailable" || ocr.status === "disabled") return "Text reading not available";
      if (ocr.status === "failed") return "Text could not be read";
      if (ocr.status === "no_text") return "No readable text";
      const n = ocr.lines.length;
      return `${n} line${n === 1 ? "" : "s"} of text${ocr.scripts.length ? ` (${ocr.scripts.join(", ")})` : ""}`;
    }
    case "device": {
      const phone = r.device_support?.device;
      const software = r.device_support?.software;
      const cves = r.device_cves;
      const parts: string[] = [];
      if (phone) parts.push(`${phone.name}: updates ${phone.security_updates === "ended" ? "ended" : phone.security_updates === "yes" ? "ongoing" : "unknown"}`);
      if (software) parts.push(`${software.name}: updates ${software.security_updates === "ended" ? "ended" : software.security_updates === "yes" ? "ongoing" : "unknown"}`);
      if (cves?.status === "found") {
        parts.push(`${cves.total} known bugs${cves.exploited_count ? ` (${cves.exploited_count} used in attacks)` : ""}`);
      }
      if (parts.length) return parts.join(" · ");
      return r.device_software ? "Could not check right now" : "Phone not on the public lists";
    }
    case "metadata":
      return r.metadata?.has_exif ? `${Object.keys(r.metadata.tags).length} metadata tags` : "No camera metadata";
    case "thumbnail":
      return !r.thumbnail?.has_thumbnail
        ? "No EXIF preview"
        : r.thumbnail.compared
          ? "Preview matches the picture"
          : "Preview could not be compared";
    case "ela":
      return r.ela?.hotspots.length ? `${r.ela.hotspots.length} area(s) stand out` : "No area stands out";
    case "noise":
      return !r.noise?.applicable
        ? "Not checked"
        : r.noise.hotspots.length
          ? `${r.noise.hotspots.length} smooth area(s)`
          : "Grain is even";
    case "copymove":
      return !r.copy_move?.applicable
        ? "Not checked"
        : r.copy_move.clones.length
          ? `${r.copy_move.clones.length} copied area(s)`
          : r.copy_move.pattern_detected
            ? "Repeating pattern, nothing copied"
            : "No copied areas";
    case "ghosts":
      return !r.jpeg_ghost?.applicable
        ? "Not checked"
        : r.jpeg_ghost.areas.length
          ? `${r.jpeg_ghost.areas.length} area(s) with a different history`
          : r.jpeg_ghost.earlier_quality !== null
            ? `Saved before at about quality ${r.jpeg_ghost.earlier_quality}`
            : "One JPEG history";
    case "histogram":
      return !r.histogram?.applicable
        ? "Not checked"
        : r.histogram.photo_like === false
          ? "Not a photo"
          : r.histogram.combed
            ? "Comb of a brightness edit"
            : r.histogram.comb_visible
              ? "Smooth"
              : "JPEG hides the comb";
    case "pca":
      return !r.pca?.applicable || r.pca.components.length === 0
        ? "Not checked"
        : r.pca.grey_like
          ? "Almost no colour to split"
          : "Colour components (look, no verdict)";
    case "gradient":
      return r.luminance_gradient?.applicable ? "Light direction view (look, no verdict)" : "Not checked";
    case "jpeg":
      return r.jpeg_quality?.estimated_quality ? `Quality ${r.jpeg_quality.estimated_quality}` : "Not a JPEG";
    case "strings":
      return `${r.strings?.total_found ?? 0} text strings found`;
    case "stego":
      // A JPEG: the Frequency engine tests its stored numbers instead.
      if (!r.stego?.applicable && r.stego_frequency?.applicable)
        return r.stego_frequency.jsteg_share > 0
          ? `JPEG numbers evened out in ${Math.round(r.stego_frequency.jsteg_share * 100)}%`
          : "JPEG numbers look normal";
      return !r.stego?.applicable
        ? "Not checked"
        : r.stego.findings[0]?.severity === "info"
          ? `No hidden bits (RS ${Math.round(r.stego.rs_estimate * 100)}%)`
          : `RS estimate ${Math.round(r.stego.rs_estimate * 100)}%`;
    case "hidden":
      return r.hidden_pixels?.hidden_content ? "Hidden pixels found" : "No hidden pixels";
    case "hashes":
      return `SHA-256 ${r.file.sha256.slice(0, 12)}…`;
    case "search":
      return "Find where else this image is online";
    case "colours":
      return "Level sweep, colour channels and HSV views";
    default:
      return "";
  }
}

interface OverviewPanelProps {
  result: AnalysisResult;
  /** One sentence on what the verdict means. */
  meaning: string;
  /** A finding's number in the full list (the same as its tag on the image). */
  numberOf: (finding: Finding) => number;
  onOpen: (tab: TabId) => void;
  onFinding: (finding: Finding) => void;
}

export default function OverviewPanel({ result, meaning, numberOf, onOpen, onFinding }: OverviewPanelProps) {
  // Real findings open; Info notes folded (see the Findings section below).
  const evidence = result.findings.filter((f) => f.severity !== "info");
  const notes = result.findings.filter((f) => f.severity === "info");

  return (
    <ToolPanel title="Overview" intro={meaning}>
      {/* ---------- 1. What decided the verdict ---------- */}
      {result.verdict_reasons?.length > 0 && (
        <div className="rounded-md border border-line bg-paper px-4 py-3 text-sm">
          <p className="font-semibold text-ink">Decided by</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">
            {result.verdict_reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </div>
      )}

      {/* ---------- 1b. Score by section + confidence (older servers: none) ---------- */}
      {result.score_breakdown && <ScoreBreakdown breakdown={result.score_breakdown} />}

      {/* ---------- 2. Every finding ---------- */}
      {/* Real findings (low and up) open; Info notes folded into one line:
          they say "checked, nothing here" or "view ready", which most people
          do not need. Numbers stay the same, so the tags on the image match.
          The PDF / JSON report still lists every finding. */}
      <section aria-label="Findings" className="mt-8">
        <h3 className="flex items-baseline justify-between pb-2 font-display text-lg font-bold">
          Findings
          <span className="text-sm font-normal text-muted">{evidence.length}</span>
        </h3>
        {evidence.length > 0 ? (
          <FindingsList findings={evidence} numberOf={numberOf} onSelect={onFinding} />
        ) : (
          <p className="flex items-center gap-2 border-t border-line pt-4 text-sm font-semibold text-ok">
            <span aria-hidden>✓</span> No warning signs found
          </p>
        )}
        {notes.length > 0 && (
          <details className="mt-2 border-t border-line pt-3 text-sm">
            <summary className="cursor-pointer select-none font-semibold text-muted hover:text-ink">
              {notes.length} {notes.length === 1 ? "note" : "notes"}, nothing suspicious
            </summary>
            <div className="mt-2">
              <FindingsList compact findings={notes} numberOf={numberOf} onSelect={onFinding} />
            </div>
          </details>
        )}
      </section>

      {/* ---------- 3. The checks, by main tab ---------- */}
      <h3 className="mt-10 font-display text-lg font-bold">The checks</h3>
      <ul className="mt-3 space-y-4">
        {GROUPS.filter((group) => group.id !== "overview" && group.id !== "compare").map((group) => {
          const worst = worstSeverity(result.findings.filter((f) => group.tabs.includes(tabForTool(f.tool))));
          return (
            <li key={group.id} className="rounded-md border border-line">
              <div className="px-4 pb-2 pt-3.5">
                <p className="flex items-center gap-2 font-display text-[15px] font-bold">
                  {worst && worst !== "info" && <span aria-hidden className={`size-2 rounded-full ${SEVERITY[worst].dot}`} />}
                  {group.label}
                </p>
                <p className="text-sm text-muted">{group.question}</p>
              </div>
              <ul>
                {group.tabs.map((id) => {
                  const view = tabInfo(id);
                  const findings = result.findings.filter((f) => tabForTool(f.tool) === id);
                  const viewWorst = worstSeverity(findings);
                  const headline = findings.find((f) => f.severity === viewWorst && viewWorst !== "info");
                  const reason = view.notApplicable?.(result) ?? null;
                  return (
                    <li key={id} className="border-t border-line">
                      <button
                        type="button"
                        onClick={() => onOpen(id)}
                        className="grid w-full grid-cols-[8.5rem_1fr] items-baseline gap-3 px-4 py-2.5 text-left text-sm transition-colors hover:bg-iris-soft/50"
                      >
                        <span className="font-semibold text-ink">{view.label}</span>
                        <span className="text-muted">
                          {reason ? (
                            "Not applicable to this file"
                          ) : headline ? (
                            <>
                              <span className="font-semibold text-ink">{headline.title}</span>{" "}
                              <span className={`font-semibold ${SEVERITY[headline.severity].text}`}>
                                {SEVERITY[headline.severity].label}
                              </span>
                            </>
                          ) : (
                            quietSummary(id, result) || "Nothing stands out"
                          )}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </li>
          );
        })}
      </ul>
    </ToolPanel>
  );
}
