"use client";
/**
 * StegoFiltersBox.tsx  -  "Viewer filters" on the Hidden bits tab
 * (StegSolve-style). A view only: never scored, no findings.
 *
 * WHAT IT DOES:
 *   Lets you pick a filter (lib/stego-filters.ts explains each) and shows it
 *   in the image area above, where the slider wipes it against the photo and
 *   the magnifier enlarges it:
 *     - Bit plane: a colour (red, green, blue; alpha when the image has
 *       transparency) and a bit 0-7.
 *     - XOR: two planes; white where they differ.
 *     - Random colours: every value gets its own colour; Shuffle for new ones.
 *   For a very big photo only the top part is read, so the view would not
 *   line up with the photo above: then it is shown here in the box instead.
 *
 *   Made in the browser from the ORIGINAL file (not the preview), so the
 *   lowest bits are exactly the file's.
 */

import { useEffect, useRef, useState } from "react";

import {
  filterLabel,
  readRawPixels,
  renderFilter,
  type BitChannel,
  type FilterStats,
  type PlaneRef,
  type RawPixels,
  type StegoFilter,
} from "@/lib/stego-filters";

import type { StageCompare } from "./ColoursPanel";

type Kind = StegoFilter["kind"];

const KINDS: { id: Kind; label: string; text: string }[] = [
  {
    id: "plane",
    label: "Bit plane",
    text: "One bit of one colour: white = 1, black = 0. Bit 7 is the picture's outline; going down to bit 0 it turns into grain. Hidden data makes the lowest bits flat, even noise, often only in one part (usually starting at the top).",
  },
  {
    id: "xor",
    label: "XOR of two planes",
    text: "White where the two chosen bits differ. In a clean photo neighbouring planes still share some shape; data written into only one of them shows as a block of even noise.",
  },
  {
    id: "random",
    label: "Random colours",
    text: "Every value 0-255 of each colour gets its own random colour, so a change of just 1 becomes a jump in colour. A flat sky or wall should break up the same way everywhere; a patch that breaks up differently was changed. Press Shuffle for other colours.",
  },
];

const CHANNELS: { id: BitChannel; label: string }[] = [
  { id: "red", label: "Red" },
  { id: "green", label: "Green" },
  { id: "blue", label: "Blue" },
  { id: "alpha", label: "Alpha" },
];

const BITS = [7, 6, 5, 4, 3, 2, 1, 0];

const choice = "rounded-md border px-3 py-1.5 text-sm font-semibold transition-colors";
const picked = "border-iris bg-iris text-white";
const plain = "border-line text-ink hover:border-iris";

/** One row of colour buttons and one row of bit buttons. */
function PlanePicker({
  label,
  value,
  onChange,
  hasAlpha,
}: {
  label: string;
  value: PlaneRef;
  onChange: (plane: PlaneRef) => void;
  hasAlpha: boolean;
}) {
  return (
    <div className="space-y-2">
      <div role="group" aria-label={`${label}: colour`} className="flex flex-wrap items-center gap-2 text-sm">
        <span className="w-16 shrink-0 font-semibold text-ink">{label}</span>
        {CHANNELS.filter((c) => c.id !== "alpha" || hasAlpha).map((c) => (
          <button
            key={c.id}
            type="button"
            aria-pressed={value.channel === c.id}
            onClick={() => onChange({ ...value, channel: c.id })}
            className={`${choice} ${value.channel === c.id ? picked : plain}`}
          >
            {c.label}
          </button>
        ))}
      </div>
      <div role="group" aria-label={`${label}: bit`} className="flex flex-wrap items-center gap-1.5 text-sm">
        <span className="w-16 shrink-0 text-muted">bit</span>
        {BITS.map((bit) => (
          <button
            key={bit}
            type="button"
            aria-pressed={value.bit === bit}
            aria-label={`Bit ${bit}${bit === 0 ? " (lowest)" : bit === 7 ? " (highest)" : ""}`}
            onClick={() => onChange({ ...value, bit })}
            className={`${choice} w-9 px-0 font-mono ${value.bit === bit ? picked : plain}`}
          >
            {bit}
          </button>
        ))}
      </div>
    </div>
  );
}

