"use client";
/**
 * ReportActions.tsx  -  "Download report": PDF and JSON, with "Include location".
 *
 * WHAT IT DOES:
 *   Two buttons under the case header:
 *     PDF   a short case report (lib/report-pdf.ts), about two pages
 *     JSON  the same important data for programs (lib/report-json.ts)
 *   Both are made in the browser from the result already on screen: the
 *   photo is not sent anywhere again.
 *
 *   When the photo has a GPS position, an "Include location" switch shows
 *   (on by default). A position can reveal where someone lives, so turning
 *   it off leaves the position, the address and the GPS findings out of
 *   both files. It is only shown when there is a position to leave out.
 */

import { useState } from "react";

import { buildReport } from "@/lib/report-data";
import { downloadJson } from "@/lib/report-json";
import type { AnalysisResult } from "@/types/api";

interface ReportActionsProps {
  result: AnalysisResult;
  /** The photo to draw in the PDF (the user's file, or the server's JPEG copy). */
  photoSrc: string;
}

function DownloadIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M12 4v12M7 11l5 5 5-5M5 20h14" />
    </svg>
  );
}

export default function ReportActions({ result, photoSrc }: ReportActionsProps) {
  const hasPosition = result.gps?.latitude != null && result.gps?.longitude != null;
  const [includeLocation, setIncludeLocation] = useState(true);
  const [making, setMaking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const options = { includeLocation: hasPosition && includeLocation };

  const pdf = async () => {
    setMaking(true);
    setError(null);
    try {
      // Loaded only now: jsPDF is big and most visitors never need it.
      const { downloadPdf } = await import("@/lib/report-pdf");
      await downloadPdf(buildReport(result, options), photoSrc);
    } catch {
      setError("The PDF could not be made in this browser. The JSON download still works.");
    } finally {
      setMaking(false);
    }
  };

  const button =
    "inline-flex items-center gap-2 rounded-md border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink transition-colors hover:border-iris hover:text-iris disabled:cursor-wait disabled:opacity-60";

  return (
    <div className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2">
      <span className="font-display text-sm font-semibold text-muted">Download report</span>

      {hasPosition && (
        <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-ink">
          <input
            type="checkbox"
            role="switch"
            checked={includeLocation}
            onChange={(event) => setIncludeLocation(event.target.checked)}
            className="peer sr-only"
          />
          {/* The switch drawn to match the site; the real checkbox above does the work. */}
          <span
            aria-hidden
            className="relative h-5 w-9 rounded-full bg-line transition-colors peer-checked:bg-iris peer-focus-visible:ring-2 peer-focus-visible:ring-iris peer-focus-visible:ring-offset-2 after:absolute after:left-0.5 after:top-0.5 after:size-4 after:rounded-full after:bg-white after:shadow after:transition-transform peer-checked:after:translate-x-4"
          />
          Include location
        </label>
      )}

      <button type="button" onClick={pdf} disabled={making} className={button}>
        <DownloadIcon />
        {making ? "Making PDF…" : "PDF"}
      </button>
      <button type="button" onClick={() => downloadJson(buildReport(result, options))} className={button}>
        <DownloadIcon />
        JSON
      </button>

      {error && (
        <p role="alert" className="basis-full text-right text-sm text-bad">
          {error}
        </p>
      )}
    </div>
  );
}
