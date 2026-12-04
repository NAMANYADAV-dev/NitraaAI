/**
 * ThumbnailPanel.tsx  -  the Thumbnail tab (Phase 3).
 *
 * WHAT IT DOES, top to bottom:
 *   1. The answer in one box, from the tool's finding:
 *        different picture / one area different -> red
 *        cropped                                -> amber
 *        colours changed                        -> grey (a filter, not a fake)
 *        matches                                -> green
 *   2. The stored preview next to your picture, so anyone can SEE the
 *      difference. (When both have the same shape, the slider above the
 *      panel also lets you wipe between them; see ResultsView.)
 *   3. The numbers behind the answer, and "how to read this".
 *   No preview in the file -> the calm "not applicable" note instead.
 *
 * SAFETY: the preview is a fresh PNG the backend re-encoded, never the
 *   file's own bytes. Images are shown with <img>, never run.
 */

import type { AnalysisResult, Finding } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

const INTRO =
  "Cameras store a tiny preview of every photo inside its metadata, made the moment it is taken. Editors often change the picture but keep the old preview, which then still shows the photo as it was.";

/** Box colours and wording for the tool's one finding. */
function answerFor(finding: Finding | undefined) {
  switch (finding?.severity) {
    case "high":
      return { tone: "border-bad/40 bg-bad/5", colour: "text-bad" };
    case "medium":
      return { tone: "border-warn/40 bg-warn/5", colour: "text-warn" };
    case "low":
      return { tone: "border-line bg-paper", colour: "text-ink" };
    default:
      return { tone: "border-ok/40 bg-ok/5", colour: "text-ok" };
  }
}

export default function ThumbnailPanel({ result, previewUrl }: { result: AnalysisResult; previewUrl: string }) {
  const thumb = result.thumbnail;

  if (!thumb?.has_thumbnail) {
    return (
      <ToolPanel title="Thumbnail" intro={INTRO}>
        <NotApplicable reason="This file carries no preview picture in its EXIF. Many phones, apps and websites leave it out, so that alone is not suspicious." />
      </ToolPanel>
    );
  }

  const finding = thumb.findings[0];
  const answer = answerFor(finding);
  const sameShape = thumb.aspect_matches !== false;

  return (
    <ToolPanel title="Thumbnail" intro={INTRO}>
      {/* ---- 1. The answer ---- */}
      {finding && (
        <div className={`rounded-md border px-5 py-4 ${answer.tone}`}>
          <p className={`font-display text-lg font-bold ${answer.colour}`}>{finding.title}</p>
          <p className="mt-1 text-sm leading-relaxed text-ink">{finding.detail}</p>
          {sameShape && finding.severity !== "info" && (
            <p className="mt-2 text-sm text-muted">Drag the slider above towards &ldquo;Preview&rdquo; to compare.</p>
          )}
        </div>
      )}

      {/* ---- 2. Side by side ---- */}
      <div className="mt-6 grid grid-cols-2 gap-6">
        <figure>
          <div className="flex aspect-[4/3] items-center justify-center rounded-sm border border-line bg-paper p-2">
            {/* eslint-disable-next-line @next/next/no-img-element -- a data: URL from our own backend */}
            <img src={thumb.image ?? ""} alt="The preview stored inside the photo" className="max-h-full max-w-full object-contain" />
          </div>
          <figcaption className="mt-2 text-sm text-muted">
            Stored preview · {thumb.width} × {thumb.height} px
            {thumb.letterboxed ? " · black bars trimmed before comparing" : ""}
          </figcaption>
        </figure>
        <figure>
          <div className="flex aspect-[4/3] items-center justify-center rounded-sm border border-line bg-paper p-2">
            {/* eslint-disable-next-line @next/next/no-img-element -- the user's own local file */}
            <img src={previewUrl} alt="Your picture" className="max-h-full max-w-full object-contain" />
          </div>
          <figcaption className="mt-2 text-sm text-muted">Your picture, as it is now</figcaption>
        </figure>
      </div>

      {/* ---- 3. The numbers ---- */}
      {thumb.compared && (
        <dl className="mt-4 grid grid-cols-3 gap-x-8">
          <Stat
            label="Likeness"
            value={thumb.correlation === null ? "n/a" : `${Math.max(0, thumb.correlation * 100).toFixed(1)}%`}
          />
          <Stat label="Average difference" value={`${thumb.mean_difference?.toFixed(1)} of 255`} />
          <Stat label="Most different area" value={`${thumb.worst_area_difference?.toFixed(1)} of 255`} />
        </dl>
      )}

      <HowToRead>
        <strong className="text-ink">Likeness</strong> says whether light and dark parts line up: about 99% or more
        is the same picture. <strong className="text-ink">Average difference</strong> grows when colours or
        brightness changed. <strong className="text-ink">Most different area</strong> is the worst of 64 squares
        after evening out brightness: one square far above the rest means something was changed right there. The
        preview is tiny, so very small edits (a few pixels) cannot show up.
      </HowToRead>
    </ToolPanel>
  );
}
