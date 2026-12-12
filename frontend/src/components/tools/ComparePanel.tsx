"use client";
/**
 * ComparePanel.tsx  -  the Compare tab: this image against a second one.
 *
 * WHAT IT DOES:
 *   1. Asks for a second image (button or drop). Both go to POST /api/compare
 *      (backend services/forensics/compare.py); nothing is sent anywhere else.
 *   2. Shows the answer in one box: identical files, the same picture, the
 *      same picture with parts changed, or different pictures.
 *   3. In the image area above: the second picture or the "Differences"
 *      picture, wiped against this one, with the changed areas boxed.
 *   4. The three fingerprint distances, and both files' facts side by side
 *      (size, type, JPEG quality, camera, date taken, last app), with the
 *      rows that differ marked.
 *
 * The result is kept by ResultsView, so it stays when you switch tabs.
 */

import { useRef, useState, type DragEvent } from "react";

import { ApiRequestError, compareImages } from "@/lib/api-client";
import type { CompareResult, ImageFacts } from "@/types/api";

import { HowToRead, Stat, ToolPanel } from "./PanelParts";

export type CompareView = "second" | "difference";

const INTRO =
  "Upload a second image to compare with this one: another copy found online, an earlier version, or a suspected original. It tells you whether they are the same picture and shows where they differ.";

const MAX_BYTES = 25 * 1024 * 1024; // same limit as the main upload

const TONE: Record<CompareResult["relation"], { box: string; title: string; text: string }> = {
  identical: { box: "border-ok/40 bg-ok/5", title: "text-ok", text: "Identical files" },
  same: { box: "border-ok/40 bg-ok/5", title: "text-ok", text: "The same picture" },
  similar: { box: "border-warn/40 bg-warn/5", title: "text-warn", text: "The same picture, with changes" },
  different: { box: "border-line bg-paper", title: "text-ink", text: "Different pictures" },
  unknown: { box: "border-line bg-paper", title: "text-ink", text: "Could not compare the pictures" },
};

function bytes(n: number): string {
  return n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
}

function factRows(a: ImageFacts, b: ImageFacts): [string, string, string][] {
  const size = (f: ImageFacts) => (f.width && f.height ? `${f.width} × ${f.height} px` : "—");
  const text = (value: string | number | null) => (value === null || value === "" ? "—" : String(value));
  return [
    ["Picture size", size(a), size(b)],
    ["File size", bytes(a.size_bytes), bytes(b.size_bytes)],
    ["Type", text(a.format), text(b.format)],
    ["JPEG quality", text(a.jpeg_quality), text(b.jpeg_quality)],
    ["Camera", text(a.camera), text(b.camera)],
    ["Taken", text(a.taken_at), text(b.taken_at)],
    ["Last app", text(a.software), text(b.software)],
    ["SHA-256", a.sha256.slice(0, 16) + "…", b.sha256.slice(0, 16) + "…"],
  ];
}

