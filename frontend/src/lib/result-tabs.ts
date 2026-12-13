/**
 * result-tabs.ts  -  the tabs of the results screen, in ONE place.
 *
 * WHAT IT DOES:
 *   Lists every tab (in order) and which backend tool's findings belong to
 *   it. The sub-navbar, the Overview cards and the findings column all use
 *   this list, so adding a Phase 3 tool later = one new line here.
 */

import type { AnalysisResult } from "@/types/api";

export type TabId =
  | "overview"
  | "metadata"
  | "device"
  | "location"
  | "text"
  | "search"
  | "compare"
  | "thumbnail"
  | "ela"
  | "noise"
  | "copymove"
  | "jpeg"
  | "ghosts"
  | "histogram"
  | "colours"
  | "gradient"
  | "pca"
  | "strings"
  | "hidden"
  | "stego"
  | "hashes";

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
  // Device facts (endoflife.date, NVD): descriptions only, they never add
  // findings. "device-facts" is a tool name no finding uses, so the tab gets
  // an Overview card with its own one-line summary.
  {
    id: "device",
    label: "Device",
    tool: "device-facts",
    notApplicable: (r) =>
      r.device_support === undefined && r.device_cves === undefined
        ? "This server does not check devices yet."
        : r.device_support?.status === "skipped" && !r.device_software
          ? "The photo names no phone and states no software version, so there is nothing to look up."
          : null,
  },
  {
    id: "location",
    label: "Location",
    tool: "gps",
    notApplicable: (r) => (r.gps?.has_gps_block ? null : "This photo carries no GPS location."),
  },
  {
    id: "text",
    label: "Text",
    tool: "ocr",
    notApplicable: (r) =>
      !r.ocr || r.ocr.status === "unavailable" || r.ocr.status === "disabled"
        ? (r.ocr?.message ?? "Text reading is not available on this server.")
        : null,
  },
  // Reverse image search: no backend tool, no findings, always available.
  { id: "search", label: "Web search", tool: null },
  // Compare with a second image the user uploads: no findings, always there.
  { id: "compare", label: "Compare", tool: null },
  {
    id: "thumbnail",
    label: "Thumbnail",
    tool: "thumbnail",
    notApplicable: (r) =>
      r.thumbnail?.has_thumbnail
        ? null
        : "This file carries no preview picture in its EXIF. Many phones, apps and websites leave it out, so that alone is not suspicious.",
  },
  {
    id: "ela",
    label: "ELA",
    tool: "ela",
    notApplicable: (r) => (r.ela?.applicable ? null : "The image could not be re-saved for error level analysis."),
  },
  {
    id: "noise",
    label: "Noise",
    tool: "noise",
    notApplicable: (r) => (r.noise?.applicable ? null : "The image is too small or could not be read for the grain check."),
  },
  {
    id: "copymove",
    label: "Copy-move",
    tool: "copy-move",
    notApplicable: (r) =>
      r.copy_move?.applicable ? null : "The image is too small or could not be read for the copy-move check.",
  },
  {
    id: "jpeg",
    label: "JPEG quality",
    tool: "jpeg-quality",
    notApplicable: (r) => (r.jpeg_quality?.is_jpeg ? null : `This is a ${r.file.format ?? "non-JPEG"} file, so it has no JPEG compression tables.`),
  },
  {
    id: "ghosts",
    label: "JPEG ghosts",
    tool: "jpeg-ghost",
    notApplicable: (r) =>
      r.jpeg_ghost?.applicable
        ? null
        : r.jpeg_quality?.is_jpeg
          ? "The image is too small or could not be read for the JPEG ghost check."
          : `This is a ${r.file.format ?? "non-JPEG"} file, so it carries no JPEG saving history to read.`,
  },
  {
    id: "histogram",
    label: "Histogram",
    tool: "histogram",
    notApplicable: (r) => (r.histogram?.applicable ? null : "The image is too small or could not be read for the histogram."),
  },
  // Views made in the browser (level sweep, channels, HSV): no backend
  // tool, no findings, always available.
  { id: "colours", label: "Colours", tool: null },
  {
    id: "gradient",
    label: "Gradient",
    tool: "gradient",
    notApplicable: (r) =>
      r.luminance_gradient?.applicable ? null : "The image is too small or could not be read for the light direction view.",
  },
  {
    id: "pca",
    label: "PCA",
    tool: "pca",
    notApplicable: (r) =>
      !r.pca?.applicable
        ? "The image is too small or could not be read for the colour components."
        : r.pca.components.length === 0
          ? "The image is a single flat colour, so there is nothing to split into components."
          : null,
  },
  { id: "strings", label: "Strings", tool: "strings" },
  // Never "not applicable": its tab always gives a clear answer for the
  // image ("no hidden pixels, because...") plus a hands-on example.
  { id: "hidden", label: "Hidden pixels", tool: "hidden-pixels" },
  {
    id: "stego",
    label: "Hidden bits",
    tool: "stego",
    // The bit planes are drawn for every image, but the tests only run on
    // lossless 8-bit files.
    notApplicable: (r) => (r.stego?.applicable ? null : r.stego?.reason || "The image could not be read for this check."),
  },
  { id: "hashes", label: "Hashes", tool: "digest" },
];

/** Which tab shows the findings of a given backend tool. */
export function tabForTool(tool: string): TabId {
  // The phone-date check, app traces and Content Credentials are shown with
  // the metadata.
  if (tool === "device" || tool === "service" || tool === "c2pa") return "metadata";
  return TABS.find((tab) => tab.tool === tool)?.id ?? "overview";
}
