"use client";
/**
 * PlaceGuessCard.tsx  -  "Ask AI where this is", inside the Location tab.
 *
 * WHAT IT DOES:
 *   Lets the user ask an AI to guess where the photo was taken: Google's
 *   Gemini (the free key), or OpenAI when the site owner set a paid OpenAI
 *   key (the server says which, so the notice names the right company),
 *   from what it shows (buildings, signs, script, plants) plus the text our
 *   OCR read. The answer is ALWAYS shown as an AI guess, never as a fact.
 *
 * NOTHING IS SENT UNTIL THE USER AGREES, in two clicks:
 *   1. "Ask AI where this is" only OPENS the notice: what will be sent, and
 *      and what that company may keep (PROVIDERS below).
 *   2. "Send to Google Gemini" / "Send to OpenAI" sends it. "Cancel" sends nothing.
 *   The privacy page (app/privacy/page.tsx, section "ai") promises exactly
 *   this - change both together.
 *
 * STEPS (the `step` state):
 *   checking  asking our server whether the feature is set up (shows nothing)
 *   off       not set up on this server: the card is not shown at all
 *   idle      the button
 *   confirm   the notice with Send / Cancel
 *   asking    waiting for the AI (up to ~30 s), with Cancel
 *   done      the AI's answer, or a calm "why not" message
 *   failed    our server could not be reached, or one of its limits (429)
 *
 * The photo is sent AGAIN: our server kept nothing from the analysis. The
 * original File lives only in this browser tab (store/analysis-store.ts).
 * Everything the AI writes is untrusted: React shows it as plain text.
 *
 * MAP: for photos WITH GPS, LocationPanel draws the guess on its own map
 * next to the GPS pin (`onGuess`). Without GPS this card has its own
 * "Show on map" button, loaded only on click like the GPS map.
 */

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { ApiRequestError, askWhereThisIs, placeGuessProvider, type PlaceGuessProvider } from "@/lib/api-client";
import { onKeysChange } from "@/lib/user-keys";
import { useAnalysisStore } from "@/store/analysis-store";

import PlacePhotos from "./PlacePhotos";
import PlaceSummary from "./PlaceSummary";
import type { AnalysisResult, PlaceGuess } from "@/types/api";

const GpsMap = dynamic(() => import("./GpsMap"), {
  ssr: false,
  loading: () => (
    <div className="flex h-80 items-center justify-center rounded-md border border-line bg-paper text-sm text-muted">
      Loading map…
    </div>
  ),
});

type Step = "checking" | "off" | "idle" | "confirm" | "asking" | "done" | "failed";

const CONFIDENCE = {
  high: { label: "High confidence", tone: "border-iris/40 bg-iris-soft text-iris" },
  medium: { label: "Medium confidence", tone: "border-line bg-paper text-ink" },
  low: { label: "Low confidence", tone: "border-warn/40 bg-warn/5 text-warn" },
} as const;

/** Why there is no place, in our own words (the server's `reason` is a fallback). */
const NO_GUESS: Record<Exclude<PlaceGuess["status"], "found">, string> = {
  unknown: "The AI could not tell where this photo was taken. Ordinary streets, rooms and close-ups often show too little.",
  busy: "The AI is busy right now (its daily limit may be used up). Please try again later.",
  blocked: "The AI's safety filter would not look at this picture, so there is no guess.",
  unavailable: "The AI service did not answer. Please try again in a moment.",
  disabled: "AI place detection is not set up on this server.",
};

/** What the notice says about each AI company. Keep in step with the
 *  privacy page (section "ai"). */
const PROVIDERS = {
  gemini: {
    company: "Google",
    product: "Google\u2019s Gemini AI",
    send: "Send to Google Gemini",
    keeps: (
      <>
        We use Google&apos;s free service: <strong>Google may keep it to improve and train its AI</strong>, and people
        at Google may look at it.
      </>
    ),
  },
  openai: {
    company: "OpenAI",
    product: "OpenAI\u2019s AI",
    send: "Send to OpenAI",
    keeps: (
      <>
        This site uses OpenAI&apos;s paid service: OpenAI says it <strong>does not use it to train its AI</strong>, but
        may keep it for up to 30 days to check for abuse.
      </>
    ),
  },
} as const;

const button =
  "rounded-md px-4 py-2 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-iris";

function coordinate(value: number, positive: string, negative: string): string {
  return `${Math.abs(value).toFixed(4)}° ${value >= 0 ? positive : negative}`;
}

function osmLink(lat: number, lon: number): string {
  return `https://www.openstreetmap.org/?mlat=${lat.toFixed(5)}&mlon=${lon.toFixed(5)}#map=13/${lat.toFixed(5)}/${lon.toFixed(5)}`;
}

interface PlaceGuessCardProps {
  result: AnalysisResult;
  /** Does LocationPanel already show a GPS map (then the guess goes on it)? */
  hasGpsMap: boolean;
  /** Tells LocationPanel about a guess with a position (or null). */
  onGuess: (guess: PlaceGuess | null) => void;
}

