"use client";
/**
 * ColoursPanel.tsx  -  the Colours tab: level sweep, single colours, HSV.
 *
 * WHAT IT DOES:
 *   Lets you choose a view of the photo (lib/colour-views.ts explains each)
 *   and shows it in the image area above, where the slider wipes it against
 *   the photo and the magnifier enlarges it.
 *     - Level sweep: a "Level" slider (0-255) and a "Band" width, plus a
 *       Play button that sweeps from dark to light by itself.
 *     - Red / Green / Blue, Hue / Saturation / Value: one click each.
 *
 *   No backend tool and no findings: these views help a person look; they
 *   do not decide anything. Everything is made in the browser.
 */

import { useEffect, useRef, useState } from "react";

import {
  readPixels,
  renderView,
  type ColourView,
  type PixelArrays,
  type SweepSettings,
} from "@/lib/colour-views";

import { HowToRead, NotApplicable, ToolPanel } from "./PanelParts";

export interface StageCompare {
  src: string;
  label: string;
  alt: string;
}

const INTRO =
  "Different ways of looking at the same pixels. Each view is shown above: drag the slider to wipe it against the photo, and turn on the magnifier to look closer.";

const VIEWS: { id: ColourView; label: string; short: string; alt: string; text: string }[] = [
  {
    id: "sweep",
    label: "Level sweep",
    short: "Sweep",
    alt: "Level sweep: full detail only around the chosen brightness",
    text: "Full detail around one brightness level; darker parts go black, lighter parts white. Slide the level, or press Play, and watch for an area that lights up at a different moment than its surroundings.",
  },
  {
    id: "red",
    label: "Red",
    short: "Red",
    alt: "The red colour of every pixel, as grey",
    text: "Only the red of each pixel, as grey. An edit can show in one colour and hide in the others.",
  },
  {
    id: "green",
    label: "Green",
    short: "Green",
    alt: "The green colour of every pixel, as grey",
    text: "Only the green, as grey. Cameras record green most finely, so this one is often the sharpest.",
  },
  {
    id: "blue",
    label: "Blue",
    short: "Blue",
    alt: "The blue colour of every pixel, as grey",
    text: "Only the blue, as grey. Usually the noisiest colour: an area that is suspiciously clean here may have been smoothed.",
  },
  {
    id: "hue",
    label: "Hue",
    short: "Hue",
    alt: "The colour tone of every pixel at full strength; grey where there is no colour",
    text: "The colour tone only, at full strength. Grey pixels stay grey. A recoloured object shows a sharp edge of a different tone.",
  },
  {
    id: "saturation",
    label: "Saturation",
    short: "Saturation",
    alt: "How strong the colour of every pixel is: white = strong, black = grey",
    text: "How strong the colour is: white = vivid, black = grey. Retouched skin and boosted colours often stand out as unusually even or bright areas.",
  },
  {
    id: "value",
    label: "Value",
    short: "Value",
    alt: "The brightness of the strongest colour of every pixel, as grey",
    text: "The brightness of each pixel's strongest colour, as grey (the V of HSV).",
  },
];

const BANDS = [16, 32, 64] as const;
const PLAY_STEP = 4; // levels per frame while playing

