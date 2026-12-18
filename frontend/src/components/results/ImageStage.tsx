"use client";
/**
 * ImageStage.tsx  -  the big image area at the top of the results screen.
 *
 * WHAT IT DOES:
 *   Shows the user's image on the light table, with the numbered saffron
 *   markers on top. Two modes:
 *     - single:  one image (the original)
 *     - compare: two images stacked exactly on top of each other, with a
 *                slider. Left of the line = the second image (e.g. ELA or
 *                "revealed"), right of the line = the original. Drag the
 *                slider to wipe between them and see exactly which part of
 *                the photo lights up.
 *   Optional overlay: a see-through picture laid over the WHOLE photo (the
 *   forensic heatmap), with an opacity slider from "Off" to "Full", so you
 *   can see the photo through it.
 *   Optional boxes: outlined areas on the photo (the Text tab draws one
 *   around each line of text it read; the chosen one is highlighted).
 *   Under it, the magnifier (viewer/Magnifier.tsx): a lens with zoom and a
 *   contrast boost. Its settings live in ResultsView, so they stay the
 *   same when you switch tabs.
 *
 * WHY "use client": the slider position is state that changes as you drag.
 *
 * Height: at most 30rem and about half the window, so the buttons and
 * the start of the details below it show without scrolling.
 *
 * The images are temporary local "blob:" or "data:" addresses, which
 * next/image cannot optimise, so plain <img> is used on purpose.
 */

import { useState } from "react";

import { EvidenceTag } from "@/components/report/FindingsList";
import LightTable from "@/components/viewer/LightTable";
import {
  DEFAULT_MAGNIFIER,
  MagnifierLens,
  MagnifierToolbar,
  type MagnifierSettings,
  type PixelReadout,
} from "@/components/viewer/Magnifier";

export interface StageMarker {
  /** The finding's number in the findings list (1, 2, 3 ...). */
  number: number;
  /** Position as a fraction of the image: 0 = left/top, 1 = right/bottom. */
  x: number;
  y: number;
}

export interface StageBox {
  key: string;
  /** Left, top, width, height as fractions (0-1) of the image. */
  x: number;
  y: number;
  w: number;
  h: number;
  /** Highlighted (the line chosen in the panel). */
  active?: boolean;
}

interface ImageStageProps {
  src: string;
  alt: string;
  markers: StageMarker[];
  /** Optional second image to compare with, plus the words for both sides. */
  compare?: { src: string; label: string; alt: string };
  /** A see-through picture over the whole photo (the heatmap), with an
   *  opacity slider. Its own transparency stays: calm parts are clear. */
  overlay?: { src: string; label: string; alt: string };
  /** Outlined areas, e.g. lines of text. Decoration: the panel lists them. */
  boxes?: StageBox[];
  /** Magnifier settings and their setter (kept by the parent). */
  magnifier?: MagnifierSettings;
  onMagnifierChange?: (change: Partial<MagnifierSettings>) => void;
}