export default function StegoFiltersBox({
  file,
  onCompare,
}: {
  /** The uploaded file itself (its exact pixels are read). */
  file: File | null;
  /** Shows a view in the image area above (null = back to the default). */
  onCompare: (compare: StageCompare | null) => void;
}) {
  const [pixels, setPixels] = useState<RawPixels | null>(null);
  const [failed, setFailed] = useState(false);
  const [kind, setKind] = useState<Kind>("plane");
  const [plane, setPlane] = useState<PlaneRef>({ channel: "red", bit: 0 });
  const [second, setSecond] = useState<PlaneRef>({ channel: "green", bit: 0 });
  const [seed, setSeed] = useState(1);
  // The fact about the view on screen, with the filter it belongs to (so an
  // old number is never shown next to a newly chosen filter).
  const [stats, setStats] = useState<{ key: string; stats: FilterStats } | null>(null);
  // For a cropped (very big) photo the view is shown here, not above.
  const [inline, setInline] = useState<string | null>(null);
  const shown = useRef<string | null>(null); // the blob address on screen now

  // 1. Read the file's exact pixels once.
  useEffect(() => {
    if (!file) return;
    let live = true;
    readRawPixels(file)
      .then((read) => live && setPixels(read))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [file]);

  // Alpha planes only when the image has transparency.
  const safePlane = (ref: PlaneRef): PlaneRef =>
    ref.channel === "alpha" && !pixels?.hasAlpha ? { ...ref, channel: "red" } : ref;
  const filter: StegoFilter =
    kind === "plane"
      ? { kind, plane: safePlane(plane) }
      : kind === "xor"
        ? { kind, a: safePlane(plane), b: safePlane(second) }
        : { kind, seed };
  const key = JSON.stringify(filter); // one stable value for the effect below

  // 2. Make the view and show it. At most one is made at a time: while one
  //    is busy only the NEWEST request waits (same queue as the Colours tab).
  const queue = useRef<{ busy: boolean; next: (() => Promise<void>) | null; mounted: boolean }>({
    busy: false,
    next: null,
    mounted: true,
  });
  useEffect(() => {
    if (!pixels) return;
    const wanted = JSON.parse(key) as StegoFilter;
    const job = async () => {
      const made = await renderFilter(pixels, wanted);
      if (!queue.current.mounted) return URL.revokeObjectURL(made.src);
      const label = filterLabel(wanted);
      if (pixels.cropped) {
        setInline(made.src);
      } else {
        onCompare({ src: made.src, label, alt: `${label} of every pixel` });
      }
      setStats({ key, stats: made.stats });
      if (shown.current) URL.revokeObjectURL(shown.current);
      shown.current = made.src;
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
  }, [pixels, key, onCompare]);

  // Leaving the tab: give the image area back and free the picture.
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

  const info = KINDS.find((item) => item.id === kind)!;

  return (
    <section aria-label="Viewer filters" className="mt-6">
      <h3 className="font-display text-base font-bold">Viewer filters</h3>
      <p className="mt-1 text-sm text-muted">
        Look at the bits yourself, as the StegSolve tool does. The view is shown in the image above: drag the slider to
        wipe it against the photo and turn on the magnifier to look closer. These views do not change the score.
      </p>

      {!file || failed ? (
        <p className="mt-3 rounded-md border border-line bg-paper px-4 py-3 text-sm text-ink">
          This browser could not read the file&apos;s exact pixels (most browsers cannot open HEIC files). The bit
          planes above, made on the server, still show the lowest bits.
        </p>
      ) : !pixels ? (
        <p className="mt-3 text-sm text-muted">Reading the pixels…</p>
      ) : (
        <>
          {/* ---- 1. Choose a filter ---- */}
          <div role="group" aria-label="Filter" className="mt-3 flex flex-wrap gap-2">
            {KINDS.map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={kind === item.id}
                onClick={() => setKind(item.id)}
                className={`${choice} ${kind === item.id ? picked : plain}`}
              >
                {item.label}
              </button>
            ))}
          </div>
          <p className="mt-3 max-w-[70ch] text-sm leading-relaxed text-ink">
            <span className="font-semibold">{info.label}.</span> {info.text}
          </p>

          {/* ---- 2. Its settings ---- */}
          <div className="mt-4 space-y-4 rounded-md border border-line p-4">
            {kind !== "random" && (
              <PlanePicker
                label={kind === "xor" ? "First" : "Plane"}
                value={safePlane(plane)}
                onChange={setPlane}
                hasAlpha={pixels.hasAlpha}
              />
            )}
            {kind === "xor" && (
              <PlanePicker label="Second" value={safePlane(second)} onChange={setSecond} hasAlpha={pixels.hasAlpha} />
            )}
            {kind === "random" && (
              <button type="button" onClick={() => setSeed((now) => now + 3)} className={`${choice} ${plain}`}>
                Shuffle colours
              </button>
            )}
            <p className="text-sm text-muted" aria-live="polite">
              Showing <span className="font-semibold text-ink">{filterLabel(filter)}</span>
              {stats?.key === key && stats.stats.ones != null && (
                <> · {(stats.stats.ones * 100).toFixed(1)}% of pixels white</>
              )}
            </p>
          </div>

          {/* ---- 3. A very big photo: the view is shown here ---- */}
          {pixels.cropped && (
            <>
              <p className="mt-4 text-sm text-muted">
                This photo is very big ({pixels.fullWidth} × {pixels.fullHeight}), so only its top {pixels.height} rows
                are read, without shrinking (shrinking would mix up the bits). Simple hiding tools start writing at the
                top. The view is shown here because it would not line up with the whole photo above.
              </p>
              {inline && (
                // eslint-disable-next-line @next/next/no-img-element -- a blob URL made in the browser
                <img
                  src={inline}
                  alt={`${filterLabel(filter)} of the top ${pixels.height} rows`}
                  className="mt-3 w-full rounded-sm border border-line [image-rendering:pixelated]"
                />
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