export default function ColoursPanel({
  previewUrl,
  onCompare,
}: {
  previewUrl: string;
  /** Shows a view in the image area above (null = nothing to compare). */
  onCompare: (compare: StageCompare | null) => void;
}) {
  const [pixels, setPixels] = useState<PixelArrays | null>(null);
  const [failed, setFailed] = useState(false);
  const [view, setView] = useState<ColourView>("sweep");
  const [sweep, setSweep] = useState<SweepSettings>({ level: 128, width: 32 });
  const [playing, setPlaying] = useState(false);
  // Playing ends by itself at the top level.
  const running = playing && sweep.level < 255;
  const shown = useRef<string | null>(null); // the blob address on screen now

  // 1. Read the photo once.
  useEffect(() => {
    let live = true;
    readPixels(previewUrl)
      .then((read) => live && setPixels(read))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [previewUrl]);

  // 2. Make the chosen view and show it above. At most one is made at a time:
  //    while one is busy, only the NEWEST request waits (dragging the Level
  //    slider on a big photo would otherwise pile up work). The old picture's
  //    address is freed once the new one is on screen.
  const queue = useRef<{ busy: boolean; next: (() => Promise<void>) | null; mounted: boolean }>({
    busy: false,
    next: null,
    mounted: true,
  });
  useEffect(() => {
    if (!pixels) return;
    const info = VIEWS.find((item) => item.id === view)!;
    const job = async () => {
      const src = await renderView(pixels, view, sweep);
      if (!queue.current.mounted) return URL.revokeObjectURL(src);
      onCompare({ src, label: view === "sweep" ? `Level ${sweep.level}` : info.short, alt: info.alt });
      if (shown.current) URL.revokeObjectURL(shown.current);
      shown.current = src;
    };
    const run = async (task: () => Promise<void>) => {
      queue.current.busy = true;
      try {
        await task();
      } catch {
        // A view that could not be made is skipped; the next one may work.
      }
      const next = queue.current.next;
      queue.current.next = null;
      if (next) await run(next);
      else queue.current.busy = false;
    };
    if (queue.current.busy) queue.current.next = job;
    else void run(job);
  }, [pixels, view, sweep, onCompare]);

  // Leaving the tab: take the view away and free it. (Set back on mount:
  // React runs effects twice in development.)
  useEffect(() => {
    const state = queue.current;
    state.mounted = true;
    return () => {
      state.mounted = false;
      onCompare(null);
      if (shown.current) URL.revokeObjectURL(shown.current);
      shown.current = null;
    };
  }, [onCompare]);

  // 3. Play: move the level up step by step, until the top.
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => {
      setSweep((now) => ({ ...now, level: Math.min(255, now.level + PLAY_STEP) }));
    }, 80);
    return () => window.clearInterval(timer);
  }, [running]);

  if (failed) {
    return (
      <ToolPanel title="Colours" intro={INTRO}>
        <NotApplicable reason="This browser could not read the image's pixels." />
      </ToolPanel>
    );
  }

  const info = VIEWS.find((item) => item.id === view)!;
  const choice = "rounded-md border px-3 py-1.5 text-sm font-semibold transition-colors";
  const picked = "border-iris bg-iris text-white";
  const plain = "border-line text-ink hover:border-iris";

  return (
    <ToolPanel title="Colours" intro={INTRO}>
      {/* ---- 1. Choose a view ---- */}
      <div role="group" aria-label="View" className="flex flex-wrap gap-2">
        {VIEWS.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={view === item.id}
            onClick={() => {
              setPlaying(false);
              setView(item.id);
            }}
            className={`${choice} ${view === item.id ? picked : plain}`}
          >
            {item.label}
          </button>
        ))}
      </div>

      <p className="mt-4 max-w-[70ch] text-sm leading-relaxed text-ink">
        <span className="font-semibold">{info.label}.</span> {info.text}
      </p>

      {/* ---- 2. Level sweep controls ---- */}
      {view === "sweep" && (
        <div className="mt-5 space-y-4 rounded-md border border-line p-4">
          <div className="flex flex-wrap items-center gap-4 text-sm">
            <label htmlFor="sweep-level" className="w-14 shrink-0 font-semibold text-ink">
              Level
            </label>
            <input
              id="sweep-level"
              type="range"
              min={0}
              max={255}
              value={sweep.level}
              onChange={(event) => {
                setPlaying(false);
                setSweep({ ...sweep, level: Number(event.target.value) });
              }}
              className="h-1.5 min-w-40 flex-1 cursor-pointer accent-iris"
            />
            <span className="w-10 text-right font-mono text-ink">{sweep.level}</span>
            <button
              type="button"
              onClick={() => {
                if (!running && sweep.level >= 255) setSweep({ ...sweep, level: 0 });
                setPlaying(!running);
              }}
              className={`${choice} ${running ? picked : plain} w-20`}
            >
              {running ? "Pause" : "Play"}
            </button>
          </div>
          <div role="group" aria-label="Band width" className="flex flex-wrap items-center gap-2 text-sm">
            <span className="w-14 shrink-0 font-semibold text-ink">Band</span>
            {BANDS.map((width) => (
              <button
                key={width}
                type="button"
                aria-pressed={sweep.width === width}
                onClick={() => setSweep({ ...sweep, width })}
                className={`${choice} ${sweep.width === width ? picked : plain}`}
              >
                {width === 16 ? "Narrow" : width === 32 ? "Medium" : "Wide"}
              </button>
            ))}
            <span className="ml-2 text-muted">brightness {Math.max(0, sweep.level - sweep.width / 2)} to {Math.min(255, sweep.level + sweep.width / 2)} in full detail</span>
          </div>
        </div>
      )}

      {pixels?.reduced && (
        <p className="mt-4 text-sm text-muted">
          This photo is large, so the views are made at {pixels.width} × {pixels.height} pixels to stay quick.
        </p>
      )}

      {/* ---- 3. How to read it ---- */}
      <HowToRead>
        <p>
          These views do not decide anything on their own; they help you look. A part that was pasted, cloned or
          recoloured was usually made under different light, by a different camera or at a different time, so its
          colours and brightness behave a little differently from the rest. That difference is often too small to
          see in the photo, but clear in one of these views.
        </p>
        <p>
          Real photos also show edges here: where objects meet, and in sky gradients. Look for an area whose{" "}
          <em>outline</em> does not follow anything in the scene, or that behaves differently from similar surfaces
          next to it.
        </p>
      </HowToRead>
    </ToolPanel>
  );
}
