/**
 * api-client.ts  -  the ONE place where the frontend talks to the backend.
 *
 * WHAT IT DOES:
 *   Exports `analyzeImage(file)`: sends an image to the backend
 *   (POST /api/analyze) and gives back a typed `AnalysisResult`.
 *   If anything goes wrong it throws an `ApiRequestError` with a message that
 *   is safe and clear enough to show directly to the user.
 *
 * HOW A PAGE USES IT:
 *   try {
 *     const result = await analyzeImage(file);   // result is AnalysisResult
 *   } catch (err) {
 *     if (err instanceof ApiRequestError) showMessage(err.message);
 *   }
 *
 * WHY ONE FILE:
 *   Pages never write `fetch(...)` themselves. If the backend address or the
 *   error handling changes, we fix it here once.
 */

import type { AnalysisResult, ApiError, CompareResult, PlaceGuess, PlacePhotos, PlaceSummary, VirusTotalResult } from "@/types/api";
import { HEADER, keyHeaders, type KeyProvider } from "@/lib/user-keys";

/**
 * Backend address. Read from the environment setting NEXT_PUBLIC_API_URL
 * (set in frontend/.env.local). Falls back to the local backend.
 * The prefix NEXT_PUBLIC_ is required: it tells Next.js this value is safe to
 * put in browser code. NEVER put secret keys in a NEXT_PUBLIC_ variable,
 * everyone can read them.
 */
const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");

/** An error with a user-friendly message, plus the HTTP status if there was one. */
export class ApiRequestError extends Error {
  /** HTTP status (400, 413, 415, 429 ...). `null` = no reply at all (network). */
  status: number | null;

  constructor(message: string, status: number | null = null) {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
  }
}

/** Turn a failed HTTP reply into a readable message. */
async function readErrorMessage(response: Response): Promise<string> {
  // Too many requests: the server's own text is technical, so use ours.
  if (response.status === 429) {
    return "Too many requests. Please wait a minute and try again.";
  }

  try {
    const body = (await response.json()) as Partial<ApiError>;
    // Our own errors (400, 413, 415) send `detail` as plain text: show it.
    if (typeof body.detail === "string") return body.detail;
  } catch {
    // The reply was not JSON. Fall through to the generic message.
  }
  // FastAPI's validation errors (422) send `detail` as a technical list.
  // That is not useful to a user, so we show a generic message instead.
  return `The server could not process this request (error ${response.status}).`;
}

/**
 * Longest the page waits for an analysis (upload + work + answer). The
 * server stops its own work at 50 s (ANALYSIS_TIME_LIMIT_S), so a normal
 * "took too long" answer arrives before this; this is the safety net when
 * the server or the network never answers at all (owner's rule, 2026-12-16:
 * "1 minute, then show a server error").
 */
export const ANALYSIS_WAIT_MS = 60_000;

const TOO_SLOW =
  "The server did not answer within 1 minute, so the analysis was stopped. Please try again in a moment; a smaller photo is faster.";

/**
 * Upload one image and get its analysis.
 *
 * @param file    the image the user picked or dropped
 * @param signal  optional AbortSignal, so the page can cancel the upload
 * @throws ApiRequestError  on network problems or any non-2xx reply
 */
export async function analyzeImage(file: File, signal?: AbortSignal): Promise<AnalysisResult> {
  // FormData builds a "multipart/form-data" body: the format file uploads use.
  // The field name "file" must match the backend parameter `file: UploadFile`.
  const form = new FormData();
  form.append("file", file);

  // Our own stop after ANALYSIS_WAIT_MS, joined with the page's "cancel".
  // (Done by hand: AbortSignal.any / .timeout are missing in older Safari.)
  const stop = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    stop.abort();
  }, ANALYSIS_WAIT_MS);
  const cancel = () => stop.abort();
  if (signal?.aborted) stop.abort();
  signal?.addEventListener("abort", cancel);

  try {
    let response: Response;
    try {
      // NOTE: do NOT set a Content-Type header by hand. The browser adds it
      // together with the multipart boundary, and a manual one would break it.
      response = await fetch(`${API_URL}/api/analyze`, {
        method: "POST",
        body: form,
        // The visitor's own Gemini key, if saved (phone jobs; lib/user-keys.ts).
        headers: keyHeaders(["gemini"]),
        signal: stop.signal,
      });
    } catch (err) {
      if (timedOut) throw new ApiRequestError(TOO_SLOW, null);
      // The user cancelled on purpose: pass that through unchanged.
      if (err instanceof DOMException && err.name === "AbortError") throw err;
      // Otherwise the request never got an answer (backend off, no internet,
      // or the browser blocked it because of CORS).
      throw new ApiRequestError(
        "Could not reach the analysis server. Check that it is running and try again.",
      );
    }

    if (!response.ok) {
      throw new ApiRequestError(await readErrorMessage(response), response.status);
    }

    // The backend promises this shape (see types/api.ts and the Python models).
    // Still inside the 1-minute limit: a stalled download also counts.
    try {
      return (await response.json()) as AnalysisResult;
    } catch (err) {
      if (timedOut) throw new ApiRequestError(TOO_SLOW, null);
      throw err;
    }
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
  }
}

