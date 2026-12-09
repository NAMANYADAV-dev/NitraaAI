"use client";
/**
 * TextPanel.tsx  -  details of the Text tab (OCR: text read from the photo).
 *
 * WHAT IT DOES:
 *   - The answer: how many lines were read, in which writing systems.
 *   - A search box (only matching lines stay, the match is marked) and a
 *     "Copy all text" button.
 *   - Every line, with how sure the reader was. Pointing at a line (mouse
 *     or keyboard focus) highlights its box on the photo above; clicking
 *     keeps it highlighted. The highlight lives in ResultsView, which hands
 *     the boxes to ImageStage.
 *   - Not installed / switched off / too slow: the server's own sentence.
 *
 * The text comes from the photo, so it is UNTRUSTED: React shows it as
 * plain text (never as HTML), so it can never run as code.
 * Backend: backend/app/services/location/ocr.py
 */

import { useState } from "react";

import type { AnalysisResult, OcrLine } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

const INTRO =
  "Reads words in the photo, such as shop signs, road signs, boards and number plates, in English, Hindi and Punjabi. The text can hint at where a photo was taken. It is read on our own server; nothing is sent anywhere.";

const LANGUAGE_NAMES: Record<string, string> = { eng: "English", hin: "Hindi", pan: "Punjabi" };

/** The HTML lang for a script, so screen readers pronounce it right. */
const SCRIPT_LANG: Record<string, string> = { Latin: "en", Devanagari: "hi", Gurmukhi: "pa" };

function languageList(codes: string[]): string {
  return codes.map((code) => LANGUAGE_NAMES[code] ?? code).join(", ");
}

/** The line with every match of `query` wrapped in <mark>. */
function Marked({ text, query }: { text: string; query: string }) {
  if (!query) return <>{text}</>;
  const lower = text.toLocaleLowerCase();
  const needle = query.toLocaleLowerCase();
  const parts: React.ReactNode[] = [];
  let from = 0;
  for (let at = lower.indexOf(needle); at !== -1; at = lower.indexOf(needle, from)) {
    if (at > from) parts.push(text.slice(from, at));
    parts.push(
      <mark key={at} className="rounded-[2px] bg-tag/40 text-ink">
        {text.slice(at, at + needle.length)}
      </mark>,
    );
    from = at + needle.length;
  }
  parts.push(text.slice(from));
  return <>{parts}</>;
}

interface TextPanelProps {
  result: AnalysisResult;
  /** The line kept highlighted (clicked), or null. */
  pinned: number | null;
  onPin: (index: number | null) => void;
  /** The line pointed at right now, or null. */
  onPoint: (index: number | null) => void;
}

