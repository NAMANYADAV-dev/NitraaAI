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

import type { AnalysisResult, ApiError } from "@/types/api";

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

  let response: Response;
  try {
    // NOTE: do NOT set a Content-Type header by hand. The browser adds it
    // together with the multipart boundary, and a manual one would break it.
    response = await fetch(`${API_URL}/api/analyze`, {
      method: "POST",
      body: form,
      signal,
    });
  } catch (err) {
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
  return (await response.json()) as AnalysisResult;
}
