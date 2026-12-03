"use client";
/**
 * HiddenPixelsDemo.tsx  -  a hands-on example of what "hidden pixels" are.
 *
 * WHAT IT DOES:
 *   Shows a small sample picture made right here in code (no image file):
 *   a logo on a transparent background. The grey-and-white checkerboard is
 *   how apps draw "transparent".
 *
 *   One switch: "Show hidden pixels". Turning it on shows what a forensic
 *   tool sees when it ignores transparency: under the "empty" transparent
 *   area, the colour values still hold a secret message. Turn it off and
 *   it is invisible again, exactly like in every normal image viewer.
 *
 *   It teaches the idea in five seconds, for every visitor, even when their
 *   own image has nothing hidden.
 *
 * WHY "use client": the switch is state.
 */

import { useState } from "react";

/** The checkerboard apps use to draw "transparent". */
const CHECKERBOARD: React.CSSProperties = {
  backgroundColor: "#ffffff",
  backgroundImage:
    "linear-gradient(45deg, #dde2ec 25%, transparent 25%), linear-gradient(-45deg, #dde2ec 25%, transparent 25%), linear-gradient(45deg, transparent 75%, #dde2ec 75%), linear-gradient(-45deg, transparent 75%, #dde2ec 75%)",
  backgroundSize: "16px 16px",
  backgroundPosition: "0 0, 0 8px, 8px -8px, -8px 0px",
};

export default function HiddenPixelsDemo() {
  const [revealed, setRevealed] = useState(false);

  return (
    <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] items-center gap-10">
      {/* ---------- the sample picture ---------- */}
      <div className="relative aspect-[4/3] overflow-hidden rounded-md border border-line" style={CHECKERBOARD}>
        {/* What is stored under the transparent area. Only drawn when
            "revealed": in a normal viewer these pixels are invisible. */}
        <div
          aria-hidden={!revealed}
          className={`absolute inset-0 grid place-items-center transition-opacity duration-300 ${revealed ? "opacity-100" : "opacity-0"}`}
          style={{ background: "linear-gradient(135deg, #4d6b7e, #9fc9c6)" }}
        >
          <p className="rotate-[-4deg] rounded-sm bg-ink/80 px-4 py-2 text-center font-mono text-sm leading-relaxed text-white">
            meeting: 7 pm, gate 3<br />
            key = 4f9a-22c1
          </p>
        </div>

        {/* The visible part of the image: a simple round logo. It is solid,
            so it shows in both views. */}
        <div className="absolute left-6 top-6 grid size-20 place-items-center rounded-full bg-iris font-display text-2xl font-extrabold text-white shadow-[0_6px_16px_-8px_rgb(14_22_48/0.6)]">
          N
        </div>
      </div>

      {/* ---------- the switch and the explanation ---------- */}
      <div>
        <button
          type="button"
          role="switch"
          aria-checked={revealed}
          onClick={() => setRevealed((r) => !r)}
          className="group inline-flex items-center gap-3"
        >
          <span
            className={`relative h-7 w-12 rounded-full transition-colors ${revealed ? "bg-iris" : "bg-line"}`}
          >
            <span
              className={`absolute top-1 size-5 rounded-full bg-white shadow transition-transform ${revealed ? "translate-x-6" : "translate-x-1"}`}
            />
          </span>
          <span className="font-display text-[15px] font-semibold text-ink group-hover:text-iris">
            Show hidden pixels
          </span>
        </button>

        <p className="mt-4 text-sm leading-relaxed text-muted">
          {revealed ? (
            <>
              <span className="font-semibold text-ink">This is what a forensic tool sees.</span> The &ldquo;empty&rdquo;
              transparent area was never empty: its pixels still store colours, and here they spell out a secret
              message. No normal viewer shows it.
            </>
          ) : (
            <>
              <span className="font-semibold text-ink">This is what everyone sees:</span> a logo on a transparent
              background. Every pixel stores a colour plus a see-through value, and invisible pixels are simply not
              drawn. Turn the switch on to ignore transparency.
            </>
          )}
        </p>
        <p className="mt-3 text-xs text-muted">Example made by NetraAI to show the idea. It is not your image.</p>
      </div>
    </div>
  );
}
