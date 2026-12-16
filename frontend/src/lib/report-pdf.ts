/**
 * report-pdf.ts  -  "Download PDF": a short case report, made in the browser.
 *
 * WHAT IT DOES:
 *   Turns the report data (lib/report-data.ts) into an A4 PDF of two to
 *   three pages, with only what matters for a decision:
 *
 *     Page 1  header, file facts and SHA-256, the verdict with its risk
 *             score, its confidence and what decided it, the photo with its
 *             numbered tags, and the IMPORTANT findings (Medium, High,
 *             Critical) explained
 *     Page 2  the score by section (one bar each) and what the confidence
 *             is made of, key facts (camera, date, location, phone security, hidden
 *             data, chat apps), the other findings by title, the checks
 *             that could not run, and the limits of the report
 *
 *   The pictures of each check, raw tag tables and full bug lists stay on
 *   the website.
 *
 * WHY IN THE BROWSER:
 *   NetraAI never saves images. Making the PDF here, from the result already
 *   on screen, means the photo is not sent to the server a second time.
 *   jsPDF is loaded only when someone clicks Download (it is big), so it
 *   does not slow down the page.
 *
 * FONTS:
 *   The PDF uses the built-in Helvetica and Courier, which only know Western
 *   European letters. Other characters (a Hindi file name, for example)
 *   become "?" in the PDF; the JSON download keeps them exactly.
 */

import { reportFileName, type ReportData, type ReportFinding } from "@/lib/report-data";
import { saveFile } from "@/lib/report-json";
import { formatBytes } from "@/lib/format";

// ---- Look (the site's colours) ------------------------------------------------
const INK = "#0e1630";
const MUTED = "#5a6478";
const LINE = "#dde2ec";
const PAPER = "#f7f8fc";
const IRIS = "#0b7a75";
const TAG = "#ff9f1c";
const OK = "#177a41";
const WARN = "#9a5b00";
const BAD = "#c93a2b";

const VERDICT_COLOUR: Record<string, string> = {
  unchecked: MUTED,
  authentic: OK,
  suspicious: WARN,
  manipulated: BAD,
  malicious: BAD,
};
const SEVERITY_COLOUR: Record<string, string> = { info: MUTED, low: IRIS, medium: WARN, high: BAD, critical: BAD };
const CONFIDENCE_COLOUR: Record<string, string> = { high: OK, medium: WARN, low: BAD };

/** Section bar colour: the same lines as the verdict bands (25, 60). */
const sectionColour = (score: number) => (score >= 60 ? BAD : score >= 25 ? WARN : IRIS);
const percent = (share: number) => `${Math.round(share * 100)}%`;

// ---- Page geometry (millimetres, A4) ------------------------------------------
const PAGE_W = 210;
const PAGE_H = 297;
const MARGIN = 16;
const CONTENT_W = PAGE_W - 2 * MARGIN;
const FOOTER_H = 12;

/** Western-European letters the built-in PDF fonts can draw (Windows-1252). */
const CP1252_EXTRA = "€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ";

/** Text the built-in fonts can draw: a few common signs are spelled out,
 *  anything else they do not know becomes "?". */
export function pdfSafe(text: string): string {
  return text
    .replace(/→/g, "->")
    .replace(/←/g, "<-")
    .replace(/≥/g, ">=")
    .replace(/≤/g, "<=")
    .replace(/≈/g, "~")
    .replace(/[​-‏﻿]/g, "")
    .replace(/[^\n\t\x20-\x7e\xa0-\xff]/g, (ch) => (CP1252_EXTRA.includes(ch) ? ch : "?"));
}

