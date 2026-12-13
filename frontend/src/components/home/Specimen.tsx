/**
 * Specimen.tsx  -  the sample "photo print" shown in the empty drop area.
 *
 * WHAT IT DOES:
 *   Shows a real photo (a fjord at sunset, see DemoPhoto.tsx), slightly
 *   tilted like a print lying on the light table, with two saffron evidence
 *   tags on it and a dashed ring around one "suspicious" spot. The card next
 *   to it is labelled "Example result": the marks are a demo, not a real
 *   verdict on this photo.
 *   Next to it, a small sample findings card explains the two tags.
 *   Together they show a first-time visitor what NetraAI gives back: marked-up
 *   evidence, and a plain explanation for each mark.
 *
 *   One teal scan line sweeps across the print ONCE when the page loads (the
 *   only automatic animation on the page). People who asked their system to
 *   reduce motion do not see it move (see globals.css).
 *
 *   Pure decoration, so it is hidden from screen readers (aria-hidden).
 */

import DemoPhoto from "@/components/home/DemoPhoto";

function Tag({ n, className }: { n: number; className: string }) {
  return (
    <span
      className={`absolute grid size-6 place-items-center rounded-full bg-tag text-xs font-bold text-tag-ink ring-[3px] ring-tag/30 ${className}`}
    >
      {n}
    </span>
  );
}

export default function Specimen() {
  return (
    <div aria-hidden className="relative">
      {/* ---------- the tilted print ---------- */}
      <div className="relative -rotate-3 rounded-[3px] bg-surface p-2 pb-6 shadow-[0_1px_0_#dde2ec,0_14px_30px_-14px_rgb(14_22_48/0.35)]">
        <div className="relative overflow-hidden">
          {/* The example photo (the first thing visitors see, so it loads at once). */}
          <DemoPhoto name="fjord" priority sizes="(min-width: 640px) 176px, 144px" className="w-36 sm:w-44" />
          {/* Dashed ring on the example "edited" spot (the boulder). */}
          <span className="absolute left-[71%] top-[59%] size-12 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-dashed border-tag" />
          {/* The single scan line (animation defined in globals.css). */}
          <span className="scan-once pointer-events-none absolute inset-y-0 left-0 w-0.5 bg-iris shadow-[0_0_12px_2px_rgb(11_122_117/0.5)]" />
        </div>

        {/* Saffron evidence tags, placed on the print. */}
        <Tag n={1} className="left-[78%] top-[50%]" />
        <Tag n={2} className="left-[86%] top-[24%]" />
      </div>

      {/* ---------- the sample findings card (hidden on phones) ---------- */}
      {/* Sits off the print's lower-LEFT corner, where it covers no tag. */}
      <div className="absolute right-[80%] top-[60%] hidden w-44 rounded-md border border-line bg-surface p-3 text-left shadow-[0_14px_30px_-16px_rgb(14_22_48/0.4)] sm:block">
        <p className="text-[11px] font-medium text-muted">Example result</p>
        <ul className="mt-2 space-y-2 text-xs">
          <li className="flex items-start gap-2">
            <span className="grid size-4 shrink-0 place-items-center rounded-full bg-tag text-[9px] font-bold text-tag-ink">
              1
            </span>
            <span>
              <span className="font-semibold text-ink">Edited area</span> <span className="font-semibold text-bad">High</span>
            </span>
          </li>
          <li className="flex items-start gap-2">
            <span className="grid size-4 shrink-0 place-items-center rounded-full bg-tag text-[9px] font-bold text-tag-ink">
              2
            </span>
            <span>
              <span className="font-semibold text-ink">GPS doesn&rsquo;t match</span>{" "}
              <span className="font-semibold text-warn">Medium</span>
            </span>
          </li>
        </ul>
      </div>
    </div>
  );
}
