"use client";
/**
 * PlaceSummary.tsx  -  "About this place" from Wikipedia, under the AI guess.
 *
 * WHAT IT DOES:
 *   When "Ask AI where this is" names a place, this asks our server for the
 *   first sentences of the English Wikipedia article about it
 *   (POST /api/place-summary). Only the name and city go on to Wikipedia;
 *   the privacy page says so (#place-summary).
 *
 *   When Wikipedia gives the article a position far (over 50 km) from the
 *   AI's estimate, it warns that the article may be about another place
 *   with the same name.
 *
 *   The text is shown as plain text, with Wikipedia's licence (CC BY-SA)
 *   and a link to the article, as the licence asks.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import { findPlaceSummary } from "@/lib/api-client";
import { formatDistance } from "@/lib/geo";
import type { PlaceGuess, PlaceSummary as PlaceSummaryResult } from "@/types/api";

const QUIET: Partial<Record<PlaceSummaryResult["status"], string>> = {
  none: "Wikipedia has no article about this place.",
  unavailable: "Wikipedia could not be reached right now.",
};

export default function PlaceSummary({ guess }: { guess: PlaceGuess }) {
  const [answer, setAnswer] = useState<PlaceSummaryResult | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    findPlaceSummary(
      { place_name: guess.place_name, city: guess.city, latitude: guess.latitude, longitude: guess.longitude },
      controller.signal,
    )
      .then(setAnswer)
      .catch(() => undefined); // aborted: the guess changed or the tab closed
    return () => controller.abort();
  }, [guess.place_name, guess.city, guess.latitude, guess.longitude]);

  if (!answer) {
    return (
      <p className="mt-4 text-sm text-muted" role="status">
        Looking this place up on Wikipedia…
      </p>
    );
  }
  if (answer.status !== "found" || !answer.summary || !answer.page_url) {
    const text = QUIET[answer.status];
    return text ? <p className="mt-4 text-sm text-muted">{text}</p> : null;
  }

  return (
    <section className="mt-5 border-l-2 border-line pl-4" aria-labelledby="place-summary-title">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">About this place · Wikipedia</p>
      <h4 id="place-summary-title" className="mt-1 font-display text-base font-bold text-ink">
        {answer.title}
      </h4>
      <p className="mt-1 text-sm leading-relaxed text-ink">{answer.summary}</p>

      {answer.far_from_guess && answer.distance_km !== null && (
        <p className="mt-2 rounded-md border border-warn/40 bg-warn/5 px-3 py-2 text-xs leading-relaxed text-ink" role="note">
          <strong>Check this:</strong> Wikipedia puts this article {formatDistance(answer.distance_km)} from the
          AI&apos;s estimated position, so it may be about another place with the same name.
        </p>
      )}

      <p className="mt-2 text-xs text-muted">
        <a
          href={answer.page_url}
          target="_blank"
          rel="noopener noreferrer"
          className="font-semibold text-iris underline hover:text-ink"
        >
          Read on Wikipedia
        </a>
        {" · Text "}
        <a href={answer.license_url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 hover:text-ink">
          {answer.license}
        </a>
        {" · "}
        <Link href="/privacy#place-summary" className="underline underline-offset-2 hover:text-ink">
          What is sent
        </Link>
      </p>
    </section>
  );
}