/**
 * Can this server run "Ask AI where this is"? (GET /api/place-guess/available)
 * Any problem = false: the button is simply not shown.
 */
/** Which AI "Ask AI where this is" would send the photo copy to: "openai"
 * (the site owner's paid key), "gemini" (the free key), or null (not set up). */
export type PlaceGuessProvider = "openai" | "gemini";

export async function placeGuessProvider(signal?: AbortSignal): Promise<PlaceGuessProvider | null> {
  try {
    const response = await fetch(`${API_URL}/api/place-guess/available`, { signal, headers: keyHeaders(["openai"]) });
    if (!response.ok) return null;
    const body = (await response.json()) as { available?: unknown; provider?: unknown };
    if (body.available !== true) return null;
    return body.provider === "openai" ? "openai" : "gemini";
  } catch {
    return null;
  }
}

/**
 * Ask the AI where the photo was taken (POST /api/place-guess). ONLY call
 * this after the user pressed the button and saw what will be sent: the
 * photo goes to Google (with its metadata removed by our server).
 *
 * @param file      the same photo that was analysed (our server kept nothing)
 * @param ocrLines  the text lines our OCR found, sent as clues
 * @throws ApiRequestError  on network problems or any non-2xx reply (429 =
 *                          our own limits); Google's problems come back as
 *                          a normal PlaceGuess with a status instead
 */
export async function askWhereThisIs(file: File, ocrLines: string[], signal?: AbortSignal): Promise<PlaceGuess> {
  const form = new FormData();
  form.append("file", file);
  // Our server accepts at most 8,000 characters of OCR text.
  if (ocrLines.length) form.append("ocr_text", ocrLines.join("\n").slice(0, 8000));

  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/place-guess`, {
      method: "POST",
      body: form,
      signal,
      headers: keyHeaders(["openai"]),
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiRequestError("Could not reach the analysis server. Check that it is running and try again.");
  }

  if (!response.ok) {
    // This route's own 429s explain which limit was hit: show that text.
    if (response.status === 429) {
      try {
        const body = (await response.json()) as Partial<ApiError>;
        if (typeof body.detail === "string") throw new ApiRequestError(body.detail, 429);
      } catch (err) {
        if (err instanceof ApiRequestError) throw err;
      }
    }
    throw new ApiRequestError(await readErrorMessage(response), response.status);
  }
  return (await response.json()) as PlaceGuess;
}

/**
 * Can this server run "Check on VirusTotal"? (GET /api/virustotal/available)
 * Any problem = false: the button then explains that it is not set up.
 */
export async function isVirusTotalAvailable(signal?: AbortSignal): Promise<boolean> {
  try {
    const response = await fetch(`${API_URL}/api/virustotal/available`, { signal, headers: keyHeaders(["virustotal"]) });
    if (!response.ok) return false;
    const body = (await response.json()) as { available?: unknown };
    return body.available === true;
  } catch {
    return false;
  }
}

/**
 * Ask VirusTotal about this file (POST /api/virustotal). ONLY call this
 * after the user pressed the button. Sends ONLY the SHA-256 (never the
 * file): the privacy page promises this.
 *
 * @throws ApiRequestError  on network problems or any non-2xx reply (429 =
 *                          our own limits); VirusTotal's problems come back
 *                          as a normal result with a status instead
 */
export async function checkOnVirusTotal(sha256: string, signal?: AbortSignal): Promise<VirusTotalResult> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/virustotal`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...keyHeaders(["virustotal"]) },
      body: JSON.stringify({ sha256 }),
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiRequestError("Could not reach the analysis server. Check that it is running and try again.");
  }
  if (!response.ok) {
    if (response.status === 429) {
      try {
        const body = (await response.json()) as Partial<ApiError>;
        if (typeof body.detail === "string") throw new ApiRequestError(body.detail, 429);
      } catch (err) {
        if (err instanceof ApiRequestError) throw err;
      }
    }
    throw new ApiRequestError(await readErrorMessage(response), response.status);
  }
  return (await response.json()) as VirusTotalResult;
}

