/**
 * result-tabs.ts  -  the tabs of the results screen, in ONE place.
 *
 * WHAT IT DOES:
 *   Lists every tab (in order) and which backend tool's findings belong to
 *   it. The sub-navbar, the Overview cards and the findings column all use
 *   this list, so adding a Phase 3 tool later = one new line here.
 */

import type { AnalysisResult } from "@/types/api";

export type TabId = "overview" | "metadata" | "ela" | "jpeg" | "strings" | "hidden" | "hashes";

export interface TabInfo {
  id: TabId;
  label: string;
  /** The `tool` name the backend writes on this tab's findings. */
  tool: string | null;
  /** Returns a reason when the tool does not apply to this image. */
  notApplicable?: (result: AnalysisResult) => string | null;
}

export const TABS: TabInfo[] = [
  { id: "overview", label: "Overview", tool: null },
  { id: "metadata", label: "Metadata", tool: "metadata" },
  {
    id: "ela",
    label: "ELA",
    tool: "ela",
    notApplicable: (r) => (r.ela?.applicable ? null : "The image could not be re-saved for error level analysis."),
  },
  {
    id: "jpeg",
    label: "JPEG quality",
    tool: "jpeg-quality",
    notApplicable: (r) => (r.jpeg_quality?.is_jpeg ? null : `This is a ${r.file.format ?? "non-JPEG"} file, so it has no JPEG compression tables.`),
  },
  { id: "strings", label: "Strings", tool: "strings" },
  {
    id: "hidden",
    label: "Hidden pixels",
    tool: "hidden-pixels",
    notApplicable: (r) =>
      r.hidden_pixels?.has_transparency ? null : "This image has no transparency, so nothing can hide under invisible pixels.",
  },
  { id: "hashes", label: "Hashes", tool: "digest" },
];

/** Which tab shows the findings of a given backend tool. */
export function tabForTool(tool: string): TabId {
  return TABS.find((tab) => tab.tool === tool)?.id ?? "overview";
}
