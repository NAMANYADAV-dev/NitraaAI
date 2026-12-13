"use client";
/**
 * PlacePhotos.tsx  -  photos of the AI-guessed place, under the guess.
 *
 * WHAT IT DOES:
 *   When "Ask AI where this is" has named a place, this asks our server for
 *   up to 3 freely licensed photos of that place from Wikimedia Commons
 *   (POST /api/place-photos). Only the guess is sent (name, city, estimated
 *   position), never the user's photo: the privacy page says so.
 *   Each photo shows its author and licence and links to its Commons page,
 *   as the licences ask. The thumbnails load from upload.wikimedia.org or
 *   thumb.wikimedia.org
 *   (allowed in next.config.ts's img-src, and only there).
 *
 *   Says clearly that the photos show the place the AI named, not where the
 *   user's photo was taken: the user compares them with their own eyes.
 *   When nothing is found or the service is off, it shows one quiet line.
 *
 * Text from Wikimedia (titles, authors, licences) is shown as plain text;
 * the links were checked by the server (https, Wikimedia's own hosts).
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import { findPlacePhotos } from "@/lib/api-client";
import type { PlaceGuess, PlacePhotos as PlacePhotosResult } from "@/types/api";

const QUIET: Partial<Record<PlacePhotosResult["status"], string>> = {
  none: "Wikimedia Commons has no free photos of this place.",
  unavailable: "Photos of this place could not be loaded from Wikimedia Commons right now.",
};

export default function PlacePhotos({ guess }: { guess: PlaceGuess }) {
  const [answer, setAnswer] = useState<PlacePhotosResult | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    findPlacePhotos(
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
        Looking for photos of this place on Wikimedia Commons…
      </p>
    );
  }
  if (answer.status !== "found") {
    const text = QUIET[answer.status];
    return text ? <p className="mt-4 text-sm text-muted">{text}</p> : null; // off or nothing to search: say nothing
  }

  return (
    <figure className="mt-5">
      <figcaption className="text-sm leading-relaxed text-muted">
        <span className="font-semibold text-ink">Photos of the place the AI named</span>, from Wikimedia Commons.
        They show that place, not where your photo was taken: compare them with your picture yourself.
      </figcaption>
      <ul className="mt-3 grid gap-4 sm:grid-cols-3">
        {answer.photos.map((photo) => (
          <li key={photo.page_url} className="overflow-hidden rounded-md border border-line bg-surface">
            <a href={photo.page_url} target="_blank" rel="noopener noreferrer" className="block">
              {/* Plain <img>: an outside thumbnail at its own size; next/image
                  would proxy it through our site. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={photo.thumb_url}
                alt={photo.title}
                loading="lazy"
                referrerPolicy="no-referrer"
                width={photo.thumb_width ?? undefined}
                height={photo.thumb_height ?? undefined}
                className="aspect-[4/3] w-full bg-paper object-cover"
              />
              <span className="sr-only"> (opens its Wikimedia Commons page in a new tab)</span>
            </a>
            <p className="px-3 pt-2 text-xs font-semibold text-ink line-clamp-2">{photo.title}</p>
            <p className="px-3 pb-3 pt-0.5 text-xs text-muted">
              {photo.author ? `By ${photo.author}` : "Author not given"}
              {photo.license && (
                <>
                  {" · "}
                  {photo.license_url ? (
                    <a
                      href={photo.license_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline underline-offset-2 hover:text-ink"
                    >
                      {photo.license}
                    </a>
                  ) : (
                    photo.license
                  )}
                </>
              )}
            </p>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-muted">
        Your browser loads these photos from Wikimedia.{" "}
        <Link href="/privacy#place-photos" className="underline underline-offset-2 hover:text-ink">
          What is sent
        </Link>
      </p>
    </figure>
  );
}
