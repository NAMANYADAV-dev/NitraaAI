"use client";
/**
 * LocationPanel.tsx  -  the Location tab (Phase 5): where the photo's GPS
 * says it was taken.
 *
 * WHAT IT SHOWS, top to bottom:
 *   1. The answer: position found, and whether the GPS clock agrees with
 *      the camera clock (or: a GPS block with no position).
 *   2. The address from OpenStreetMap Nominatim, with the attribution
 *      OpenStreetMap asks for, and exactly what our server sent to get it.
 *   3. The map, ONLY after "Show map" is pressed: its pictures come from
 *      OpenStreetMap in the user's own browser, so the user decides.
 *      (next/dynamic with ssr: false: Leaflet reads `window` on import.)
 *   4. "Ask AI where this is" (PlaceGuessCard.tsx): Google's Gemini guesses
 *      the place from what the photo shows, only after the user agrees to
 *      send it. Shown for photos WITHOUT GPS too - that is where it helps
 *      most. A guess with a position appears on the map as a teal "AI" ring
 *      next to the GPS pin.
 *   5. The numbers: position, altitude, direction, accuracy, both clocks.
 *   6. How to read it.
 */

import dynamic from "next/dynamic";
import { useState } from "react";

import { agreement, distanceKm, formatDistance } from "@/lib/geo";
import type { AddressResult, AnalysisResult, GpsResult, PlaceGuess } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";
import PlaceGuessCard from "./PlaceGuessCard";

const GpsMap = dynamic(() => import("./GpsMap"), {
  ssr: false,
  loading: () => (
    <div className="flex h-80 items-center justify-center rounded-md border border-line bg-paper text-sm text-muted">
      Loading map…
    </div>
  ),
});

const INTRO =
  "Phones save where a photo was taken, from GPS satellites, together with the GPS time of that fix. This tab shows the place, and checks whether the GPS clock agrees with the camera clock.";

const COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];

/** 31.620167, "N", "S" -> "31.620167° N". */
function coordinate(value: number, positive: string, negative: string): string {
  return `${Math.abs(value).toFixed(6)}° ${value >= 0 ? positive : negative}`;
}

/** 180 -> "3 hours", 1500 -> "1 day 1 hour" (same words as the backend). */
function spell(minutes: number): string {
  const total = Math.abs(Math.round(minutes));
  const parts = [
    [Math.floor(total / 1440), "day"],
    [Math.floor((total % 1440) / 60), "hour"],
    [total % 60, "minute"],
  ]
    .filter(([n]) => n)
    .map(([n, word]) => `${n} ${word}${n === 1 ? "" : "s"}`);
  return parts.slice(0, 2).join(" ") || "0 minutes";
}

function clockText(gps: GpsResult): string {
  if (gps.clocks_agree === null) return "Not compared";
  if (gps.clocks_agree) {
    return gps.inferred_zone ? `Agree (time zone ${gps.inferred_zone})` : "Agree";
  }
  return `${spell(gps.clock_difference_min ?? 0)} ${gps.camera_time?.match(/[+-]\d{2}:\d{2}$/) ? "apart" : "off any time zone"}`;
}

