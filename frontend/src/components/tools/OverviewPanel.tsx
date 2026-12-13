/**
 * OverviewPanel.tsx  -  the first tab: one summary card per tool.
 *
 * WHAT IT DOES:
 *   For every tool tab, shows a card with the tool's name, its most serious
 *   finding (or a calm one-line summary) and an "Open" button that switches
 *   to that tab. So the user sees the whole case at a glance, then dives in.
 */

import { SEVERITY, worstSeverity } from "@/lib/severity";
import { TABS, type TabId } from "@/lib/result-tabs";
import type { AnalysisResult } from "@/types/api";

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
      return !r.stego?.applicable
        ? "Not checked"
        : r.stego.findings[0]?.severity === "info"
          ? `No hidden bits (RS ${Math.round(r.stego.rs_estimate * 100)}%)`
          : `RS estimate ${Math.round(r.stego.rs_estimate * 100)}%`;
    case "hidden":
      return r.hidden_pixels?.hidden_content ? "Hidden pixels found" : "No hidden pixels";
    case "hashes":
      return `SHA-256 ${r.file.sha256.slice(0, 12)}…`;
    default:
      return "";
  }
}

export default function OverviewPanel({ result, onOpen }: { result: AnalysisResult; onOpen: (tab: TabId) => void }) {
  return (
    <ToolPanel title="Overview" intro="What each check found. Open a check to see its full details and evidence.">
      <ul className="grid grid-cols-2 gap-4">
        {TABS.filter((tab) => tab.tool).map((tab) => {
          const findings = result.findings.filter((f) => f.tool === tab.tool);
          // The most serious finding that is more than plain information.
          const worst = worstSeverity(findings);
          const headline = findings.find((f) => f.severity === worst && worst !== "info");
          const reason = tab.notApplicable?.(result) ?? null;

          return (
            <li key={tab.id} className="flex flex-col justify-between gap-4 rounded-md border border-line p-5">
              <div>
                <p className="flex items-center gap-2 font-display text-[15px] font-bold">
                  {worst && worst !== "info" && <span aria-hidden className={`size-2 rounded-full ${SEVERITY[worst].dot}`} />}
                  {tab.label}
                </p>
                <p className="mt-1.5 text-sm leading-relaxed text-muted">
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
                    quietSummary(tab.id, result)
                  )}
                </p>
              </div>
              <button
                type="button"
                onClick={() => onOpen(tab.id)}
                className="self-start text-sm font-semibold text-iris underline decoration-iris/30 underline-offset-4 hover:decoration-iris"
              >
                Open {tab.label}
              </button>
            </li>
          );
        })}
      </ul>
    </ToolPanel>
  );
}
