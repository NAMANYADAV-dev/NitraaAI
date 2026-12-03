/**
 * HiddenPixelsPanel.tsx  -  the Hidden pixels tab.
 *
 * WHAT IT DOES, top to bottom:
 *   1. The answer for YOUR image, in one clear box:
 *        - something hidden   -> amber box, "use the slider above to reveal it"
 *        - nothing hidden     -> green box, and WHY (one plain fill colour,
 *                                or the image has no transparency at all,
 *                                e.g. every JPEG)
 *   2. The numbers (only when the image has transparency).
 *   3. "What are hidden pixels?": a hands-on example with a switch
 *      (HiddenPixelsDemo), shown for every image so anyone can learn the
 *      idea, even when their own image has nothing hidden.
 */

import type { AnalysisResult } from "@/types/api";

import HiddenPixelsDemo from "./HiddenPixelsDemo";
import { HowToRead, Stat, ToolPanel } from "./PanelParts";

export default function HiddenPixelsPanel({ result }: { result: AnalysisResult }) {
  const hidden = result.hidden_pixels;
  const hasTransparency = Boolean(hidden?.has_transparency);
  const found = Boolean(hidden?.hidden_content);
  const fill = hidden?.fill_colour ?? null;

  // ---- 1. The answer for this image ----
  const answer = found
    ? {
        tone: "border-warn/40 bg-warn/5",
        title: "Hidden pixels found in your image",
        titleColour: "text-warn",
        text: "Your image's invisible area holds a picture or text. Drag the slider above towards \"Hidden view\": the hidden part shows in full colour.",
      }
    : {
        tone: "border-ok/40 bg-ok/5",
        title: "No hidden pixels in your image",
        titleColour: "text-ok",
        text: !hasTransparency
          ? `Your image is a ${result.file.format ?? "file"} with no transparency at all, so it has no invisible pixels where anything could hide.`
          : hidden && hidden.transparent_pixels === 0
            ? "Your image has a transparency channel, but none of its pixels is fully invisible, so nothing can hide there."
            : "Your image has invisible areas, but they are filled with one plain colour, exactly as normal apps save them.",
      };

  return (
    <ToolPanel
      title="Hidden pixels"
      intro="Fully transparent pixels are never shown, but they still store a colour. This check switches transparency off to see whether anything was kept there."
    >
      <div className={`rounded-md border px-5 py-4 ${answer.tone}`}>
        <p className={`font-display text-lg font-bold ${answer.titleColour}`}>{answer.title}</p>
        <p className="mt-1 text-sm leading-relaxed text-ink">{answer.text}</p>
      </div>

      {/* How to read the "Hidden view" picture in the slider above. */}
      <div className="mt-4 grid grid-cols-2 gap-4 text-sm">
        <div className="rounded-md border border-line px-4 py-3">
          <p className="font-semibold text-ink">Faint picture on a checkerboard</p>
          <p className="mt-0.5 leading-relaxed text-muted">
            These pixels are visible in normal viewers. The hidden view fades them out on purpose.
          </p>
        </div>
        <div className="rounded-md border border-line px-4 py-3">
          <p className="font-semibold text-ink">Solid, full-colour areas</p>
          <p className="mt-0.5 leading-relaxed text-muted">
            Invisible pixels that still store colour, which no viewer normally shows: that is hidden content.
          </p>
        </div>
      </div>

      {/* ---- 2. The numbers ---- */}
      {hasTransparency && hidden && (
        <dl className="mt-4 grid grid-cols-3 gap-x-8">
          <Stat label="Fully transparent" value={`${(hidden.transparent_share * 100).toFixed(1)}% of the image`} />
          <Stat
            label="Fill colour"
            value={
              fill ? (
                <span className="inline-flex items-center gap-2">
                  <span
                    aria-hidden
                    className="size-4 rounded-sm border border-line"
                    style={{ backgroundColor: `rgb(${fill[0]} ${fill[1]} ${fill[2]})` }}
                  />
                  <span className="font-mono text-sm">rgb({fill.join(", ")})</span>
                </span>
              ) : (
                "None"
              )
            }
          />
          <Stat label="Colours under transparency" value={hidden.distinct_colours.toLocaleString()} />
        </dl>
      )}

      {/* ---- 3. Learn the idea ---- */}
      <h3 className="mt-10 font-display text-lg font-bold">What are hidden pixels?</h3>
      <p className="mb-5 mt-1 max-w-[70ch] text-sm leading-relaxed text-muted">
        Try it on this example: flip the switch to see what was stored in the &ldquo;empty&rdquo; part of the picture.
      </p>
      <HiddenPixelsDemo />

      <HowToRead>
        Apps that save transparent images normally fill the invisible pixels with one plain colour. Many different
        colours there mean a picture, text or data was left or hidden in the invisible area. JPEG photos can&rsquo;t
        hide anything this way, because they have no transparency; other tricks, such as hiding data in visible
        pixels, are checked separately.
      </HowToRead>
    </ToolPanel>
  );
}
