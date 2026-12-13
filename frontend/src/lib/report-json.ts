/**
 * report-json.ts  -  "Download JSON": the report as a file for programs.
 *
 * WHAT IT DOES:
 *   Saves the same important data as the PDF (lib/report-data.ts), complete
 *   and machine-readable: file facts and every hash, the verdict, ALL
 *   findings with their evidence, the key facts, phone security counts and
 *   the checks that could not run. The pictures of each check (several MB
 *   of image data) and long raw lists are not in it.
 *
 *   Made in the browser and handed straight to the browser's download, so
 *   nothing is sent to any server.
 */

import { reportFileName, type ReportData } from "@/lib/report-data";

/** Hands a file to the browser's download, then frees its memory. */
export function saveFile(data: Blob, fileName: string): void {
  const url = URL.createObjectURL(data);
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Give the browser a moment to start the download before freeing it.
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export function downloadJson(report: ReportData): void {
  const text = JSON.stringify(report, null, 2);
  saveFile(new Blob([text], { type: "application/json" }), reportFileName(report, "json"));
}
