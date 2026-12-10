"use client";
/**
 * GpsMap.tsx  -  the Leaflet map for the Location tab.
 *
 * WHAT IT DOES:
 *   Shows OpenStreetMap at the photo's GPS position with:
 *     - a pin (drawn in HTML: Leaflet's own pin images break in bundled apps)
 *     - an arrow on the pin pointing where the camera faced, when the photo
 *       recorded it
 *     - a circle for the GPS accuracy, when the photo recorded it
 *     - the AI's guess, when the user asked for one: a hollow teal "AI"
 *       ring, so it never looks like the photo's own (solid saffron) pin.
 *       With both pins the map zooms out to show the two together.
 *     Either pin may be missing (no GPS, or no AI guess).
 *
 * LOADED ONLY ON CLICK:
 *   LocationPanel loads this file with next/dynamic (ssr: false) and only
 *   after the user presses "Show map". Leaflet reads `window` as soon as it
 *   is imported, and the map pictures ("tiles") come from OpenStreetMap's
 *   servers in the user's browser - which tells OpenStreetMap the area. So
 *   nothing is fetched until the user chooses to see the map.
 *
 *   Scroll-wheel zoom is off, so scrolling the page never gets stuck in the
 *   map; use the + / - buttons, a double click, or the keyboard (+ / -,
 *   arrow keys) once the map has focus.
 */

import "leaflet/dist/leaflet.css";

import L from "leaflet";
import { Circle, MapContainer, Marker, TileLayer } from "react-leaflet";

const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors';

const SAFFRON = "#ff9f1c";
const INK = "#0e1630";
const IRIS = "#0b7a75";

/** The pin: a saffron dot with a navy ring, plus the camera arrow when known. */
function pin(direction: number | null): L.DivIcon {
  const arrow =
    direction === null
      ? ""
      : `<div style="position:absolute;left:50%;top:50%;width:0;height:0;transform:rotate(${direction}deg)">
           <div style="position:absolute;left:-7px;top:-34px;width:0;height:0;border-left:7px solid transparent;border-right:7px solid transparent;border-bottom:16px solid ${INK}"></div>
         </div>`;
  return L.divIcon({
    className: "", // no default white box
    iconSize: [22, 22],
    iconAnchor: [11, 11],
    html: `<div style="position:relative;width:22px;height:22px">
             ${arrow}
             <div style="position:absolute;inset:0;border-radius:9999px;background:${SAFFRON};border:3px solid ${INK};box-shadow:0 0 0 2px #fff"></div>
           </div>`,
  });
}

/** The AI's estimate: a hollow teal ring marked "AI", unlike the solid GPS pin. */
function guessPin(): L.DivIcon {
  return L.divIcon({
    className: "",
    iconSize: [30, 30],
    iconAnchor: [15, 15],
    html: `<div style="width:30px;height:30px;border-radius:9999px;border:3px dashed ${IRIS};background:rgba(255,255,255,.92);display:flex;align-items:center;justify-content:center;font:700 10px/1 system-ui,sans-serif;color:${IRIS}">AI</div>`,
  });
}

export interface GpsPoint {
  latitude: number;
  longitude: number;
  accuracyM: number | null;
  directionDeg: number | null;
}

interface GpsMapProps {
  /** The photo's own GPS position (solid saffron pin). */
  gps?: GpsPoint | null;
  /** The AI's estimated position (hollow teal "AI" ring). */
  guess?: { latitude: number; longitude: number } | null;
  /** Read out by screen readers, e.g. "Map: Amritsar, Punjab, India". */
  label: string;
}

export default function GpsMap({ gps = null, guess = null, label }: GpsMapProps) {
  const gpsAt: [number, number] | null = gps ? [gps.latitude, gps.longitude] : null;
  const guessAt: [number, number] | null = guess ? [guess.latitude, guess.longitude] : null;
  const only = gpsAt ?? guessAt;
  if (!only) return null;
  // Both pins: fit the map around them. One pin: centre on it (closer for GPS,
  // wider for the AI's estimate, which is rarely exact).
  const view =
    gpsAt && guessAt
      ? { bounds: L.latLngBounds([gpsAt, guessAt]), boundsOptions: { padding: [48, 48] as [number, number], maxZoom: 16 } }
      : { center: only, zoom: gpsAt ? 16 : 13 };
  return (
    <div role="region" aria-label={label} className="overflow-hidden rounded-md border border-line">
      <MapContainer {...view} scrollWheelZoom={false} style={{ height: 320, width: "100%" }}>
        <TileLayer url={TILES} attribution={ATTRIBUTION} maxZoom={19} />
        {gpsAt && gps && gps.accuracyM !== null && gps.accuracyM > 0 && (
          <Circle
            center={gpsAt}
            radius={gps.accuracyM}
            pathOptions={{ color: IRIS, weight: 2, fillColor: IRIS, fillOpacity: 0.12 }}
          />
        )}
        {guessAt && <Marker position={guessAt} icon={guessPin()} keyboard={false} title="The AI's guess (an estimate)" />}
        {gpsAt && gps && (
          <Marker position={gpsAt} icon={pin(gps.directionDeg)} keyboard={false} title="Where the GPS says the photo was taken" />
        )}
      </MapContainer>
    </div>
  );
}
