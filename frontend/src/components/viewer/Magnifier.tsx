"use client";
/**
 * Magnifier.tsx  -  a round lens that enlarges the photo, pixel by pixel.
 *
 * WHAT IT DOES:
 *   When it is on, moving the mouse (or a finger, or the arrow keys) over the
 *   photo shows a round lens with that spot enlarged 2x to 16x. Pixels stay
 *   sharp squares (no smoothing), so JPEG blocks, seams and pasted edges are
 *   visible as they really are.
 *
 *   "Contrast boost" stretches the colours around the lens's own average, so
 *   faint differences become strong: a soft edge where something was pasted,
 *   noise that changes from one area to the next, a smooth patch where
 *   something was removed. (Forensically and FotoForensics' magnifiers do the
 *   same kind of thing.)
 *
 *   Under the photo it shows the position and colour of the pixel in the
 *   lens's centre.
 *
 *   When a compare image is shown (ELA, noise ...), the lens enlarges the
 *   image on the side of the slider the pointer is on.
 *
 * HOW: everything happens in the browser on a <canvas>; nothing is sent
 * anywhere. Only the small area under the lens is processed on each move.
 * The images are the page's own blob:/data: addresses, so the canvas may
 * read their pixels.
 */

import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

export const ZOOMS = [2, 4, 8, 16] as const;
export const BOOSTS = [1, 2, 4, 8] as const;

export interface MagnifierSettings {
  on: boolean;
  zoom: (typeof ZOOMS)[number];
  /** 1 = off; 2, 4, 8 = how much the colours are stretched. */
  boost: (typeof BOOSTS)[number];
}

export const DEFAULT_MAGNIFIER: MagnifierSettings = { on: false, zoom: 4, boost: 1 };

/** The pixel under the lens's centre, in the image's own pixels. */
export interface PixelReadout {
  x: number;
  y: number;
  rgb: [number, number, number];
}

const LENS = 176; // lens size on screen, CSS pixels
const STEP = 0.01; // arrow keys move 1% of the image (Shift: 5%)

function useLoadedImage(src: string | undefined) {
  const [image, setImage] = useState<HTMLImageElement | null>(null);
  useEffect(() => {
    if (!src) return;
    let live = true;
    const img = new Image();
    img.onload = () => live && setImage(img);
    img.src = src;
    return () => {
      live = false;
    };
  }, [src]);
  return src ? image : null;
}

/**
 * Stretch each colour channel around its average in the area:
 * new = average + (old - average) * boost, clipped to 0..255. The area keeps
 * its own colour; only the differences inside it grow.
 */
function boostContrast(data: Uint8ClampedArray, boost: number) {
  const mean = [0, 0, 0];
  const count = data.length / 4;
  for (let i = 0; i < data.length; i += 4) {
    mean[0] += data[i];
    mean[1] += data[i + 1];
    mean[2] += data[i + 2];
  }
  for (let c = 0; c < 3; c++) mean[c] /= count;
  for (let i = 0; i < data.length; i += 4) {
    for (let c = 0; c < 3; c++) data[i + c] = mean[c] + (data[i + c] - mean[c]) * boost; // clamped by the array type
  }
}

