"use client";
/**
 * page.tsx  -  the NetraAI home page (address: "/").
 *
 * WHAT IT DOES:
 *   The top of the page changes with the analysis status:
 *     idle         -> the Hero (big promise + the drop area)
 *     anything else-> the Workbench, two zones:
 *                     LEFT  the case file: progress, error, or the verdict,
 *                           risk ruler and findings
 *                     RIGHT the light table with the uploaded image and its
 *                           numbered markers
 *   Words on the left and the picture on the right, in BOTH states, so the
 *   layout does not jump around when you upload.
 *   All data comes from the shared store (store/analysis-store.ts), so this
 *   page holds no state of its own.
 *
 *   Below come the "How it works" and "About" sections, which the navbar
 *   links jump to. On narrow screens every two-column part stacks.
 */

import Hero from "@/components/home/Hero";
import FindingsList, { EvidenceTag } from "@/components/report/FindingsList";
import RiskRuler from "@/components/report/RiskRuler";
import About from "@/components/sections/About";
import HowItWorks from "@/components/sections/HowItWorks";
import LightTable from "@/components/viewer/LightTable";
import { formatBytes } from "@/lib/format";
import { getMarker } from "@/lib/markers";
import { useAnalysisStore } from "@/store/analysis-store";
import type { Verdict } from "@/types/api";

/** Word colour and one-line meaning for each overall verdict. */
const VERDICT: Record<Verdict, { label: string; colour: string; meaning: string }> = {
  unchecked: {
    label: "No verdict yet",
    colour: "text-muted",
    meaning:
      "The first checks ran (see the findings below), but more tools are needed before NetraAI gives an overall verdict. This is not an all-clear.",
  },
  authentic: { label: "Authentic", colour: "text-ok", meaning: "No signs of editing or hidden data were found." },
  suspicious: { label: "Suspicious", colour: "text-warn", meaning: "Some findings need a closer look." },
  manipulated: { label: "Manipulated", colour: "text-bad", meaning: "There are strong signs this image was edited." },
  malicious: {
    label: "Malicious",
    colour: "text-bad",
    meaning: "This file hides dangerous content. Do not open it outside a safe environment.",
  },
};

export default function Home() {
  // Read each value we need from the store. Each line makes this page
  // re-draw only when THAT value changes.
  const status = useAnalysisStore((s) => s.status);
  const previewUrl = useAnalysisStore((s) => s.previewUrl);
  const result = useAnalysisStore((s) => s.result);
  const error = useAnalysisStore((s) => s.error);
  const analyze = useAnalysisStore((s) => s.analyze);
  const reset = useAnalysisStore((s) => s.reset);

  const verdict = result ? VERDICT[result.verdict] : null;

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col px-6">
      {/* The navbar lives in layout.tsx. Its links jump to the sections
          below by their id: home, how-it-works, about. */}
      <section id="home" aria-label="Analyse an image">
        {status === "idle" ? (
          <Hero onFile={analyze} />
        ) : (
          <div className="grid gap-10 pb-16 pt-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
            {/* =============== LEFT: the case file =============== */}
            <div className="min-w-0 lg:order-1 order-2">
              {/* ---- Working ---- */}
              {status === "loading" && (
                <div role="status">
                  <h1 className="font-display text-5xl font-extrabold leading-none tracking-tight">Analysing</h1>
                  <p className="mt-4 text-muted">Checking your image. This usually takes a few seconds.</p>
                </div>
              )}

              {/* ---- Something went wrong ---- */}
              {status === "error" && (
                <div role="alert">
                  <h1 className="font-display text-5xl font-extrabold leading-none tracking-tight text-bad">
                    Analysis failed
                  </h1>
                  <p className="mt-4 text-ink">{error}</p>
                </div>
              )}

              {/* ---- Done ---- */}
              {status === "success" && result && verdict && (
                <div className="flex flex-col gap-6">
                  <div>
                    <h1 className={`font-display text-6xl font-extrabold leading-none tracking-tight ${verdict.colour}`}>
                      {verdict.label}
                    </h1>
                    <p className="mt-3 max-w-[44ch] text-muted">{verdict.meaning}</p>
                  </div>

                  <RiskRuler score={result.risk_score} />

                  <FindingsList findings={result.findings} />
                </div>
              )}

              {/* ---- Start over ---- */}
              {(status === "success" || status === "error") && (
                <button
                  type="button"
                  onClick={reset}
                  className="mt-8 rounded-md bg-iris px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-iris/90"
                >
                  {status === "error" ? "Choose another image" : "Analyse another image"}
                </button>
              )}
            </div>

            {/* =============== RIGHT: the light table =============== */}
            <div className="order-1 min-w-0 lg:order-2">
              <LightTable>
                {previewUrl && (
                  <div className="flex min-h-[22rem] items-center justify-center p-6">
                    {/* This box hugs the image, so a marker's x/y (0 to 1)
                        lines up with the picture itself. */}
                    <div className="relative inline-block max-w-full">
                      {/* A plain <img> on purpose: the picture is a temporary
                          local "blob:" address, which next/image can't optimise. */}
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={previewUrl}
                        alt="The image you uploaded"
                        className={`block max-h-[28rem] w-auto max-w-full ${status === "loading" ? "opacity-60" : ""}`}
                      />
                      {/* One saffron tag per finding that points at a spot.
                          The number matches the finding's number in the list. */}
                      {result?.findings.map((finding, index) => {
                        const marker = getMarker(finding);
                        if (!marker) return null;
                        return (
                          // The wrapper puts the tag at the marker's x/y (as % of the image).
                          <span
                            key={`${finding.tool}-${index}`}
                            className="absolute -translate-x-1/2 -translate-y-1/2 rounded-full shadow-[0_0_0_3px_rgb(255_159_28/0.35)]"
                            style={{ left: `${marker.x * 100}%`, top: `${marker.y * 100}%` }}
                          >
                            <EvidenceTag number={index + 1} />
                          </span>
                        );
                      })}
                    </div>
                  </div>
                )}
              </LightTable>

              {/* File facts under the plate, like a caption on an evidence photo. */}
              {result && (
                <div className="mt-3 text-sm text-muted">
                  {/* React escapes all text, so even a strange filename can never run as code. */}
                  <p className="break-all">
                    <span className="font-medium text-ink">{result.file.filename}</span>
                    {" · "}
                    {result.file.width && result.file.height
                      ? `${result.file.width} × ${result.file.height} px · `
                      : ""}
                    {formatBytes(result.file.size_bytes)}
                    {" · "}
                    {result.file.mime_type}
                  </p>
                  <p className="mt-1 break-all font-mono text-xs">SHA-256 {result.file.sha256}</p>
                </div>
              )}
            </div>
          </div>
        )}
      </section>

      <HowItWorks />
      <About />
    </main>
  );
}