/** The answer of the Settings panel's "Test key" button. */
export interface KeyTestResult {
  provider: KeyProvider;
  status: "ok" | "refused" | "limit" | "unavailable" | "missing";
  message: string;
}

/**
 * Test ONE key the visitor typed (POST /api/keys/test). The key goes in its
 * header (never in the URL or body); the server tests only this key, never
 * its own, and keeps nothing.
 */
export async function testKey(provider: KeyProvider, key: string, signal?: AbortSignal): Promise<KeyTestResult> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/keys/test`, {
      method: "POST",
      headers: { "Content-Type": "application/json", [HEADER[provider]]: key.trim() },
      body: JSON.stringify({ provider }),
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiRequestError("Could not reach the analysis server. Check that it is running and try again.");
  }
  if (!response.ok) {
    if (response.status === 429) {
      try {
        const body = (await response.json()) as Partial<ApiError>;
        if (typeof body.detail === "string") throw new ApiRequestError(body.detail, 429);
      } catch (err) {
        if (err instanceof ApiRequestError) throw err;
      }
    }
    throw new ApiRequestError(await readErrorMessage(response), response.status);
  }
  return (await response.json()) as KeyTestResult;
}

/**
 * Compare two images (POST /api/compare). Both are checked by the server like
 * any upload; nothing is sent anywhere else.
 *
 * @throws ApiRequestError  on network problems or any non-2xx reply
 */
export async function compareImages(first: File, second: File, signal?: AbortSignal): Promise<CompareResult> {
  const form = new FormData();
  form.append("first", first);
  form.append("second", second);

  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/compare`, { method: "POST", body: form, signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiRequestError("Could not reach the analysis server. Check that it is running and try again.");
  }
  if (!response.ok) throw new ApiRequestError(await readErrorMessage(response), response.status);
  return (await response.json()) as CompareResult;
}

/**
 * Photos of an AI-guessed place from Wikimedia Commons (POST /api/place-photos).
 * Sends ONLY the guess's place name, city and estimated position.
 * Never throws: problems come back as status "unavailable".
 */
export async function findPlacePhotos(
  guess: { place_name: string | null; city: string | null; latitude: number | null; longitude: number | null },
  signal?: AbortSignal,
): Promise<PlacePhotos> {
  const failed: PlacePhotos = { status: "unavailable", photos: [], searched_by: null, query: null, note: "", source: "Wikimedia Commons" };
  try {
    const response = await fetch(`${API_URL}/api/place-photos`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        place_name: guess.place_name?.slice(0, 200) ?? null,
        city: guess.city?.slice(0, 200) ?? null,
        latitude: guess.latitude,
        longitude: guess.longitude,
      }),
      signal,
    });
    return response.ok ? ((await response.json()) as PlacePhotos) : failed;
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    return failed;
  }
}

/**
 * A Wikipedia summary of an AI-guessed place (POST /api/place-summary).
 * Our server sends ONLY the name and city on to Wikipedia; the estimated
 * position stays with it (for the distance check). Never throws, except
 * when aborted.
 */
export async function findPlaceSummary(
  guess: { place_name: string | null; city: string | null; latitude: number | null; longitude: number | null },
  signal?: AbortSignal,
): Promise<PlaceSummary> {
  const failed: PlaceSummary = {
    status: "unavailable", title: null, summary: null, page_url: null, latitude: null, longitude: null,
    distance_km: null, far_from_guess: false, query: null, note: "", source: "Wikipedia",
    license: "CC BY-SA 4.0", license_url: "https://creativecommons.org/licenses/by-sa/4.0/",
  };
  try {
    const response = await fetch(`${API_URL}/api/place-summary`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        place_name: guess.place_name?.slice(0, 200) ?? null,
        city: guess.city?.slice(0, 200) ?? null,
        latitude: guess.latitude,
        longitude: guess.longitude,
      }),
      signal,
    });
    return response.ok ? ((await response.json()) as PlaceSummary) : failed;
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    return failed;
  }
}