// ---------------------------------------------------------------------------
// The address card
// ---------------------------------------------------------------------------
function Address({ address }: { address: AddressResult }) {
  if (address.status !== "found") {
    const why = {
      not_found: "There is no address at this spot (for example open sea or empty land).",
      unavailable: "The address service did not answer in time. The position below is still exact.",
      disabled: "Address lookup is switched off on this site. The position below is still exact.",
    }[address.status];
    return <p className="text-sm leading-relaxed text-muted">{why}</p>;
  }

  const lines = [
    // The road is left out when it is already the place name above.
    [address.road === address.place_name ? null : address.road, address.suburb].filter(Boolean).join(", "),
    [address.city, address.state, address.postcode].filter(Boolean).join(", "),
    address.country,
  ].filter((line) => line && line !== address.place_name);

  return (
    <div>
      {address.place_name && <p className="font-display text-lg font-bold text-ink">{address.place_name}</p>}
      <address className="mt-1 text-sm not-italic leading-relaxed text-ink">
        {lines.map((line) => (
          <span key={line} className="block">
            {line}
          </span>
        ))}
      </address>
      <p className="mt-3 text-xs leading-relaxed text-muted">
        Address from{" "}
        <a href={address.license_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-ink">
          {address.attribution}
        </a>
        . To find it, our server sent only the position rounded to about 100 m ({address.sent_latitude?.toFixed(3)},{" "}
        {address.sent_longitude?.toFixed(3)}), never the image, so the name can be a nearby road rather than the exact
        building.
      </p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// The panel
// ---------------------------------------------------------------------------
export default function LocationPanel({ result }: { result: AnalysisResult }) {
  const [showMap, setShowMap] = useState(false);
  const [guess, setGuess] = useState<PlaceGuess | null>(null);
  const gps = result.gps;

  if (!gps?.has_gps_block) {
    return (
      <ToolPanel title="Location" intro={INTRO}>
        <NotApplicable reason="This photo carries no GPS location. Messengers and social media remove it, and many people switch it off." />
        <PlaceGuessCard result={result} hasGpsMap={false} onGuess={setGuess} />
      </ToolPanel>
    );
  }

  const { latitude, longitude } = gps;
  const hasPosition = latitude !== null && longitude !== null;
  const clockFinding = gps.findings.find((f) => f.title === "GPS time and camera time disagree");
  const place = gps.address?.status === "found"
    ? [gps.address.place_name, gps.address.city, gps.address.country].filter(Boolean).join(", ")
    : null;

  // ---- 1. The answer ----
  const answer = !hasPosition
    ? {
        title: "GPS block without a position",
        text: "The photo has a GPS section, but no valid position in it. Phones write this when they had no GPS signal; a tool that wipes the location can also leave it behind.",
        tone: "border-line bg-paper",
      }
    : clockFinding
      ? {
          title: "GPS time and camera time disagree",
          text: clockFinding.detail,
          tone: clockFinding.severity === "medium" ? "border-warn/40 bg-warn/5" : "border-line bg-paper",
        }
      : {
          title: place ? `Taken near ${place}` : "GPS position found",
          text:
            gps.clocks_agree === true
              ? "The GPS clock agrees with the camera clock, so the position and the date fit together."
              : "The GPS and camera times could not be compared (one of them is missing).",
          tone: "border-line bg-paper",
        };

  return (
    <ToolPanel title="Location" intro={INTRO}>
      <div className={`rounded-md border px-5 py-4 ${answer.tone}`}>
        <p className="font-display text-lg font-bold text-ink">
          {answer.title}
          {clockFinding && (
            <span className="ml-2 align-middle text-xs font-semibold uppercase tracking-wide text-muted">
              {clockFinding.severity}
            </span>
          )}
        </p>
        <p className="mt-1 text-sm leading-relaxed text-ink">{answer.text}</p>
      </div>

      {hasPosition && (
        <>
          {/* ---- 2. The address ---- */}
          {gps.address && (
            <section className="mt-6" aria-labelledby="location-address">
              <h3 id="location-address" className="font-display text-lg font-bold text-ink">
                Address
              </h3>
              <div className="mt-2">
                <Address address={gps.address} />
              </div>
            </section>
          )}

          {/* ---- 3. The map, on click ---- */}
          <section className="mt-6" aria-labelledby="location-map">
            <h3 id="location-map" className="font-display text-lg font-bold text-ink">
              Map
            </h3>
            {showMap ? (
              <div className="mt-2">
                <GpsMap
                  // The map reads its view once: a new guess re-creates it, so both pins fit.
                  key={guess ? `guess-${guess.latitude}-${guess.longitude}` : "gps"}
                  gps={{ latitude, longitude, accuracyM: gps.accuracy_m, directionDeg: gps.direction_deg }}
                  guess={guess && guess.latitude !== null && guess.longitude !== null ? { latitude: guess.latitude, longitude: guess.longitude } : null}
                  label={`Map of where the photo was taken${place ? `: ${place}` : ""}`}
                />
                <p className="mt-2 text-xs text-muted">
                  Saffron pin = the GPS position
                  {gps.direction_deg !== null && "; its arrow = where the camera faced"}
                  {gps.accuracy_m !== null && "; teal circle = how far off the position may be"}
                  {guess && "; dashed teal \u201cAI\u201d ring = the AI\u2019s guess (an estimate)"}.
                </p>
              </div>
            ) : (
              <div className="mt-2 rounded-md border border-dashed border-line px-5 py-4">
                <button
                  type="button"
                  onClick={() => setShowMap(true)}
                  className="rounded-md bg-iris px-4 py-2 text-sm font-semibold text-white hover:bg-iris/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-iris"
                >
                  Show map
                </button>
                <p className="mt-2 text-xs leading-relaxed text-muted">
                  The map pictures come from OpenStreetMap, so your browser will ask OpenStreetMap for this area. Nothing
                  is loaded until you press the button.
                </p>
              </div>
            )}
            {gps.map_url && (
              <a
                href={gps.map_url}
                target="_blank"
                rel="noopener noreferrer"
                className="mt-2 inline-block text-sm font-semibold text-iris underline hover:text-ink"
              >
                Open in OpenStreetMap
              </a>
            )}
          </section>
        </>
      )}

      {/* ---- 4. The AI place guess, only after the user agrees ---- */}
      <PlaceGuessCard result={result} hasGpsMap={hasPosition} onGuess={setGuess} />

      {/* ---- 4b. GPS vs the AI's guess (worked out here, nothing is sent) ---- */}
      {hasPosition && guess && guess.latitude !== null && guess.longitude !== null && (
        <CrossCheck km={distanceKm(latitude, longitude, guess.latitude, guess.longitude)} />
      )}

      {/* ---- 5. The numbers ---- */}
      <dl className="mt-6 grid grid-cols-2 gap-x-8 gap-y-4">
        {hasPosition && (
          <Stat
            label="Position"
            mono
            value={
              <>
                <span className="block">{coordinate(latitude, "N", "S")}</span>
                <span className="block">{coordinate(longitude, "E", "W")}</span>
              </>
            }
          />
        )}
        {gps.altitude_m !== null && (
          <Stat
            label="Altitude"
            value={`${Math.abs(gps.altitude_m).toLocaleString("en")} m ${gps.altitude_m < 0 ? "below" : "above"} sea level`}
          />
        )}
        {gps.direction_deg !== null && (
          <Stat
            label="Camera faced"
            value={`${gps.direction_deg}° · ${COMPASS[Math.round(gps.direction_deg / 45) % 8]}`}
          />
        )}
        {gps.accuracy_m !== null && <Stat label="Accuracy" value={`± ${gps.accuracy_m} m`} />}
        {gps.gps_time_utc && <Stat label="GPS time (world time)" value={gps.gps_time_utc} />}
        {gps.camera_time && <Stat label="Camera time" value={gps.camera_time} />}
        <Stat label="Clocks" value={clockText(gps)} />
      </dl>

      <HowToRead>
        The position comes from the photo&apos;s own data, and <strong className="text-ink">apps can change it
        easily</strong>, so a pin on the map shows where the file <em>says</em> it was taken, not proof. The GPS clock
        helps: it is set by the satellites, so when it disagrees with the camera clock by hours or days, the place or
        the date may come from another occasion. Without a time zone in the photo, a stale fix of whole hours looks
        like a time zone and cannot be caught. <strong className="text-ink">Privacy:</strong> anyone who gets this
        file can see this place. Remove the location before sharing photos publicly.
      </HowToRead>
    </ToolPanel>
  );
}

// ---------------------------------------------------------------------------
// GPS vs the AI's guess
// ---------------------------------------------------------------------------
const CROSS_CHECK = {
  same: {
    tone: "border-ok/40 bg-ok/5",
    title: "The GPS and the AI agree",
    text: "The AI, looking only at the picture, placed it where the GPS says it was taken. That supports the GPS position.",
  },
  near: {
    tone: "border-line bg-paper",
    title: "The GPS and the AI point to the same area",
    text: "Close, but not the same spot: normal, since the AI only estimates from what it sees.",
  },
  far: {
    tone: "border-warn/40 bg-warn/5",
    title: "The GPS and the AI disagree",
    text: "Either the GPS position was changed or added later, or the AI is wrong (it often is with look-alike places). Compare the picture with the map and the photos of the guessed place before trusting either.",
  },
} as const;

function CrossCheck({ km }: { km: number }) {
  const look = CROSS_CHECK[agreement(km)];
  return (
    <section className={`mt-4 rounded-md border px-5 py-4 ${look.tone}`} aria-labelledby="location-cross-check" role="status">
      <h3 id="location-cross-check" className="font-display text-base font-bold text-ink">
        {look.title}: {formatDistance(km)} apart
      </h3>
      <p className="mt-1 text-sm leading-relaxed text-ink">{look.text}</p>
      <p className="mt-2 text-xs text-muted">
        Worked out in your browser from the GPS position and the AI&apos;s estimate; nothing was sent for it. It does
        not change the risk score.
      </p>
    </section>
  );
}
