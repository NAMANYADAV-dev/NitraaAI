"use client";
/**
 * page.tsx  -  the NetraAI home page (address: "/").
 *
 * WHAT IT DOES:
 *   Shows one of three screens, depending on the analysis status in the
 *   shared store (store/analysis-store.ts):
 *
 *     idle            HOME: the Hero with the drop area, then the
 *                     "How it works" and "About" sections
 *     loading / error a calm status screen with the chosen image
 *     success         the RESULTS screen (components/results/ResultsView):
 *                     case header, tool tabs, image + details, findings
 *
 *   "How it works" and "About" belong to the home screen only: once you are
 *   looking at a result they would only be in the way.
 *
 *   This page holds no state of its own.
 */

import { useEffect, useRef, useState } from "react";

import Hero from "@/components/home/Hero";
import ResultsView from "@/components/results/ResultsView";
import About from "@/components/sections/About";
import HowItWorks from "@/components/sections/HowItWorks";
import LightTable from "@/components/viewer/LightTable";
import { useAnalysisStore } from "@/store/analysis-store";

export default function Home() {
  // Read each value we need from the store. Each line makes this page
  // re-draw only when THAT value changes.
  const status = useAnalysisStore((s) => s.status);
  const previewUrl = useAnalysisStore((s) => s.previewUrl);
  const result = useAnalysisStore((s) => s.result);
  const error = useAnalysisStore((s) => s.error);
  const analyze = useAnalysisStore((s) => s.analyze);
  const reset = useAnalysisStore((s) => s.reset);

  // HEIC (iPhone) and TIFF show only in Safari. While analysing, a picture
  // the browser cannot draw is swapped for a short note (this remembers
  // WHICH preview failed, so the next image is tried again). The results
  // use the server's JPEG copy (result.preview) instead.
  const [brokenPreview, setBrokenPreview] = useState<string | null>(null);
  const shownUrl = result?.preview ?? previewUrl;

  // Every screen change starts at the top of the page (e.g. after dropping
  // an image half-way down, or pressing "Analyse another image").
  // Only when the screen really CHANGES, not when the page first appears:
  // a link such as /#about (e.g. from the Privacy page) must still land on
  // its section. (Comparing with the last status, rather than a "first
  // time" flag, also works when React runs effects twice while developing.)
  const lastStatus = useRef(status);
  useEffect(() => {
    if (lastStatus.current === status) return;
    lastStatus.current = status;
    window.scrollTo({ top: 0 });
  }, [status]);

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col px-6">
      {/* The navbar (layout.tsx) links to these ids on the home screen. */}
      <section id="home" aria-label="NetraAI">
        {/* ================= HOME ================= */}
        {status === "idle" && <Hero onFile={analyze} />}

        {/* ================= RESULTS ================= */}
        {status === "success" && result && shownUrl && (
          <ResultsView result={result} previewUrl={shownUrl} onReset={reset} />
        )}

        {/* ================= WORKING / FAILED ================= */}
        {(status === "loading" || status === "error") && (
          <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)] items-center gap-12 py-16">
            <div role={status === "loading" ? "status" : "alert"}>
              <h1
                className={`font-display text-5xl font-extrabold leading-none tracking-tight ${status === "error" ? "text-bad" : ""}`}
              >
                {status === "loading" ? "Analysing" : "Analysis failed"}
              </h1>
              <p className="mt-4 max-w-[44ch] leading-relaxed text-muted">
                {status === "loading"
                  ? "Running every check on your image: metadata, hashes, JPEG quality, error levels, hidden text and hidden pixels."
                  : error}
              </p>
              {status === "error" && (
                <button
                  type="button"
                  onClick={reset}
                  className="mt-8 rounded-md bg-iris px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-iris/90"
                >
                  Choose another image
                </button>
              )}
            </div>
            {previewUrl && (
              <LightTable>
                <div className="flex min-h-[22rem] items-center justify-center p-6">
                  {brokenPreview === previewUrl ? (
                    <p className="max-w-[32ch] text-center text-sm text-muted">
                      This browser can&rsquo;t show this type of picture (like HEIC). It will appear with the results.
                    </p>
                  ) : (
                    <>
                      {/* A plain <img> on purpose: a temporary local "blob:" address. */}
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={previewUrl}
                        alt="The image you uploaded"
                        onError={() => setBrokenPreview(previewUrl)}
                        className={`block max-h-[28rem] w-auto max-w-full ${status === "loading" ? "animate-pulse" : ""}`}
                      />
                    </>
                  )}
                </div>
              </LightTable>
            )}
          </div>
        )}
      </section>

      {/* Home screen only. */}
      {status === "idle" && (
        <>
          <HowItWorks />
          <About />
        </>
      )}
    </main>
  );
}
