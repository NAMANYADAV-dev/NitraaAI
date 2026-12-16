/**
 * report-data.ts  -  the IMPORTANT parts of a result, for the PDF and JSON report.
 *
 * WHAT IT DOES:
 *   `buildReport(result, options)` picks what a reader needs to decide about
 *   the image, and leaves out the rest (the pictures of each check, raw tag
 *   tables, full bug lists, text dumps). Both downloads use it, so the PDF
 *   and the JSON always say the same thing:
 *
 *     file      name, size, type, dimensions and all hashes
 *     verdict   word, risk score, what it means, what decided it, and the
 *               confidence (how far to trust it; never changes the verdict)
 *     sections  the score by section (File & metadata, Edit detection ...),
 *               each 0-100, with how many checks ran and its reasons
 *     findings  every finding, numbered like the tags on the image
 *     facts     camera, date taken, location, phone security, hidden data,
 *               chat-app traces
 *     limits    checks that could not run on this file, and the reminder
 *               that this is not proof
 *
 *   Only FACTS read from the file or from public lists are used. The AI
 *   phone lookup is left out (it is a guess).
 *
 * INCLUDE LOCATION:
 *   A GPS position can show where someone lives. With includeLocation off,
 *   the report has no position or address: the location facts say "left
 *   out", the GPS tool's findings are dropped, positions written in other
 *   findings' text ("Taken at 28.61, 77.20") are replaced, and location
 *   values in their evidence are removed.
 *
 *   Everything here runs in the browser: the image is never sent anywhere.
 */

import { deviceName } from "@/lib/format";
import { getMarker, getOtherCopy, type Marker } from "@/lib/markers";
import { TABS, tabForTool } from "@/lib/result-tabs";
import { SEVERITY } from "@/lib/severity";
import { VERDICT } from "@/lib/verdict";
import { CONFIDENCE } from "@/lib/confidence";
import type { AnalysisResult, ConfidenceLevel, Finding, Severity } from "@/types/api";

/** Names this report layout, so a program reading the JSON knows what to expect. */
export const REPORT_FORMAT = "netraai-report/1";

export interface ReportOptions {
  includeLocation: boolean;
}

export interface ReportFinding {
  /** The same number as the tag on the image and on the results screen. */
  number: number;
  tool: string;
  severity: Severity;
  severity_label: string;
  title: string;
  detail: string;
  /** Where on the image (0-1 fractions), when the tool says. */
  marker: Marker | null;
  other_copy: Marker | null;
  evidence: Record<string, unknown> | null;
}

/** One Σ section of the score engine, for the report. */
export interface ReportSection {
  id: string;
  name: string;
  /** 0-100: how worried this section alone is. */
  score: number;
  /** Checks of this section that ran; null = unknown or none built yet. */
  checks_ran: number | null;
  checks_total: number;
  reasons: string[];
}

export interface ReportConfidence {
  level: ConfidenceLevel;
  label: string;
  /** 0-1 */
  value: number;
  meaning: string;
  /** 0-1 share of checks that ran; null = unknown. */
  checks_ran: number | null;
  /** 0-1: how much this file lets the checks see. */
  reliability: number;
  reliability_notes: string[];
  /** 0-1: do the sections point the same way? */
  agreement: number;
}

export interface ReportFact {
  label: string;
  value: string;
}

export interface ReportData {
  format: string;
  generated_at: string;
  analysed_at: string;
  location_included: boolean;
  file: {
    name: string;
    size_bytes: number;
    type: string;
    width: number | null;
    height: number | null;
    sha256: string;
    sha1: string | null;
    md5: string | null;
  };
  verdict: {
    value: AnalysisResult["verdict"];
    label: string;
    risk_score: number;
    meaning: string;
    decided_by: string[];
    /** null when the server did not send a score breakdown (older servers). */
    confidence: ReportConfidence | null;
  };
  /** Score by section; empty when the server did not send one. */
  sections: ReportSection[];
  findings: ReportFinding[];
  /** Camera, date, location, phone security, hidden data, chat apps. */
  facts: ReportFact[];
  /** Phone security in numbers (JSON only keeps the counts, not the lists). */
  device_security: {
    support_status: string | null;
    phone: string | null;
    phone_updates: string | null;
    software: string | null;
    software_updates: string | null;
    known_bugs: number | null;
    bugs_by_severity: Record<string, number> | null;
    used_in_attacks: number | null;
    /** Google Gemini's plain-words summary and advice (old phones only). AI, not a fact. */
    ai_explanation: { summary: string | null; advice: string | null; source: string } | null;
  };
  location: {
    latitude: number;
    longitude: number;
    address: string | null;
    map_url: string | null;
  } | null;
  /** Checks that could not run on this file, with the reason. */
  not_applicable: ReportFact[];
  limits: string[];
}

/** "28.61234, 77.20901" (decimal latitude, longitude) inside a finding's text. */
const COORDINATES = /-?\d{1,3}\.\d+\s*,\s*-?\d{1,3}\.\d+/g;

