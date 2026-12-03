/**
 * HiddenPixelsPanel.tsx  -  details of the hidden-pixels check.
 *
 * WHAT IT DOES:
 *   When something was hidden, the image area above shows an
 *   Original <-> Revealed slider. This panel gives the numbers: how much of
 *   the image is invisible, the plain fill colour (as a swatch), how many
 *   different colours hide under the invisible area, and the conclusion.
 */

import type { AnalysisResult } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

export default function HiddenPixelsPanel({ result }: { result: AnalysisResult }) {
  const hidden = result.hidden_pixels;
  const intro =
    "Fully transparent pixels are never shown, but they still store a colour. This check switches transparency off to see whether anything was kept there.";

  if (!hidden?.has_transparency) {
    return (
      <ToolPanel title="Hidden pixels" intro={intro}>
        <NotApplicable reason="This image has no transparency, so nothing can hide under invisible pixels." />
      </ToolPanel>
    );
  }

  const fill = hidden.fill_colour;
  return (
    <ToolPanel title="Hidden pixels" intro={intro}>
      <p
        className={`rounded-md px-5 py-4 text-sm font-semibold ${
          hidden.hidden_content ? "border border-warn/40 bg-warn/5 text-warn" : "border border-line text-ink"
        }`}
      >
        {hidden.hidden_content
          ? "A picture is hidden under the transparent pixels. Use the slider above to reveal it."
          : hidden.transparent_pixels === 0
            ? "The image has a transparency channel, but no pixel is fully invisible."
            : "The invisible pixels hold one plain colour. Nothing is hidden."}
      </p>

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
              "—"
            )
          }
        />
        <Stat label="Colours under transparency" value={hidden.distinct_colours.toLocaleString()} />
      </dl>

      <HowToRead>
        Apps that save transparent images normally fill the invisible pixels with one plain colour. Many different
        colours there mean a picture, text or data was left or hidden in the invisible area.
      </HowToRead>
    </ToolPanel>
  );
}
