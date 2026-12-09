"use client";
/**
 * Hero.tsx  -  the first thing a visitor sees on the home page.
 *
 * WHAT IT DOES:
 *   Two columns (stacked on phones, text first):
 *     LEFT   the promise in one big line, one sentence of explanation,
 *            the two actions, and the four things NetraAI checks
 *     RIGHT  the light table with the drop area (and the sample print)
 *   The visitor can start in either place: drop a photo on the table, or
 *   press "Choose an image".
 *
 * HOW "Choose an image" WORKS:
 *   The drop area has a hidden <input type="file" id="image-upload">.
 *   The button simply "clicks" that input, so both open the SAME picker and
 *   the chosen file goes through the same checks.
 */

import Link from "next/link";
import type { ReactNode } from "react";

import UploadDropzone from "@/components/upload/UploadDropzone";
import LightTable from "@/components/viewer/LightTable";

const INPUT_ID = "image-upload";

/* ---- Tiny line icons (24x24, drawn with the current text colour) -------- */
const iconProps = {
  width: 18,
  height: 18,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true,
};

const CHECKS: { label: string; icon: ReactNode }[] = [
  {
    label: "Edits and cloned areas",
    // two overlapping squares: a copied region
    icon: (
      <svg {...iconProps}>
        <rect x="3" y="3" width="12" height="12" rx="1.5" />
        <rect x="9" y="9" width="12" height="12" rx="1.5" strokeDasharray="3 2.5" />
      </svg>
    ),
  },
  {
    label: "Hidden files and code",
    // a file with code brackets
    icon: (
      <svg {...iconProps}>
        <path d="M14 3H6a1.5 1.5 0 0 0-1.5 1.5v15A1.5 1.5 0 0 0 6 21h12a1.5 1.5 0 0 0 1.5-1.5V8.5Z" />
        <path d="M14 3v5.5h5.5M10 13l-2 2 2 2M14 13l2 2-2 2" />
      </svg>
    ),
  },
  {
    label: "Where it was taken",
    // a map pin
    icon: (
      <svg {...iconProps}>
        <path d="M12 21s7-6.2 7-11.5a7 7 0 0 0-14 0C5 14.8 12 21 12 21Z" />
        <circle cx="12" cy="9.5" r="2.5" />
      </svg>
    ),
  },
  {
    label: "Which phone or camera",
    // a camera
    icon: (
      <svg {...iconProps}>
        <path d="M4 8h3l1.6-2.5h6.8L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1Z" />
        <circle cx="12" cy="13" r="3.5" />
      </svg>
    ),
  },
];

interface HeroProps {
  onFile: (file: File) => void;
}

export default function Hero({ onFile }: HeroProps) {
  const openPicker = () => document.getElementById(INPUT_ID)?.click();

  return (
    // `relative isolate` creates a layer, so the grid backdrop (-z-10) sits
    // behind the hero content but still above the page background.
    <div className="relative isolate grid items-center gap-12 pb-20 pt-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:gap-16 lg:pt-20">
      {/* Backdrop: faint graph-paper lines, like a cutting mat on the light
          table, fading out towards the edges. Pure decoration. */}
      <div
        aria-hidden
        className="absolute -inset-x-6 inset-y-0 -z-10 opacity-60 [mask-image:radial-gradient(ellipse_70%_65%_at_65%_45%,black,transparent)]"
        style={{
          backgroundImage:
            "linear-gradient(to right, #dde2ec 1px, transparent 1px), linear-gradient(to bottom, #dde2ec 1px, transparent 1px)",
          backgroundSize: "32px 32px",
        }}
      />

      {/* ================= LEFT: the promise ================= */}
      <div>
        <h1 className="font-display text-5xl font-extrabold leading-[0.96] tracking-[-0.04em] sm:text-6xl lg:text-[4.5rem]">
          Every photo leaves a trace.
        </h1>
        <p className="mt-6 max-w-[44ch] text-lg leading-relaxed text-muted">
          NetraAI reads it. Drop an image to find out whether it was edited, what it hides, and where and how it
          was taken.
        </p>

        <div className="mt-9 flex flex-wrap items-center gap-x-7 gap-y-4">
          <button
            type="button"
            onClick={openPicker}
            className="inline-flex items-center gap-2.5 rounded-md bg-iris px-6 py-3.5 font-display text-[15px] font-semibold text-white shadow-[0_10px_24px_-12px_rgb(11_122_117/0.9)] transition-colors hover:bg-iris/90"
          >
            {/* upload arrow */}
            <svg {...iconProps} width={18} height={18} strokeWidth={2.2}>
              <path d="M12 16V4M7 9l5-5 5 5M5 20h14" />
            </svg>
            Choose an image
          </button>
          <a
            href="#how-it-works"
            className="font-display text-[15px] font-semibold text-ink underline decoration-line decoration-2 underline-offset-[6px] transition-colors hover:decoration-iris"
          >
            See how it works
          </a>
        </div>
        <p className="mt-4 text-sm text-muted">No sign-up needed.</p>

        {/* What gets checked. A real list, so screen readers say "4 items". */}
        <ul className="mt-10 grid max-w-md grid-cols-1 gap-x-6 gap-y-3.5 border-t border-line pt-6 text-sm font-medium sm:grid-cols-2">
          {CHECKS.map((check) => (
            <li key={check.label} className="flex items-center gap-2.5">
              <span className="grid size-8 shrink-0 place-items-center rounded-md bg-iris-soft text-iris">
                {check.icon}
              </span>
              {check.label}
            </li>
          ))}
        </ul>
      </div>

      {/* ================= RIGHT: the light table ================= */}
      <div className="min-w-0">
        <LightTable>
          <UploadDropzone onFile={onFile} inputId={INPUT_ID} />
        </LightTable>
        <p className="mt-3 text-sm text-muted">
          Your image is analysed and not saved.{" "}
          <Link href="/privacy" className="font-medium text-iris underline-offset-2 hover:underline">
            Privacy
          </Link>
        </p>
      </div>
    </div>
  );
}