export default function PlaceGuessCard({ result, hasGpsMap, onGuess }: PlaceGuessCardProps) {
  const file = useAnalysisStore((s) => s.file);
  const [step, setStep] = useState<Step>("checking");
  const [provider, setProvider] = useState<PlaceGuessProvider>("openai");
  const [guess, setGuess] = useState<PlaceGuess | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showMap, setShowMap] = useState(false);
  const request = useRef<AbortController | null>(null);
  const noticeHeading = useRef<HTMLHeadingElement>(null);

  const ocrLines = result.ocr?.status === "found" ? result.ocr.lines.map((line) => line.text) : [];

  // Is the feature set up (the site's key, or the visitor's own from
  // Settings)? Asked on opening and again whenever the saved keys change;
  // any problem = hidden. A guess on screen (or on its way) is left alone.
  const [keysVersion, setKeysVersion] = useState(0);
  useEffect(() => onKeysChange(() => setKeysVersion((n) => n + 1)), []);
  useEffect(() => {
    const check = new AbortController();
    placeGuessProvider(check.signal).then((which) => {
      if (check.signal.aborted) return;
      if (which) setProvider(which);
      setStep((now) => (now === "checking" || now === "idle" || now === "off" ? (which ? "idle" : "off") : now));
    });
    return () => check.abort();
  }, [keysVersion]);

  // Leaving the tab (or a new analysis) cancels a guess still on its way.
  useEffect(() => () => request.current?.abort(), []);

  // Move keyboard/screen-reader focus to the notice when it opens.
  useEffect(() => {
    if (step === "confirm") noticeHeading.current?.focus();
  }, [step]);

  if (step === "checking" || step === "off" || !file) return null;

  async function send() {
    if (!file) return;
    const controller = new AbortController();
    request.current = controller;
    setStep("asking");
    setError(null);
    try {
      const answer = await askWhereThisIs(file, ocrLines, controller.signal);
      setGuess(answer);
      onGuess(answer.status === "found" && answer.latitude !== null ? answer : null);
      setStep("done");
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;   // cancelled on purpose
      setError(err instanceof ApiRequestError ? err.message : "Something went wrong. Please try again.");
      setStep("failed");
    }
  }

  function cancel() {
    request.current?.abort();
    setStep("idle");
  }

  return (
    <section className="mt-6" aria-labelledby="place-guess">
      <h3 id="place-guess" className="font-display text-lg font-bold text-ink">
        AI place guess
      </h3>

      {/* ---- idle: the button ---- */}
      {step === "idle" && (
        <div className="mt-2 rounded-md border border-dashed border-line px-5 py-4">
          <button type="button" onClick={() => setStep("confirm")} className={`${button} bg-iris text-white hover:bg-iris/90`}>
            Ask AI where this is
          </button>
          <p className="mt-2 text-xs leading-relaxed text-muted">
            {PROVIDERS[provider].product} can guess the place from what the photo shows, such as buildings, signs and
            their script. You will see what is sent before anything leaves.
          </p>
        </div>
      )}

      {/* ---- confirm: what will be sent ---- */}
      {step === "confirm" && (
        <div className="mt-2 rounded-md border border-warn/40 bg-warn/5 px-5 py-4" role="group" aria-labelledby="place-guess-notice">
          <h4 id="place-guess-notice" ref={noticeHeading} tabIndex={-1} className="font-semibold text-ink outline-none">
            Before you send this photo to {PROVIDERS[provider].company}
          </h4>
          <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-ink">
            <li>
              Our server sends {PROVIDERS[provider].company} <strong>a smaller copy of the picture with its hidden data removed</strong> (no GPS
              position, camera details or file name)
              {ocrLines.length > 0 && (
                <>
                  , plus the {ocrLines.length} line{ocrLines.length === 1 ? "" : "s"} of text read in it
                </>
              )}
              .
            </li>
            <li>{PROVIDERS[provider].keeps}</li>
            <li>Do not send private photos, such as photos of people, documents or the inside of a home.</li>
          </ul>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <button type="button" onClick={send} className={`${button} bg-iris text-white hover:bg-iris/90`}>
              {PROVIDERS[provider].send}
            </button>
            <button type="button" onClick={cancel} className={`${button} border border-line bg-surface text-ink hover:bg-paper`}>
              Cancel
            </button>
            <Link href="/privacy#ai" target="_blank" className="text-sm font-semibold text-iris underline hover:text-ink">
              Privacy details
            </Link>
          </div>
        </div>
      )}

      {/* ---- asking ---- */}
      {step === "asking" && (
        <div className="mt-2 flex flex-wrap items-center gap-4 rounded-md border border-line bg-paper px-5 py-4">
          <p role="status" className="flex items-center gap-3 text-sm text-ink">
            <span aria-hidden className="h-4 w-4 animate-spin rounded-full border-2 border-iris border-t-transparent" />
            Asking the AI… this can take up to 30 seconds.
          </p>
          <button type="button" onClick={cancel} className={`${button} border border-line bg-surface text-ink hover:bg-paper`}>
            Cancel
          </button>
        </div>
      )}

      {/* ---- failed: our server or our limits ---- */}
      {step === "failed" && (
        <div className="mt-2 rounded-md border border-line bg-paper px-5 py-4" role="alert">
          <p className="text-sm leading-relaxed text-ink">{error}</p>
          <button type="button" onClick={() => setStep("confirm")} className={`${button} mt-3 border border-line bg-surface text-ink hover:bg-paper`}>
            Try again
          </button>
        </div>
      )}

      {/* ---- done: the answer ---- */}
      {step === "done" && guess && (guess.status === "found" ? <Answer guess={guess} /> : (
        <div className="mt-2 rounded-md border border-line bg-paper px-5 py-4" role="status">
          <p className="text-sm leading-relaxed text-ink">{NO_GUESS[guess.status] ?? guess.reason}</p>
          {(guess.status === "busy" || guess.status === "unavailable") && (
            <button type="button" onClick={() => setStep("confirm")} className={`${button} mt-3 border border-line bg-surface text-ink hover:bg-paper`}>
              Try again
            </button>
          )}
        </div>
      ))}

      {/* ---- a map for photos WITHOUT GPS (with GPS, LocationPanel's map shows it) ---- */}
      {step === "done" && guess?.status === "found" && guess.latitude !== null && guess.longitude !== null && !hasGpsMap && (
        <div className="mt-3">
          {showMap ? (
            <>
              <GpsMap
                guess={{ latitude: guess.latitude, longitude: guess.longitude }}
                label={`Map of the AI's guess: ${[guess.place_name, guess.city, guess.country].filter(Boolean).join(", ")}`}
              />
              <p className="mt-2 text-xs text-muted">Teal &ldquo;AI&rdquo; ring = the AI&apos;s estimate, not a measured position.</p>
            </>
          ) : (
            <button type="button" onClick={() => setShowMap(true)} className={`${button} border border-line bg-surface text-ink hover:bg-paper`}>
              Show on map
            </button>
          )}
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------------------
// The AI's answer
// ---------------------------------------------------------------------------
function Answer({ guess }: { guess: PlaceGuess }) {
  const title = guess.place_name ?? guess.city ?? guess.region ?? guess.country ?? "";
  const rest = [guess.city, guess.region, guess.country].filter((part) => part && part !== title);
  const confidence = guess.confidence ? CONFIDENCE[guess.confidence] : null;
  const hasPosition = guess.latitude !== null && guess.longitude !== null;

  return (
    <div className="mt-2 rounded-md border border-line bg-surface px-5 py-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-full bg-ink px-2.5 py-0.5 text-xs font-bold uppercase tracking-wide text-white">AI guess</span>
        {confidence && (
          <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${confidence.tone}`}>{confidence.label}</span>
        )}
      </div>
      <p className="mt-3 font-display text-lg font-bold text-ink">{title}</p>
      {rest.length > 0 && <p className="text-sm text-ink">{rest.join(", ")}</p>}

      {guess.clues.length > 0 && (
        <>
          <p className="mt-4 text-sm font-semibold text-ink">What the AI used</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm leading-relaxed text-ink">
            {guess.clues.map((clue, i) => (
              <li key={`${i}-${clue}`}>{clue}</li>
            ))}
          </ul>
        </>
      )}

      {hasPosition && (
        <p className="mt-4 text-sm text-ink">
          <span className="text-muted">Estimated position: </span>
          <span className="font-mono">
            {coordinate(guess.latitude!, "N", "S")}, {coordinate(guess.longitude!, "E", "W")}
          </span>{" "}
          <a
            href={osmLink(guess.latitude!, guess.longitude!)}
            target="_blank"
            rel="noopener noreferrer"
            className="ml-1 font-semibold text-iris underline hover:text-ink"
          >
            Open in OpenStreetMap
          </a>
        </p>
      )}

      {/* Wikipedia about the named place, then free photos of it (only the guess is sent). */}
      <PlaceSummary guess={guess} />
      <PlacePhotos guess={guess} />

      <p className="mt-4 text-xs leading-relaxed text-muted">
        <strong className="text-ink">This is a guess by AI, not a fact.</strong> It can be wrong or name the wrong
        landmark, and it trusts text in the photo too easily (a sign saying &ldquo;Golden Temple Road&rdquo; does not
        mean the temple is there). It does not change the risk score. Sent to {guess.source}
        {guess.model ? ` (${guess.model})` : ""}: a {guess.sent_width}×{guess.sent_height} copy with no hidden data
        {guess.sent_text_lines > 0 ? ` and ${guess.sent_text_lines} line${guess.sent_text_lines === 1 ? "" : "s"} of text` : ""}.
      </p>
    </div>
  );
}
