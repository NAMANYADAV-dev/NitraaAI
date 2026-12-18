/**
 * result-tabs.ts  -  the tabs of the results screen, in ONE place.
 *
 * WHAT IT DOES:
 *   TABS lists every tool view (in order) and which backend tool's findings
 *   belong to it. GROUPS puts those views under six main tabs, so the
 *   results screen shows six plain questions instead of 22 tool names:
 *
 *     Overview       the verdict and every finding
 *     Camera & file  Metadata, Device, Thumbnail, JPEG quality, Hashes
 *     Edits          Heatmap, ELA, Noise, Copy-move, JPEG ghosts, Gradient,
 *                    PCA, Histogram, Colours
 *     Hidden data    Strings, Hidden pixels, Hidden bits
 *     Location       Location, Text, Web search
 *     Compare        compare with a second image
 *
 *   A main tab with more than one view shows them as sub-tabs. Adding a
 *   tool later = one line in TABS and its id in one group.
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
  | "heatmap"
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
  // Phase 7 forensic heatmap: four edit checks laid on top of each other.
  // It makes no findings of its own ("heatmap" is a tool name no finding
  // uses), so it never shows a count; its answer is in its panel.
  {
    id: "heatmap",
    label: "Heatmap",
    tool: "heatmap",
    notApplicable: (r) =>
      r.heatmap === undefined
        ? "This server does not make a heatmap yet."
        : r.heatmap?.applicable
          ? null
          : "None of the edit checks could read this image area by area.",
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
  { id: "strings", label: "Files & scripts", tool: "strings" },
  // Never "not applicable": its tab always gives a clear answer for the
  // image ("no hidden pixels, because...") plus a hands-on example.
  { id: "hidden", label: "Hidden pixels", tool: "hidden-pixels" },
  {
    id: "stego",
    label: "Hidden bits",
    tool: "stego",
    // The bit planes are drawn for every image. The bit tests run on lossless
    // 8-bit files; for a JPEG the Frequency engine tests its stored numbers.
    notApplicable: (r) =>
      r.stego?.applicable || r.stego_frequency?.applicable
        ? null
        : r.stego?.reason || "The image could not be read for this check.",
  },
  { id: "hashes", label: "Hashes", tool: "digest" },
];

/** Which tab shows the findings of a given backend tool. */
export function tabForTool(tool: string): TabId {
  // The phone-date check, app traces and Content Credentials are shown with
  // the metadata.
  if (tool === "device" || tool === "service" || tool === "c2pa") return "metadata";
  // The steganography engines are shown on the Hidden bits tab.
  if (tool === "stego-pixel" || tool === "stego-statistical" || tool === "stego-frequency") return "stego";
  // The Structure engine (blocks, carved files) sits with Files & scripts.
  if (tool === "stego-structure" || tool === "stego-payload") return "strings";
  // The Metadata engine (data inside the metadata fields) sits there too.
  if (tool === "stego-metadata") return "strings";
  return TABS.find((tab) => tab.tool === tool)?.id ?? "overview";
}

// ---------------------------------------------------------------------------
// The six main tabs
// ---------------------------------------------------------------------------

export type GroupId = "overview" | "file" | "edits" | "hidden" | "place" | "compare";

export interface GroupInfo {
  id: GroupId;
  label: string;
  /** The question this main tab answers, in plain words. */
  question: string;
  /** Its views, in sub-tab order (the first one opens by default). */
  tabs: TabId[];
}

export const GROUPS: GroupInfo[] = [
  { id: "overview", label: "Overview", question: "What did NetraAI find?", tabs: ["overview"] },
  {
    id: "file",
    label: "Camera & file",
    question: "Which camera made it, and what does the file say?",
    tabs: ["metadata", "device", "thumbnail", "jpeg", "hashes"],
  },
  {
    id: "edits",
    label: "Edits",
    question: "Was any part of the picture changed?",
    // The heatmap first: it sums up the four checks after it.
    tabs: ["heatmap", "ela", "noise", "copymove", "ghosts", "gradient", "pca", "histogram", "colours"],
  },
  {
    id: "hidden",
    label: "Hidden data",
    question: "Is anything hidden inside the file?",
    tabs: ["strings", "hidden", "stego"],
  },
  {
    id: "place",
    label: "Location",
    question: "Where was it taken, and where else is it online?",
    tabs: ["location", "text", "search"],
  },
  { id: "compare", label: "Compare", question: "How does it differ from another image?", tabs: ["compare"] },
];

/** The main tab a view belongs to. */
export function groupOf(tab: TabId): GroupInfo {
  return GROUPS.find((group) => group.tabs.includes(tab)) ?? GROUPS[0];
}

/** The tool view's details by id. */
export function tabInfo(tab: TabId): TabInfo {
  return TABS.find((t) => t.id === tab) ?? TABS[0];
}