/** A finding's text with any written position replaced. */
function hidePosition(text: string): string {
  return text.replace(COORDINATES, "[location left out]");
}

/** Keys that hold a position or address; removed when location is left out. */
const LOCATION_KEY = /lat|lon|gps|address|place|road|city|postcode|country|osm|map/i;

function withoutLocation(evidence: Record<string, unknown> | null): Record<string, unknown> | null {
  if (!evidence) return null;
  const kept = Object.entries(evidence).filter(([key]) => !LOCATION_KEY.test(key));
  return kept.length ? Object.fromEntries(kept) : null;
}

/** "2026-10-02 16:36:34" or an ISO date -> as written, trimmed. */
function clean(text: string | null | undefined): string | null {
  const value = text?.trim();
  return value ? value : null;
}

function updatesText(status: "yes" | "ended" | "unknown" | string, until: string | null): string {
  if (status === "yes") return until ? `Still supported (until ${until})` : "Still supported";
  if (status === "ended") return until ? `Ended on ${until}` : "Ended";
  return "Unknown";
}

export function buildReport(result: AnalysisResult, options: ReportOptions): ReportData {
  const { includeLocation } = options;
  const verdict = VERDICT[result.verdict];
  const meta = result.metadata;

  // ---- Findings: keep every finding's original number ----------------------
  const findings: ReportFinding[] = result.findings.flatMap((finding: Finding, index) => {
    if (!includeLocation && finding.tool === "gps") return [];
    return [
      {
        number: index + 1,
        tool: finding.tool,
        severity: finding.severity,
        severity_label: SEVERITY[finding.severity].label,
        title: includeLocation ? finding.title : hidePosition(finding.title),
        detail: includeLocation ? finding.detail : hidePosition(finding.detail),
        marker: getMarker(finding),
        other_copy: getOtherCopy(finding),
        evidence: includeLocation ? finding.evidence : withoutLocation(finding.evidence),
      },
    ];
  });

  // ---- Score by section and confidence (score engine) ----------------------------
  // With location left out, the Location section keeps its score but not its
  // reasons: GPS finding titles can hold a position.
  const breakdown = result.score_breakdown ?? null;
  const sections: ReportSection[] = (breakdown?.sections ?? []).map((section) => ({
    id: section.id,
    name: section.name,
    score: section.score,
    checks_ran: section.coverage === null || section.tools_total === 0 ? null : section.tools_ran.length,
    checks_total: section.tools_total,
    reasons:
      !includeLocation && section.id === "location"
        ? section.reasons.length
          ? ["Left out with the location"]
          : []
        : section.reasons.map((reason) => (includeLocation ? reason : hidePosition(reason))),
  }));
  const confidence: ReportConfidence | null = breakdown
    ? {
        level: breakdown.confidence_level,
        label: `${CONFIDENCE[breakdown.confidence_level].label} confidence`,
        value: breakdown.confidence,
        meaning: CONFIDENCE[breakdown.confidence_level].meaning,
        checks_ran: breakdown.coverage,
        reliability: breakdown.reliability,
        reliability_notes: breakdown.reliability_notes,
        agreement: breakdown.agreement,
      }
    : null;

  // ---- Location -----------------------------------------------------------------
  const gps = result.gps;
  const hasPosition = gps?.latitude != null && gps?.longitude != null;
  const address = gps?.address?.status === "found" ? clean(gps.address.display_name) : null;
  const location =
    includeLocation && hasPosition && gps
      ? { latitude: gps.latitude as number, longitude: gps.longitude as number, address, map_url: gps.map_url }
      : null;

  // ---- Phone security (facts from endoflife.date and NVD) --------------------
  const support = result.device_support ?? null;
  const cves = result.device_cves ?? null;
  const vulns = result.device_vulns ?? null;
  const cvesFound = cves?.status === "found" || cves?.status === "none";
  const deviceSecurity: ReportData["device_security"] = {
    support_status: support?.status ?? null,
    phone: support?.device?.name ?? null,
    phone_updates: support?.device ? updatesText(support.device.security_updates, support.device.security_until) : null,
    software: support?.software?.name ?? null,
    software_updates: support?.software ? updatesText(support.software.security_updates, support.software.security_until) : null,
    known_bugs: cvesFound ? cves.total : null,
    bugs_by_severity: cvesFound ? (cves.by_severity as Record<string, number>) : null,
    used_in_attacks: cvesFound ? cves.exploited_count : null,
    ai_explanation:
      vulns?.status === "found"
        ? { summary: clean(vulns.summary), advice: clean(vulns.advice), source: vulns.source }
        : null,
  };

  // ---- Key facts, in reading order ----------------------------------------------
  const facts: ReportFact[] = [];
  const camera = deviceName(meta?.camera_make, meta?.camera_model);
  facts.push({ label: "Camera or phone", value: camera || "Not named in the file" });
  facts.push({ label: "Date taken (camera clock)", value: clean(meta?.taken_at) ?? "Not stated in the file" });
  if (clean(meta?.software)) facts.push({ label: "Saved by", value: clean(meta?.software) as string });

  if (!includeLocation) {
    facts.push({ label: "Location", value: hasPosition ? "Left out of this report on purpose" : "No GPS position in the file" });
  } else if (location) {
    facts.push({ label: "GPS position", value: `${location.latitude.toFixed(5)}, ${location.longitude.toFixed(5)}` });
    if (address) facts.push({ label: "Address (OpenStreetMap)", value: address });
  } else {
    facts.push({ label: "Location", value: "No GPS position in the file" });
  }

  if (deviceSecurity.phone_updates) facts.push({ label: `Updates for the ${deviceSecurity.phone}`, value: deviceSecurity.phone_updates });
  if (deviceSecurity.software_updates)
    facts.push({ label: `Updates for ${deviceSecurity.software}`, value: deviceSecurity.software_updates });
  if (deviceSecurity.known_bugs !== null && cves) {
    facts.push({
      label: `Known security bugs in ${cves.os === "android" ? "Android" : cves.os === "ipados" ? "iPadOS" : "iOS"} ${cves.version ?? ""}`.trim(),
      value: `${deviceSecurity.known_bugs}, of which ${deviceSecurity.used_in_attacks} used in real attacks (NVD, CISA)`,
    });
  }
  if (deviceSecurity.ai_explanation?.advice)
    facts.push({ label: "What to do about the phone (AI explanation, Google Gemini)", value: deviceSecurity.ai_explanation.advice });

  const strings = result.strings;
  const hidden: string[] = [];
  if (strings?.hidden_payloads.length) hidden.push(`${strings.hidden_payloads.length} file(s) or script(s) inside the metadata`);
  if (strings && strings.bytes_after_end > 0)
    hidden.push(
      `${strings.bytes_after_end} bytes after the end of the image${strings.trailer?.recognised ? " (known phone data)" : ""}`,
    );
  if (result.stego?.findings.some((f) => f.severity !== "info")) hidden.push("Signs of data in the lowest pixel bits");
  if (result.hidden_pixels?.findings.some((f) => f.severity !== "info")) hidden.push("Content in invisible pixels");
  facts.push({ label: "Hidden data", value: hidden.length ? hidden.join("; ") : "None found" });

  const service = result.service;
  facts.push({
    label: "Chat or social app traces",
    value: service?.service
      ? `${service.service} (from ${service.clues.map((c) => c.kind).join(", ") || "its traces"})`
      : service?.possible.length
        ? `Possibly ${service.possible.join(" or ")} (a pattern only)`
        : "None found",
  });

  // ---- Checks that could not run ---------------------------------------------------
  const notApplicable: ReportFact[] = TABS.flatMap((tab) => {
    const reason = tab.notApplicable?.(result) ?? null;
    if (!reason) return [];
    if (!includeLocation && tab.id === "location") return [];
    return [{ label: tab.label, value: reason }];
  });

  return {
    format: REPORT_FORMAT,
    generated_at: new Date().toISOString(),
    analysed_at: result.analyzed_at,
    location_included: includeLocation,
    file: {
      name: result.file.filename,
      size_bytes: result.file.size_bytes,
      type: result.file.mime_type,
      width: result.file.width,
      height: result.file.height,
      sha256: result.file.sha256,
      sha1: result.digest?.sha1 ?? null,
      md5: result.digest?.md5 ?? null,
    },
    verdict: {
      value: result.verdict,
      label: verdict.label,
      risk_score: result.risk_score,
      meaning: result.verdict_summary ?? verdict.meaning,
      decided_by: result.verdict_reasons ?? [],
      confidence,
    },
    sections,
    findings,
    facts,
    device_security: deviceSecurity,
    location,
    not_applicable: notApplicable,
    limits: [
      "This report describes what the checks found. It is not proof that the image is real or fake.",
      "Confidence says how far to trust the result (checks that ran, how much the file shows, agreement). It never changes the verdict or the score.",
      "Facts about the phone come from public lists (endoflife.date, NVD, CISA) and never change the risk score.",
      "AI answers (place guess, phone lookup) are not part of this report.",
      "The image was analysed in memory and was not saved by NetraAI.",
    ],
  };
}

/** Which main tab a finding belongs to, for grouping in the PDF. */
export function findingTab(finding: ReportFinding): string {
  const id = tabForTool(finding.tool);
  return TABS.find((tab) => tab.id === id)?.label ?? "Overview";
}

/** A safe file name for the downloads: "netraai-report-<name>-<sha8>". */
export function reportFileName(report: ReportData, extension: "pdf" | "json"): string {
  const base = report.file.name.replace(/\.[^.]+$/, "").replace(/[^a-z0-9_-]+/gi, "-").replace(/^-+|-+$/g, "").slice(0, 40);
  return `netraai-report-${base || "image"}-${report.file.sha256.slice(0, 8)}.${extension}`;
}
