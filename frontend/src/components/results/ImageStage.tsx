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
 *
 * WHY "use client": the slider position is state that changes as you drag.
 *
 * The images are temporary local "blob:" or "data:" addresses, which
 * next/image cannot optimise, so plain <img> is used on purpose.
 */

import { useState } from "react";

import { EvidenceTag } from "@/components/report/FindingsList";
import LightTable from "@/components/viewer/LightTable";

export interface StageMarker {
  /** The finding's number in the findings list (1, 2, 3 ...). */
  number: number;
  /** Position as a fraction of the image: 0 = left/top, 1 = right/bottom. */
  x: number;
  y: number;
}

interface ImageStageProps {
  src: string;
  alt: string;
  markers: StageMarker[];
  /** Optional second image to compare with, plus the words for both sides. */
  compare?: { src: string; label: string; alt: string };
}

export default function ImageStage({ src, alt, markers, compare }: ImageStageProps) {
  // How far (in %) from the left the dividing line is.
  const [split, setSplit] = useState(50);

  return (
    <div>
      <LightTable>
        <div className="flex min-h-[26rem] items-center justify-center p-6">
          {/* This box hugs the image, so marker x/y (0 to 1) line up with it. */}
          <div className="relative inline-block max-w-full select-none">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={src} alt={alt} className="block max-h-[32rem] w-auto max-w-full" draggable={false} />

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
          </div>
        </div>
      </LightTable>

      {/* The slider: a normal range input, so it also works with the keyboard
          (arrow keys) and is announced properly by screen readers. */}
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