export default function TextPanel({ result, pinned, onPin, onPoint }: TextPanelProps) {
  const [query, setQuery] = useState("");
  const [copied, setCopied] = useState(false);
  const ocr = result.ocr;

  if (!ocr || ocr.status === "unavailable" || ocr.status === "disabled") {
    return (
      <ToolPanel title="Text" intro={INTRO}>
        <NotApplicable reason={ocr?.message ?? "Text reading is not available on this server."} />
      </ToolPanel>
    );
  }

  if (ocr.status === "failed") {
    return (
      <ToolPanel title="Text" intro={INTRO}>
        <p className="rounded-md border border-line bg-paper px-5 py-4 text-sm leading-relaxed text-muted">
          <span className="font-semibold text-ink">Text could not be read.</span> {ocr.message}
        </p>
      </ToolPanel>
    );
  }

  const howToRead = (
    <HowToRead>
      A machine reads the letters, so it makes mistakes, more often with Hindi and Punjabi, small, slanted or
      decorative letters, and busy backgrounds. Words it was unsure of are left out. Treat the text as a{" "}
      <strong className="text-ink">clue</strong>, not proof: a sign in a photo can be edited too. The
      percentage shows how sure the reader was about each line.
    </HowToRead>
  );

  if (ocr.status === "no_text") {
    return (
      <ToolPanel title="Text" intro={INTRO}>
        <p className="text-lg font-semibold text-ink">No readable text</p>
        <p className="mt-1 max-w-[65ch] text-sm leading-relaxed text-muted">
          Nothing in this photo could be read as text. Small, blurred, slanted or decorative letters are often
          missed, so there may still be writing a person can read.
        </p>
        {howToRead}
      </ToolPanel>
    );
  }

  const needle = query.trim();
  const shown: { line: OcrLine; index: number }[] = ocr.lines
    .map((line, index) => ({ line, index }))
    .filter(({ line }) => !needle || line.text.toLocaleLowerCase().includes(needle.toLocaleLowerCase()));

  const copyAll = async () => {
    try {
      await navigator.clipboard.writeText(ocr.text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  const count = ocr.lines.length;
  return (
    <ToolPanel title="Text" intro={INTRO}>
      {/* ---------- the answer ---------- */}
      <p className="text-lg font-semibold text-ink">
        {count} line{count === 1 ? "" : "s"} of text read
      </p>
      {ocr.scripts.length > 0 && (
        <ul aria-label="Writing systems found" className="mt-2 flex flex-wrap gap-2">
          {ocr.scripts.map((script) => (
            <li key={script} className="rounded-full border border-line bg-paper px-3 py-0.5 text-sm font-medium text-ink">
              {script}
            </li>
          ))}
        </ul>
      )}

      {/* ---------- search + copy ---------- */}
      <div className="mt-6 flex flex-wrap items-center gap-3">
        <label className="relative min-w-0 flex-1">
          <span className="sr-only">Search the text</span>
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search the text"
            className="w-full rounded-md border border-line bg-surface px-3.5 py-2 text-sm text-ink placeholder:text-muted focus:border-iris focus:outline-none"
          />
        </label>
        <button
          type="button"
          onClick={copyAll}
          className="rounded-md border border-line px-4 py-2 text-sm font-semibold text-ink transition-colors hover:border-iris hover:text-iris"
        >
          {copied ? "Copied" : "Copy all text"}
        </button>
        <span aria-live="polite" className="sr-only">
          {copied ? "All text copied" : ""}
        </span>
      </div>

      {/* ---------- the lines ---------- */}
      {shown.length === 0 ? (
        <p className="mt-4 text-sm text-muted">No line contains &ldquo;{needle}&rdquo;.</p>
      ) : (
        <ol className="mt-4 divide-y divide-line rounded-md border border-line" onMouseLeave={() => onPoint(null)}>
          {shown.map(({ line, index }) => {
            const isPinned = pinned === index;
            return (
              <li key={index}>
                <button
                  type="button"
                  aria-pressed={isPinned}
                  onClick={() => onPin(isPinned ? null : index)}
                  onMouseEnter={() => onPoint(index)}
                  onFocus={() => onPoint(index)}
                  onBlur={() => onPoint(null)}
                  className={[
                    "flex w-full items-baseline gap-4 px-4 py-3 text-left transition-colors",
                    isPinned ? "bg-tag/15" : "hover:bg-paper",
                  ].join(" ")}
                >
                  <span className="w-6 shrink-0 text-right text-xs font-semibold tabular-nums text-muted">{index + 1}</span>
                  <span
                    lang={line.script ? SCRIPT_LANG[line.script] : undefined}
                    dir="auto"
                    className="min-w-0 flex-1 break-words text-[15px] leading-relaxed text-ink"
                  >
                    <Marked text={line.text} query={needle} />
                  </span>
                  <span className="shrink-0 text-xs text-muted">
                    {line.script && <span className="mr-2">{line.script}</span>}
                    <span className="font-semibold tabular-nums text-ink">{Math.round(line.confidence)}%</span>
                    <span className="sr-only"> sure</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      )}
      <p className="mt-2 text-xs text-muted">
        Point at a line to see where it is on the photo; click to keep it marked.
        {ocr.truncated && " The photo had more text than is shown here."}
      </p>

      {/* ---------- details ---------- */}
      <dl className="mt-6 grid grid-cols-2 gap-x-8">
        <Stat label="Words" value={ocr.word_count.toLocaleString()} />
        <Stat label="Languages" value={languageList(ocr.languages) || "—"} />
        <Stat label="Reader" value={ocr.engine ?? "Tesseract"} />
        <Stat
          label="Not installed"
          value={ocr.missing_languages.length ? languageList(ocr.missing_languages) : "None"}
        />
      </dl>

      {howToRead}
    </ToolPanel>
  );
}
