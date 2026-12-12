/**
 * geo.ts  -  distances on the globe, worked out in the browser.
 *
 * Used for the GPS-vs-AI cross-check (LocationPanel.tsx): the photo's GPS
 * position never leaves the browser for it.
 */

/** Great-circle distance in km (haversine; the Earth's mean radius). */
export function distanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const rad = Math.PI / 180;
  const dLat = (lat2 - lat1) * rad;
  const dLon = (lon2 - lon1) * rad;
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
  return 6371.0088 * 2 * Math.asin(Math.min(1, Math.sqrt(a)));
}

/** "350 m", "4.2 km", "1,240 km". */
export function formatDistance(km: number): string {
  if (km < 1) return `${Math.round(km * 1000 / 10) * 10} m`;
  if (km < 10) return `${km.toFixed(1)} km`;
  return `${Math.round(km).toLocaleString("en")} km`;
}

/** How a GPS position and an AI guess compare. */
export type Agreement = "same" | "near" | "far";

/** same: under 2 km (the same spot, given the AI's rough estimate);
 *  near: under 50 km (the same city or area); far: anything more. */
export function agreement(km: number): Agreement {
  if (km < 2) return "same";
  if (km < 50) return "near";
  return "far";
}
