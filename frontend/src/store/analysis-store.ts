/**
 * analysis-store.ts  -  the app's shared memory for the current analysis.
 *
 * WHAT IT DOES:
 *   Keeps, in ONE place, everything the screens need to know:
 *     - which image the user chose (and a preview of it)
 *     - what is happening now: idle / loading / success / error
 *     - the AnalysisResult from the backend, or an error message
 *   Any component can read it or change it, so the upload box, the image
 *   viewer and the result tabs always show the same data.
 *
 * HOW A COMPONENT USES IT:
 *   const status = useAnalysisStore((s) => s.status);   // read one value
 *   const analyze = useAnalysisStore((s) => s.analyze); // get an action
 *   analyze(file);                                      // start an analysis
 *
 * WHY zustand:
 *   It is a tiny store library. `create(...)` returns a hook; no providers or
 *   boilerplate. Reading ONE value like `(s) => s.status` also means the
 *   component re-renders only when that value changes.
 */

import { create } from "zustand";

import { analyzeImage, ApiRequestError } from "@/lib/api-client";
import type { AnalysisResult } from "@/types/api";

/** The four situations the screen can be in. */
export type AnalysisStatus = "idle" | "loading" | "success" | "error";

interface AnalysisState {
  status: AnalysisStatus;
  /** The image the user chose. */
  file: File | null;
  /** A temporary browser-only address (blob:...) to show the image on screen. */
  previewUrl: string | null;
  /** Filled when status === "success". */
  result: AnalysisResult | null;
  /** Filled when status === "error". Safe to show to the user. */
  error: string | null;

  /** Upload this image to the backend and store the answer. */
  analyze: (file: File) => Promise<void>;
  /** Forget everything and go back to the start. */
  reset: () => void;
}

/**
 * Cancels an upload that is still running when the user starts another one.
 * Without it, a slow OLD answer could arrive late and overwrite the NEW one.
 * (Kept outside the store: it is plumbing, not something screens display.)
 */
let currentRequest: AbortController | null = null;

/** Free the memory used by a preview address once we no longer need it. */
function releasePreview(url: string | null) {
  if (url) URL.revokeObjectURL(url);
}

export const useAnalysisStore = create<AnalysisState>((set, get) => ({
  // ---- starting values -----------------------------------------------------
  status: "idle",
  file: null,
  previewUrl: null,
  result: null,
  error: null,

  // ---- actions -------------------------------------------------------------
  analyze: async (file) => {
    // Stop the previous upload (if any) and start a fresh one.
    currentRequest?.abort();
    const request = new AbortController();
    currentRequest = request;

    // Swap the old preview for a new one.
    releasePreview(get().previewUrl);

    // Show the loading screen straight away, with the preview already visible.
    set({
      status: "loading",
      file,
      previewUrl: URL.createObjectURL(file),
      result: null,
      error: null,
    });

    try {
      const result = await analyzeImage(file, request.signal);
      // Ignore the answer if the user already moved on to another image.
      if (request.signal.aborted) return;
      set({ status: "success", result });
    } catch (err) {
      if (request.signal.aborted) return; // cancelled on purpose: not an error
      set({
        status: "error",
        // ApiRequestError messages are written for users; anything else is
        // unexpected, so we show a generic sentence and hide technical text.
        error:
          err instanceof ApiRequestError
            ? err.message
            : "Something went wrong while analysing the image. Please try again.",
      });
    }
  },

  reset: () => {
    currentRequest?.abort();
    currentRequest = null;
    releasePreview(get().previewUrl);
    set({ status: "idle", file: null, previewUrl: null, result: null, error: null });
  },
}));
