"use client";
/**
 * WebSearchPanel.tsx  -  reverse image search (the Web search tab).
 *
 * WHAT IT DOES:
 *   Helps the user find where else the photo appears online: the first
 *   copy, the original source, edited versions. Two steps:
 *     1. "Download a clean copy": the same picture WITHOUT its hidden data
 *        (GPS position, camera, dates, every EXIF/XMP tag), so searching
 *        does not hand the photo's location to another company.
 *     2. Four buttons that open the search sites (Google Lens, Bing,
 *        Yandex, TinEye), where the user uploads the clean copy themselves.
 *
 * HOW THE CLEAN COPY IS MADE (all in the browser, nothing is sent):
 *   The picture is drawn onto a <canvas> and saved again as a JPEG. A canvas
 *   holds only pixels, so nothing hidden can come along. The browser turns
 *   the picture upright first (EXIF orientation), and see-through parts get
 *   a white background. The copy is re-saved at quality 95, so it looks the
 *   same but its bytes (and hashes) differ from the original.
 *
 * WHY NOT SEARCH FOR THE USER: these sites have no free API (Bing's closed
 *   in 2025, TinEye's and Google Cloud Vision need payment), and giving
 *   them a link would mean storing the photo online, which we never do.
 *   So the buttons only OPEN the sites; NetraAI sends them nothing.
 *
 * KEEP IT TRUE: the privacy page (app/privacy/page.tsx, "search") describes
 *   this tab. Links use rel="noopener noreferrer": the sites get no link
 *   back to this page and no referrer.
 */

import Link from "next/link";
import { useState } from "react";

import type { AnalysisResult } from "@/types/api";

import { HowToRead, ToolPanel } from "./PanelParts";

const QUALITY = 0.95;

interface Engine {
  name: string;
  url: string;
  goodAt: string;
  howTo: string;
}

const ENGINES: Engine[] = [
  {
    name: "Google Lens",
    url: "https://lens.google.com/",
    goodAt: "The biggest index. Finds places, products and pages that use the photo.",
    howTo: "Click “upload a file” and choose the clean copy.",
  },
  {
    name: "Bing Visual Search",
    url: "https://www.bing.com/visualsearch",
    goodAt: "Similar pictures and the pages they are on.",
    howTo: "Drop the clean copy into the box, or click “browse”.",
  },
  {
    name: "Yandex Images",
    url: "https://yandex.com/images/",
    goodAt: "Often the best for buildings, streets and faces, and strong in Asia and Eastern Europe.",
    howTo: "Click the camera icon in the search bar and upload the clean copy.",
  },
  {
    name: "TinEye",
    url: "https://tineye.com/",
    goodAt: "Finds exact and edited copies, and when each was first seen. Best for “where did this start?”.",
    howTo: "Upload the clean copy, then sort the results by “Oldest”.",
  },
];

/** "IMG_2041.HEIC.jpg" -> "IMG_2041-clean.jpg": safe characters only. */
function cleanName(filename: string): string {
  const base = filename.replace(/\.[^.]*$/, "").replace(/[^\w.-]+/g, "_").slice(0, 80) || "photo";
  return `${base}-clean.jpg`;
}

/** The picture as a JPEG with no hidden data. Throws if the browser cannot
 *  draw this file type (e.g. TIFF outside Safari) or it is too big. */
async function makeCleanCopy(src: string): Promise<Blob> {
  const picture = new Image();
  picture.src = src;
  await picture.decode();
  const canvas = document.createElement("canvas");
  canvas.width = picture.naturalWidth;
  canvas.height = picture.naturalHeight;
  const ctx = canvas.getContext("2d");
  if (!ctx || !canvas.width || !canvas.height) throw new Error("no canvas");
  ctx.fillStyle = "#ffffff"; // see-through parts become white, not black
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(picture, 0, 0);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", QUALITY));
  if (!blob) throw new Error("could not save");
  return blob;
}

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

function ExternalIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />
    </svg>
  );
}