/** The photo with its numbered tags drawn on it, as a JPEG for the PDF. */
async function pinnedPhoto(src: string, findings: ReportFinding[]): Promise<{ url: string; w: number; h: number } | null> {
  const image = new Image();
  image.decoding = "async";
  image.src = src;
  try {
    await image.decode();
  } catch {
    return null; // a type this browser cannot draw: the PDF says so instead
  }
  const scale = Math.min(1, 1400 / Math.max(image.naturalWidth, image.naturalHeight));
  const w = Math.max(1, Math.round(image.naturalWidth * scale));
  const h = Math.max(1, Math.round(image.naturalHeight * scale));
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.fillStyle = "#ffffff"; // transparent PNGs get a white background, as in a print
  ctx.fillRect(0, 0, w, h);
  ctx.drawImage(image, 0, 0, w, h);

  // Numbered saffron tags, the same as on the results screen.
  const r = Math.max(11, Math.round(Math.max(w, h) * 0.02));
  ctx.font = `bold ${Math.round(r * 1.05)}px Helvetica, Arial, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const finding of findings) {
    for (const point of [finding.marker, finding.other_copy]) {
      if (!point) continue;
      const x = point.x * w;
      const y = point.y * h;
      ctx.beginPath();
      ctx.arc(x, y, r + r * 0.35, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(255, 159, 28, 0.35)";
      ctx.fill();
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = TAG;
      ctx.fill();
      ctx.fillStyle = INK;
      ctx.fillText(String(finding.number), x, y + 1);
    }
  }
  return { url: canvas.toDataURL("image/jpeg", 0.88), w, h };
}

/** "2026-12-13T10:41:07.123Z" -> "13 Dec 2026, 10:41 UTC". */
function utc(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const day = date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const time = date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
  return `${day}, ${time} UTC`;
}

export async function downloadPdf(report: ReportData, photoSrc: string): Promise<void> {
  const { jsPDF } = await import("jspdf");
  const doc = new jsPDF({ unit: "mm", format: "a4", compress: true });
  doc.setProperties({
    title: pdfSafe(`NetraAI case report: ${report.file.name}`),
    subject: "Image forensics case report",
    creator: "NetraAI",
  });

  let y = MARGIN;

  // ---- Small drawing helpers -------------------------------------------------
  const lineHeight = (size: number) => size * 0.3528 * 1.4;
  const font = (size: number, style: "normal" | "bold" = "normal", colour = INK, family = "helvetica") => {
    doc.setFont(family, style);
    doc.setFontSize(size);
    doc.setTextColor(colour);
  };
  /** Start a new page when `needed` mm do not fit any more. */
  const room = (needed: number) => {
    if (y + needed > PAGE_H - MARGIN - FOOTER_H) {
      doc.addPage();
      y = MARGIN;
    }
  };
  /** Wrapped text; returns nothing, moves y down. */
  const paragraph = (text: string, size: number, opts: { x?: number; width?: number; style?: "normal" | "bold"; colour?: string; family?: string; gap?: number } = {}) => {
    const x = opts.x ?? MARGIN;
    const width = opts.width ?? CONTENT_W;
    font(size, opts.style, opts.colour, opts.family);
    const lines: string[] = doc.splitTextToSize(pdfSafe(text), width);
    for (const line of lines) {
      room(lineHeight(size));
      doc.text(line, x, y + size * 0.3528);
      y += lineHeight(size);
    }
    y += opts.gap ?? 0;
  };
  const heading = (text: string) => {
    room(16);
    y += 4;
    font(13, "bold", INK);
    doc.text(pdfSafe(text), MARGIN, y + 4.6);
    y += 7.5;
    doc.setDrawColor(LINE);
    doc.setLineWidth(0.3);
    doc.line(MARGIN, y, PAGE_W - MARGIN, y);
    y += 3.5;
  };
  /** A label on the left and its value on the right, wrapped. */
  const factRow = (label: string, value: string, mono = false) => {
    const labelW = 52;
    font(9, "bold", MUTED);
    const labelLines: string[] = doc.splitTextToSize(pdfSafe(label), labelW - 3);
    const valueSize = mono ? 8.5 : 9.5; // a whole SHA-256 fits on one line at 8.5
    font(valueSize, "normal", INK, mono ? "courier" : "helvetica");
    const valueLines: string[] = doc.splitTextToSize(pdfSafe(value), CONTENT_W - labelW);
    const h = Math.max(labelLines.length * lineHeight(9), valueLines.length * lineHeight(valueSize)) + 2.4;
    room(h);
    font(9, "bold", MUTED);
    labelLines.forEach((line, i) => doc.text(line, MARGIN, y + 3.4 + i * lineHeight(9)));
    font(valueSize, "normal", INK, mono ? "courier" : "helvetica");
    valueLines.forEach((line, i) => doc.text(line, MARGIN + labelW, y + 3.4 + i * lineHeight(valueSize)));
    y += h;
    doc.setDrawColor(LINE);
    doc.setLineWidth(0.2);
    doc.line(MARGIN, y - 0.8, PAGE_W - MARGIN, y - 0.8);
  };
  /** The saffron numbered circle used for findings. */
  const tag = (n: number, x: number, cy: number) => {
    doc.setFillColor(TAG);
    doc.circle(x, cy, 2.6, "F");
    font(7.5, "bold", INK);
    doc.text(String(n), x, cy + 0.95, { align: "center" });
  };

  // =========================== PAGE 1 ===========================================
  // ---- Header band ---------------------------------------------------------------
  font(18, "bold", IRIS);
  doc.text("NetraAI", MARGIN, y + 6);
  const brandW = doc.getTextWidth("NetraAI"); // measured at its own size
  font(10, "normal", MUTED);
  doc.text("Image forensics case report", MARGIN + brandW + 4, y + 6);
  font(8.5, "normal", MUTED);
  doc.text(pdfSafe(`Report made ${utc(report.generated_at)}`), PAGE_W - MARGIN, y + 3.2, { align: "right" });
  doc.text(pdfSafe(`Report ID ${report.file.sha256.slice(0, 12)}`), PAGE_W - MARGIN, y + 7.2, { align: "right" });
  y += 11;
  doc.setDrawColor(IRIS);
  doc.setLineWidth(0.8);
  doc.line(MARGIN, y, PAGE_W - MARGIN, y);
  y += 7;

  // ---- The file -------------------------------------------------------------------
  paragraph(report.file.name, 16, { style: "bold", gap: 0.5 });
  const size = report.file.width && report.file.height ? `${report.file.width} x ${report.file.height} px  ·  ` : "";
  paragraph(`${size}${formatBytes(report.file.size_bytes)}  ·  ${report.file.type}`, 9.5, { colour: MUTED, gap: 3 });
  factRow("SHA-256", report.file.sha256, true);
  factRow("Analysed at", utc(report.analysed_at));

  // ---- Verdict box ---------------------------------------------------------------
  y += 5;
  const colour = VERDICT_COLOUR[report.verdict.value] ?? INK;
  font(9.5, "normal", INK);
  const meaningLines: string[] = doc.splitTextToSize(pdfSafe(report.verdict.meaning), CONTENT_W - 12);
  const reasons = report.verdict.decided_by;
  const boxH = 24 + meaningLines.length * lineHeight(9.5) + (reasons.length ? 6 + reasons.length * lineHeight(9.5) : 0);
  room(boxH);
  doc.setFillColor(PAPER);
  doc.setDrawColor(LINE);
  doc.setLineWidth(0.3);
  doc.roundedRect(MARGIN, y, CONTENT_W, boxH, 2, 2, "FD");
  font(20, "bold", colour);
  doc.text(pdfSafe(report.verdict.label), MARGIN + 6, y + 11);
  // Confidence right after the verdict word (how far to trust it).
  const confidence = report.verdict.confidence;
  if (confidence) {
    const labelW = doc.getTextWidth(pdfSafe(report.verdict.label)); // measured at 20
    font(9.5, "bold", CONFIDENCE_COLOUR[confidence.level] ?? MUTED);
    doc.text(pdfSafe(confidence.label), MARGIN + 6 + labelW + 4, y + 11);
  }
  font(8.5, "normal", MUTED);
  doc.text("Risk score", PAGE_W - MARGIN - 6, y + 5, { align: "right" });
  font(15, "bold", INK);
  doc.text(`${report.verdict.risk_score} / 100`, PAGE_W - MARGIN - 6, y + 11.5, { align: "right" });
  // score bar
  const barX = MARGIN + 6;
  const barW = CONTENT_W - 12;
  doc.setFillColor(LINE);
  doc.roundedRect(barX, y + 15, barW, 1.6, 0.8, 0.8, "F");
  doc.setFillColor(colour);
  doc.roundedRect(barX, y + 15, Math.max(1.6, (barW * report.verdict.risk_score) / 100), 1.6, 0.8, 0.8, "F");
  let by = y + 21.5;
  font(9.5, "normal", INK);
  meaningLines.forEach((line) => {
    doc.text(line, MARGIN + 6, by + 2.2);
    by += lineHeight(9.5);
  });
  if (reasons.length) {
    by += 2;
    font(9, "bold", INK);
    doc.text("Decided by", MARGIN + 6, by + 2.2);
    by += lineHeight(9.5);
    font(9.5, "normal", MUTED);
    reasons.forEach((reason) => {
      doc.text(pdfSafe(`•  ${reason}`), MARGIN + 8, by + 2.2);
      by += lineHeight(9.5);
    });
  }
  y += boxH + 7;

  // ---- The photo with its tags -----------------------------------------------------
  const photo = await pinnedPhoto(photoSrc, report.findings);
  if (photo) {
    const maxW = CONTENT_W;
    const maxH = 95;
    const scale = Math.min(maxW / photo.w, maxH / photo.h);
    const w = photo.w * scale;
    const h = photo.h * scale;
    room(h + 8);
    const x = MARGIN + (CONTENT_W - w) / 2;
    doc.setDrawColor(LINE);
    doc.setLineWidth(0.3);
    doc.rect(x - 1.5, y - 1.5, w + 3, h + 3, "S");
    doc.addImage(photo.url, "JPEG", x, y, w, h);
    y += h + 3;
    font(8, "normal", MUTED);
    doc.text("Numbered tags show where a finding points. The numbers match the findings below.", PAGE_W / 2, y + 2.6, {
      align: "center",
    });
    y += 6;
  } else {
    paragraph("The photo could not be drawn in this browser, so it is not in this report.", 9, { colour: MUTED, gap: 3 });
  }

  // ---- Important findings ------------------------------------------------------------
  const important = report.findings.filter((f) => f.severity === "medium" || f.severity === "high" || f.severity === "critical");
  heading(`Important findings (${important.length})`);
  if (important.length === 0) {
    paragraph("No finding rated Medium or higher. The other findings are listed on the next page.", 9.5, { colour: MUTED });
  }
  for (const finding of important) {
    // Keep the title and the start of its explanation on the same page.
    room(7 + 2 * lineHeight(9.5));
    tag(finding.number, MARGIN + 2.6, y + 2.8);
    // The title can be long: wrap it, and put the severity after its last line.
    font(10.5, "bold", INK);
    const titleLines: string[] = doc.splitTextToSize(pdfSafe(finding.title), CONTENT_W - 30);
    titleLines.forEach((line, i) => doc.text(line, MARGIN + 8, y + 3.9 + i * lineHeight(10.5)));
    const lastW = doc.getTextWidth(titleLines[titleLines.length - 1] ?? ""); // measured at 10.5
    font(9, "bold", SEVERITY_COLOUR[finding.severity] ?? INK);
    doc.text(finding.severity_label, MARGIN + 8 + lastW + 2.5, y + 3.9 + (titleLines.length - 1) * lineHeight(10.5));
    y += 6.5 + (titleLines.length - 1) * lineHeight(10.5);
    paragraph(finding.detail, 9.5, { x: MARGIN + 8, width: CONTENT_W - 8, colour: MUTED, gap: 3 });
  }

  // =========================== PAGE 2 ===========================================
  doc.addPage();
  y = MARGIN;

  // ---- Score by section (score engine) ---------------------------------------------
  if (report.sections.length) {
    heading("Score by section");
    const nameW = 42;
    const barW = CONTENT_W - nameW - 14;
    for (const section of report.sections) {
      const planned = section.checks_total === 0;
      const ran = section.checks_ran === null ? "" : `  ·  ${section.checks_ran} of ${section.checks_total} check${section.checks_total === 1 ? "" : "s"} ran`;
      const note = planned ? "Coming in a later phase" : `${section.reasons.join("  ·  ") || "Nothing found"}${ran}`;
      font(8.5, "normal", MUTED);
      const noteLines: string[] = doc.splitTextToSize(pdfSafe(note), CONTENT_W - nameW);
      const h = 5 + noteLines.length * lineHeight(8.5) + 1.5;
      room(h);
      font(9.5, "bold", INK);
      doc.text(pdfSafe(section.name), MARGIN, y + 3.6);
      if (!planned) {
        doc.setFillColor(LINE);
        doc.roundedRect(MARGIN + nameW, y + 2, barW, 1.8, 0.9, 0.9, "F");
        if (section.score > 0) {
          doc.setFillColor(sectionColour(section.score));
          doc.roundedRect(MARGIN + nameW, y + 2, Math.max(1.8, (barW * section.score) / 100), 1.8, 0.9, 0.9, "F");
        }
        font(9.5, "bold", INK);
        doc.text(String(section.score), PAGE_W - MARGIN, y + 3.6, { align: "right" });
      }
      font(8.5, "normal", MUTED);
      noteLines.forEach((line, i) => doc.text(line, MARGIN + nameW, y + 7.6 + i * lineHeight(8.5)));
      y += h;
    }

    if (confidence) {
      y += 2;
      factRow("Confidence", `${confidence.label}. ${confidence.meaning}`);
      factRow("Checks that ran", confidence.checks_ran === null ? "Unknown" : percent(confidence.checks_ran));
      factRow(
        "File reliability",
        `${percent(confidence.reliability)}${
          confidence.reliability_notes.length
            ? `: ${confidence.reliability_notes.join(" ")}`
            : " - nothing in this file hides editing traces."
        }`,
      );
      factRow(
        "Agreement",
        confidence.agreement >= 1
          ? "The sections point the same way."
          : "Only one section raises a flag; no other section backs it up.",
      );
    }
  }

  heading("Key facts");
  for (const fact of report.facts) factRow(fact.label, fact.value);
  if (!report.location_included) {
    y += 1.5;
    paragraph("The location was left out of this report on purpose (the person who downloaded it chose so).", 8.5, {
      colour: MUTED,
    });
  }

  const others = report.findings.filter((f) => f.severity === "low" || f.severity === "info");
  heading(`Other findings (${others.length})`);
  if (others.length === 0) paragraph("None.", 9.5, { colour: MUTED });
  for (const finding of others) {
    font(9.5, "normal", INK);
    const lines: string[] = doc.splitTextToSize(pdfSafe(finding.title), CONTENT_W - 30);
    room(lines.length * lineHeight(9.5) + 1);
    tag(finding.number, MARGIN + 2.6, y + 2.4);
    font(9.5, "normal", INK);
    lines.forEach((line, i) => doc.text(line, MARGIN + 8, y + 3.4 + i * lineHeight(9.5)));
    font(8.5, "bold", SEVERITY_COLOUR[finding.severity] ?? MUTED);
    doc.text(finding.severity_label, PAGE_W - MARGIN, y + 3.4, { align: "right" });
    y += lines.length * lineHeight(9.5) + 1;
  }

  if (report.not_applicable.length) {
    heading("Checks that could not run on this file");
    for (const item of report.not_applicable) factRow(item.label, item.value);
  }

  heading("Limits of this report");
  for (const limit of report.limits) paragraph(`•  ${limit}`, 9, { colour: MUTED, gap: 0.8 });

  // ---- Footer on every page ------------------------------------------------------------
  const pages = doc.getNumberOfPages();
  for (let page = 1; page <= pages; page += 1) {
    doc.setPage(page);
    doc.setDrawColor(LINE);
    doc.setLineWidth(0.2);
    doc.line(MARGIN, PAGE_H - MARGIN - 4, PAGE_W - MARGIN, PAGE_H - MARGIN - 4);
    font(7.5, "normal", MUTED);
    doc.text(pdfSafe(`NetraAI case report  ·  SHA-256 ${report.file.sha256.slice(0, 16)}…  ·  ${report.format}`), MARGIN, PAGE_H - MARGIN);
    doc.text(`Page ${page} of ${pages}`, PAGE_W - MARGIN, PAGE_H - MARGIN, { align: "right" });
  }

  saveFile(doc.output("blob"), reportFileName(report, "pdf"));
}