export default function ImageStage({
  src,
  alt,
  markers,
  compare,
  overlay,
  boxes = [],
  magnifier = DEFAULT_MAGNIFIER,
  onMagnifierChange,
}: ImageStageProps) {
  // How far (in %) from the left the dividing line is.
  const [split, setSplit] = useState(50);
  // Overlay opacity in %. Opens at 80: strong enough to read, photo still shows.
  const [opacity, setOpacity] = useState(80);
  // The pixel under the lens's centre, shown in the toolbar.
  const [readout, setReadout] = useState<PixelReadout | null>(null);

  return (
    <div>
      <LightTable>
        <div className="flex min-h-[18rem] items-center justify-center p-6">
          {/* This box hugs the image, so marker x/y (0 to 1) line up with it. */}
          <div className="relative inline-block max-w-full select-none">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={src} alt={alt} className="block max-h-[min(30rem,52vh)] w-auto max-w-full" draggable={false} />

            {compare && (
              <>
                {/* The second image covers the first exactly; clip-path hides
                    everything right of the line, so only its left part shows. */}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={compare.src}
                  alt={compare.alt}
                  className="absolute inset-0 h-full w-full"
                  style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }}
                  draggable={false}
                />
                {/* The dividing line. */}
                <span
                  aria-hidden
                  className="pointer-events-none absolute inset-y-0 w-0.5 -translate-x-1/2 bg-tag shadow-[0_0_0_1px_rgb(14_22_48/0.35)]"
                  style={{ left: `${split}%` }}
                />
              </>
            )}

            {overlay && (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={overlay.src}
                alt={overlay.alt}
                className="pointer-events-none absolute inset-0 h-full w-full"
                style={{ opacity: opacity / 100 }}
                draggable={false}
              />
            )}

            {boxes.map((box) => (
              <span
                key={box.key}
                aria-hidden
                className={[
                  "pointer-events-none absolute rounded-[3px] transition-colors",
                  box.active
                    ? "z-10 border-2 border-tag bg-tag/20 shadow-[0_0_0_2px_rgb(14_22_48/0.55)]"
                    : "border-2 border-iris/90 shadow-[0_0_0_1px_rgb(255_255_255/0.7)]",
                ].join(" ")}
                style={{
                  left: `${box.x * 100}%`,
                  top: `${box.y * 100}%`,
                  width: `${box.w * 100}%`,
                  height: `${box.h * 100}%`,
                }}
              />
            ))}

            {markers.map((marker) => (
              <span
                // Not just the number: a copy-move finding tags both copies.
                key={`${marker.number}-${marker.x}-${marker.y}`}
                className="absolute -translate-x-1/2 -translate-y-1/2 rounded-full shadow-[0_0_0_3px_rgb(255_159_28/0.35)]"
                style={{ left: `${marker.x * 100}%`, top: `${marker.y * 100}%` }}
              >
                <EvidenceTag number={marker.number} />
              </span>
            ))}

            {/* On top of everything, only while the magnifier is on. */}
            {magnifier.on && onMagnifierChange && (
              <MagnifierLens
                src={src}
                compareSrc={compare?.src}
                split={split}
                settings={magnifier}
                onReadout={setReadout}
              />
            )}
          </div>
        </div>
      </LightTable>

      {/* The slider: a normal range input, so it also works with the keyboard
          (arrow keys) and is announced properly by screen readers. */}
      {onMagnifierChange && (
        <MagnifierToolbar
          settings={magnifier}
          onChange={(change) => {
            if (change.on === false) setReadout(null);
            onMagnifierChange(change);
          }}
          readout={readout}
        />
      )}

      {overlay && (
        <div className="mt-4 flex items-center gap-4 text-sm">
          <span className="w-24 shrink-0 font-semibold text-ink">Off</span>
          <input
            type="range"
            min={0}
            max={100}
            value={opacity}
            onChange={(event) => setOpacity(Number(event.target.value))}
            aria-label={`${overlay.label} opacity`}
            aria-valuetext={`${opacity}%`}
            className="h-1.5 flex-1 cursor-pointer accent-iris"
          />
          <span className="w-24 shrink-0 text-right font-semibold text-ink">{overlay.label}</span>
        </div>
      )}

      {compare && (
        <div className="mt-4 flex items-center gap-4 text-sm">
          <span className="w-24 shrink-0 font-semibold text-ink">{compare.label}</span>
          <input
            type="range"
            min={0}
            max={100}
            value={split}
            onChange={(event) => setSplit(Number(event.target.value))}
            aria-label={`Slide between ${compare.label} and the original`}
            className="h-1.5 flex-1 cursor-pointer accent-iris"
          />
          <span className="w-24 shrink-0 text-right font-semibold text-ink">Original</span>
        </div>
      )}
    </div>
  );
}