export default function WebSearchPanel({ result, previewUrl }: { result: AnalysisResult; previewUrl: string }) {
  const [state, setState] = useState<"idle" | "making" | "done" | "failed">("idle");
  const [madeSize, setMadeSize] = useState<number | null>(null);
  const hasHiddenData = Boolean(result.metadata?.has_exif || result.gps?.has_gps_block);

  const onClean = async () => {
    setState("making");
    try {
      const blob = await makeCleanCopy(previewUrl);
      download(blob, cleanName(result.file.filename));
      setMadeSize(blob.size);
      setState("done");
    } catch {
      setState("failed");
    }
  };

  return (
    <ToolPanel
      title="Search the web for this photo"
      intro="Find where else this photo appears online: the first copy, the original source, or edited versions. A photo that was online years before the event it claims to show is a strong sign of a fake."
    >
      {/* ================= Step 1: clean copy ================= */}
      <div className="rounded-md border border-line bg-paper p-5">
        <p className="text-sm font-semibold uppercase tracking-[0.08em] text-iris">Step 1</p>
        <h3 className="mt-1 font-display text-lg font-bold text-ink">Download a clean copy</h3>
        <p className="mt-1.5 max-w-[65ch] text-sm leading-relaxed text-muted">
          The same picture without its hidden data: no GPS position, camera details, dates or other tags. Upload this
          copy to the search sites, so they do not learn where the photo was taken.
          {hasHiddenData && (
            <span className="font-semibold text-ink"> This photo does carry hidden data, so use the clean copy.</span>
          )}{" "}
          It is made here in your browser; nothing is sent anywhere.
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <button
            type="button"
            onClick={onClean}
            disabled={state === "making"}
            className="inline-flex items-center gap-2 rounded-md bg-iris px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-iris/90 disabled:opacity-60"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="M12 4v11M7 10l5 5 5-5M5 20h14" />
            </svg>
            {state === "making" ? "Making the copy…" : "Download a clean copy"}
          </button>
          <p role="status" className="text-sm text-muted">
            {state === "done" && madeSize !== null && (
              <>
                Saved as <span className="font-mono text-ink">{cleanName(result.file.filename)}</span> (
                {(madeSize / 1024).toFixed(0)} KB, JPEG).
              </>
            )}
            {state === "failed" &&
              "Your browser cannot make a copy of this file type. Open it in an image editor and export it as JPEG instead."}
          </p>
        </div>
      </div>

      {/* ================= Step 2: the search sites ================= */}
      <p className="mt-8 text-sm font-semibold uppercase tracking-[0.08em] text-iris">Step 2</p>
      <h3 className="mt-1 font-display text-lg font-bold text-ink">Upload it to one or more search sites</h3>
      <ul className="mt-4 grid gap-4 md:grid-cols-2">
        {ENGINES.map((engine) => (
          <li key={engine.name} className="flex flex-col rounded-md border border-line p-5">
            <p className="font-semibold text-ink">{engine.name}</p>
            <p className="mt-1 text-sm leading-relaxed text-muted">{engine.goodAt}</p>
            <p className="mt-2 text-sm leading-relaxed text-ink">{engine.howTo}</p>
            <a
              href={engine.url}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-4 inline-flex w-fit items-center gap-2 rounded-md border border-line px-3.5 py-2 text-sm font-semibold text-iris transition-colors hover:border-iris"
            >
              Open {engine.name}
              <ExternalIcon />
              <span className="sr-only">(opens in a new tab)</span>
            </a>
          </li>
        ))}
      </ul>

      <HowToRead>
        <p>
          Try more than one site: each has its own index, and a match on one is often missing on another. An earlier
          copy, a larger copy or one without a watermark usually points to the original source. No match at all does
          not prove the photo is new: it may simply never have been posted publicly.
        </p>
        <p className="mt-2">
          These are outside websites, not part of NetraAI. What you upload there follows their own rules, not ours.{" "}
          <Link href="/privacy#search" className="font-medium text-iris underline underline-offset-2 hover:text-ink">
            Privacy details
          </Link>
        </p>
      </HowToRead>
    </ToolPanel>
  );
}