export default function ComparePanel({
  file,
  result,
  onResult,
  view,
  onView,
}: {
  /** The image being analysed (from the upload). */
  file: File | null;
  result: CompareResult | null;
  onResult: (result: CompareResult | null) => void;
  view: CompareView;
  onView: (view: CompareView) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [secondName, setSecondName] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  const run = async (second: File) => {
    if (!file) return;
    if (second.size > MAX_BYTES) {
      setError("That file is too large. The maximum is 25 MB.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const answer = await compareImages(file, second);
      setSecondName(second.name);
      onResult(answer);
      onView(answer.difference_image ? "difference" : "second");
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const drop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    const dropped = event.dataTransfer.files[0];
    if (dropped) void run(dropped);
  };

  const tone = result ? TONE[result.relation] : null;
  const choice = "rounded-md border px-3 py-1.5 text-sm font-semibold transition-colors";

  return (
    <ToolPanel title="Compare" intro={INTRO}>
      {/* ---- 1. The second image ---- */}
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={drop}
        className={`flex flex-wrap items-center gap-4 rounded-md border border-dashed px-5 py-4 transition-colors ${
          dragging ? "border-iris bg-iris/5" : "border-line"
        }`}
      >
        <input
          ref={input}
          id="compare-upload"
          type="file"
          accept="image/jpeg,image/png,image/webp,image/gif,image/tiff,image/bmp,image/heic,image/heif"
          className="sr-only"
          onChange={(event) => {
            const chosen = event.target.files?.[0];
            event.target.value = ""; // the same file can be chosen again
            if (chosen) void run(chosen);
          }}
        />
        <button
          type="button"
          disabled={busy || !file}
          onClick={() => input.current?.click()}
          className="rounded-md bg-iris px-4 py-2 text-sm font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-50"
        >
          {busy ? "Comparing…" : result ? "Compare with another image" : "Choose a second image"}
        </button>
        <p className="text-sm text-muted">
          {secondName && result ? (
            <>
              Compared with <span className="font-semibold text-ink break-all">{secondName}</span>
            </>
          ) : (
            "or drop it here. It is checked like any upload and not kept."
          )}
        </p>
      </div>

      <div aria-live="polite">
        {error && <p className="mt-4 rounded-md border border-line bg-paper px-4 py-3 text-sm text-ink">{error}</p>}

        {result && tone && (
          <>
            {/* ---- 2. The answer ---- */}
            <div className={`mt-5 rounded-md border px-5 py-4 ${tone.box}`}>
              <p className={`font-display text-lg font-bold ${tone.title}`}>{tone.text}</p>
              <p className="mt-1 text-sm leading-relaxed text-ink">{result.summary}</p>
              {result.note && <p className="mt-2 text-sm leading-relaxed text-muted">{result.note}</p>}
            </div>

            {/* ---- 3. What to show above ---- */}
            {result.second_image && (
              <div role="group" aria-label="Show above" className="mt-5 flex flex-wrap items-center gap-2 text-sm">
                <span className="mr-1 text-muted">Show above</span>
                {result.difference_image && (
                  <button
                    type="button"
                    aria-pressed={view === "difference"}
                    onClick={() => onView("difference")}
                    className={`${choice} ${view === "difference" ? "border-iris bg-iris text-white" : "border-line text-ink hover:border-iris"}`}
                  >
                    Differences
                  </button>
                )}
                <button
                  type="button"
                  aria-pressed={view === "second"}
                  onClick={() => onView("second")}
                  className={`${choice} ${view === "second" ? "border-iris bg-iris text-white" : "border-line text-ink hover:border-iris"}`}
                >
                  Second image
                </button>
                {result.areas.length > 0 && (
                  <span className="ml-2 text-muted">
                    {result.areas.length} changed area{result.areas.length === 1 ? "" : "s"} boxed
                  </span>
                )}
              </div>
            )}

            {/* ---- 4. Numbers ---- */}
            <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
              <Stat label="pHash apart" value={result.phash_distance === null ? "—" : `${result.phash_distance} of 64`} mono />
              <Stat label="dHash apart" value={result.dhash_distance === null ? "—" : `${result.dhash_distance} of 64`} mono />
              <Stat label="aHash apart" value={result.ahash_distance === null ? "—" : `${result.ahash_distance} of 64`} mono />
              <Stat
                label="Pixels changed"
                value={result.changed_share === null ? "not compared" : `${(result.changed_share * 100).toFixed(1)}%`}
                mono
              />
            </dl>

            <table className="mt-6 w-full text-left text-sm">
              <caption className="sr-only">The two files side by side</caption>
              <thead>
                <tr className="border-b border-line text-muted">
                  <th scope="col" className="py-2 pr-4 font-medium" />
                  <th scope="col" className="py-2 pr-4 font-medium">This image</th>
                  <th scope="col" className="py-2 font-medium">Second image</th>
                </tr>
              </thead>
              <tbody>
                {factRows(result.first, result.second).map(([label, a, b]) => {
                  const differs = a !== b;
                  return (
                    <tr key={label} className="border-b border-line align-top">
                      <th scope="row" className="py-2 pr-4 font-medium text-muted">
                        {label}
                        {differs && <span className="sr-only"> (differs)</span>}
                      </th>
                      <td className={`break-all py-2 pr-4 font-mono ${differs ? "font-semibold text-ink" : "text-muted"}`}>{a}</td>
                      <td className={`break-all py-2 font-mono ${differs ? "font-semibold text-ink" : "text-muted"}`}>
                        {b}
                        {differs && <span aria-hidden className="ml-2 inline-block size-1.5 -translate-y-0.5 rounded-full bg-tag" />}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="mt-2 text-xs text-muted">Rows that differ are in bold, with a saffron dot.</p>
          </>
        )}
      </div>

      <HowToRead>
        <p>
          <strong>Fingerprints</strong> (pHash, dHash, aHash) describe what the picture looks like, not its bytes:
          up to 5 of 64 bits apart is the same picture saved again or resized; up to 12 is probably the same picture,
          lightly edited. Cropping, turning or mirroring changes them a lot.
        </p>
        <p>
          <strong>Differences</strong> compares the two pixel by pixel after scaling the second to this one&apos;s
          size. The small differences every new save makes are ignored; what remains is shown in saffron and boxed.
          Pictures of different shapes (one cropped or stretched) are not compared this way.
        </p>
        <p>
          The facts table shows what each file says about itself. A copy with a later date, another camera or a new
          app in it was saved again somewhere along the way.
        </p>
      </HowToRead>
    </ToolPanel>
  );
}