/** The lens itself: an overlay that covers the image box exactly. */
export function MagnifierLens({
  src,
  compareSrc,
  split,
  settings,
  onReadout,
}: {
  src: string;
  /** The compare image and the slider (in %): left of it shows the compare image. */
  compareSrc?: string;
  split: number;
  settings: MagnifierSettings;
  onReadout: (readout: PixelReadout | null) => void;
}) {
  const original = useLoadedImage(src);
  const compared = useLoadedImage(compareSrc);
  const canvas = useRef<HTMLCanvasElement>(null);
  const scratch = useRef<HTMLCanvasElement | null>(null);
  // Pointer position as a fraction (0-1) of the image box; null = not over it.
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);

  const draw = useCallback(() => {
    const lens = canvas.current;
    if (!lens || !at) return;
    const image = compared && compareSrc && at.x * 100 < split ? compared : original;
    if (!image) return;

    const ratio = window.devicePixelRatio || 1;
    const size = Math.round(LENS * ratio);
    if (lens.width !== size) {
      lens.width = size;
      lens.height = size;
    }

    // The area of the image under the lens, in the image's own pixels.
    // `zoom` screen pixels per image pixel.
    const span = Math.max(2, Math.ceil(LENS / settings.zoom));
    const cx = Math.floor(at.x * image.naturalWidth);
    const cy = Math.floor(at.y * image.naturalHeight);
    const left = cx - Math.floor(span / 2);
    const top = cy - Math.floor(span / 2);

    // 1. Copy that small area into a scratch canvas (1:1).
    scratch.current ??= document.createElement("canvas");
    const small = scratch.current;
    small.width = span;
    small.height = span;
    const sctx = small.getContext("2d", { willReadFrequently: true });
    if (!sctx) return;
    sctx.fillStyle = "#0e1630"; // outside the image: dark
    sctx.fillRect(0, 0, span, span);
    sctx.drawImage(image, left, top, span, span, 0, 0, span, span);

    // 2. The centre pixel's colour (before any boost) for the readout.
    const centre = sctx.getImageData(cx - left, cy - top, 1, 1).data;
    onReadout({
      x: Math.min(Math.max(cx, 0), image.naturalWidth - 1),
      y: Math.min(Math.max(cy, 0), image.naturalHeight - 1),
      rgb: [centre[0], centre[1], centre[2]],
    });

    // 3. Contrast boost on the small area only (cheap).
    if (settings.boost > 1) {
      const pixels = sctx.getImageData(0, 0, span, span);
      boostContrast(pixels.data, settings.boost);
      sctx.putImageData(pixels, 0, 0);
    }

    // 4. Enlarge it into the lens with hard pixel edges.
    const ctx = lens.getContext("2d");
    if (!ctx) return;
    ctx.imageSmoothingEnabled = false;
    const scale = settings.zoom * ratio;
    const offset = size / 2 - (cx - left + 0.5) * scale; // centre pixel in the middle
    ctx.clearRect(0, 0, size, size);
    ctx.drawImage(small, offset, offset, span * scale, span * scale);

    // A small square around the centre pixel.
    ctx.strokeStyle = "rgba(255,159,28,0.95)";
    ctx.lineWidth = Math.max(1, ratio);
    const half = Math.max(scale, 4 * ratio) / 2;
    ctx.strokeRect(size / 2 - half, size / 2 - half, half * 2, half * 2);
  }, [at, compared, compareSrc, onReadout, original, settings.boost, settings.zoom, split]);

  useEffect(() => {
    const frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [draw]);

  const move = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    setAt({
      x: Math.min(Math.max((event.clientX - box.left) / box.width, 0), 0.9999),
      y: Math.min(Math.max((event.clientY - box.top) / box.height, 0), 0.9999),
    });
  };

  const key = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? STEP * 5 : STEP;
    const moves: Record<string, [number, number]> = {
      ArrowLeft: [-step, 0],
      ArrowRight: [step, 0],
      ArrowUp: [0, -step],
      ArrowDown: [0, step],
    };
    const delta = moves[event.key];
    if (!delta) return;
    event.preventDefault();
    setAt((now) => {
      const from = now ?? { x: 0.5, y: 0.5 };
      return {
        x: Math.min(Math.max(from.x + delta[0], 0), 0.9999),
        y: Math.min(Math.max(from.y + delta[1], 0), 0.9999),
      };
    });
  };

  return (
    <div
      // Covers the image exactly. Focusable, so the lens can be moved with
      // the arrow keys too.
      tabIndex={0}
      role="application"
      aria-label="Magnifier. Move the pointer over the photo, or use the arrow keys (Shift for bigger steps)."
      className="absolute inset-0 z-20 cursor-none touch-none outline-none focus-visible:ring-2 focus-visible:ring-iris"
      onPointerMove={move}
      onPointerDown={move}
      onPointerLeave={(event) => {
        // A finger lifted keeps the lens where it was; a mouse that leaves hides it.
        if (event.pointerType !== "mouse") return;
        setAt(null);
        onReadout(null);
      }}
      onKeyDown={key}
      onFocus={() => setAt((now) => now ?? { x: 0.5, y: 0.5 })}
    >
      {at && (
        <canvas
          ref={canvas}
          aria-hidden
          className="pointer-events-none absolute rounded-full border-2 border-white bg-ink shadow-[0_0_0_1px_rgb(14_22_48/0.5),0_10px_30px_rgb(14_22_48/0.35)]"
          style={{
            width: LENS,
            height: LENS,
            left: `calc(${at.x * 100}% - ${LENS / 2}px)`,
            top: `calc(${at.y * 100}% - ${LENS / 2}px)`,
          }}
        />
      )}
    </div>
  );
}

/** The controls under the photo: on/off, zoom, contrast boost, readout. */
export function MagnifierToolbar({
  settings,
  onChange,
  readout,
}: {
  settings: MagnifierSettings;
  /** Called with only the setting that changed. */
  onChange: (change: Partial<MagnifierSettings>) => void;
  readout: PixelReadout | null;
}) {
  const choice = "rounded-md border px-2.5 py-1 text-xs font-semibold transition-colors";
  const picked = "border-iris bg-iris text-white";
  const plain = "border-line text-ink hover:border-iris";

  return (
    <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-3 text-sm">
      <button
        type="button"
        aria-pressed={settings.on}
        onClick={() => onChange({ on: !settings.on })}
        className={`inline-flex items-center gap-2 rounded-md border px-3.5 py-2 font-semibold transition-colors ${
          settings.on ? picked : "border-line text-iris hover:border-iris"
        }`}
      >
        {/* magnifying glass */}
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
          <circle cx="11" cy="11" r="6.5" />
          <path d="m16 16 4.5 4.5" />
        </svg>
        Magnifier {settings.on ? "on" : "off"}
      </button>

      {settings.on && (
        <>
          <div role="group" aria-label="Zoom" className="flex items-center gap-1.5">
            <span className="mr-1 text-muted">Zoom</span>
            {ZOOMS.map((zoom) => (
              <button
                key={zoom}
                type="button"
                aria-pressed={settings.zoom === zoom}
                onClick={() => onChange({ zoom })}
                className={`${choice} ${settings.zoom === zoom ? picked : plain}`}
              >
                {zoom}x
              </button>
            ))}
          </div>

          <div role="group" aria-label="Contrast boost" className="flex items-center gap-1.5">
            <span className="mr-1 text-muted">Contrast boost</span>
            {BOOSTS.map((boost) => (
              <button
                key={boost}
                type="button"
                aria-pressed={settings.boost === boost}
                onClick={() => onChange({ boost })}
                className={`${choice} ${settings.boost === boost ? picked : plain}`}
              >
                {boost === 1 ? "Off" : `${boost}x`}
              </button>
            ))}
          </div>

          <p className="font-mono text-xs text-muted" aria-label="Pixel under the lens">
            {readout ? (
              <>
                x {readout.x}, y {readout.y} · RGB {readout.rgb.join(" ")}
                <span
                  aria-hidden
                  className="ml-2 inline-block h-3 w-3 translate-y-0.5 rounded-sm border border-line"
                  style={{ background: `rgb(${readout.rgb.join(",")})` }}
                />
              </>
            ) : (
              "Point at the photo"
            )}
          </p>
        </>
      )}
    </div>
  );
}
