/**
 * next.config.ts  -  Next.js settings, including the website's SECURITY HEADERS.
 *
 * SECURITY HEADERS (added to every page the website sends):
 *   Rules the browser enforces for our pages. Even if an attacker ever got
 *   some code into a page, the browser would refuse to let it do much.
 *
 *   Content-Security-Policy (CSP) - the main one. What the page may load
 *   and where it may send data:
 *     connect-src  the page may only TALK to itself and our backend
 *                  (NEXT_PUBLIC_API_URL). Stolen data has nowhere to go.
 *     img-src      pictures from: the site itself, "blob:" (your own upload,
 *                  shown from memory), "data:" (the result pictures the
 *                  backend sends inside its reply), OpenStreetMap map tiles,
 *                  and Wikimedia Commons thumbnails (photos of an AI-guessed
 *                  place; the privacy page says so).
 *     script-src   scripts only from our own site. 'unsafe-inline' is
 *                  needed because Next.js puts small start-up scripts in the
 *                  page; removing it would need a fresh "nonce" on every
 *                  visit, which forces every page to be built per visitor
 *                  (slower, no caching). React already escapes all text we
 *                  show, so injected HTML/scripts are not expected.
 *     style-src    our CSS plus inline styles (React and the map use them).
 *     frame-ancestors 'none'  no other site may show us inside an <iframe>
 *                  (stops "clickjacking": tricking you into clicking).
 *     object-src 'none', base-uri 'self', form-action 'self'
 *                  close old tricks (plugins, changing the page's base
 *                  address, forms posting elsewhere).
 *   X-Frame-Options: DENY          the same iframe rule for older browsers
 *   X-Content-Type-Options: nosniff  files are used only as what they say
 *   Referrer-Policy                other sites see only our site's name, not
 *                                  the page address (OpenStreetMap's tile
 *                                  rules ask for a referrer, so not "none")
 *   Permissions-Policy             no camera, microphone, location, payment...
 *                                  (we never need them)
 *   Cross-Origin-Opener-Policy     pages we link to cannot reach back into ours
 *   Strict-Transport-Security      (live site only) always use https
 *
 * If you add a new outside service (e.g. a new API or image host), add its
 * address to the matching line below, or the browser will block it.
 * Check: browser DevTools > Console shows "Refused to ..." for blocked items.
 */
import type { NextConfig } from "next";

const isDev = process.env.NODE_ENV === "development";

/** The backend's origin ("https://name.hf.space"), the only API the page may call. */
function backendOrigin(): string {
  const url = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  try {
    return new URL(url).origin;
  } catch {
    throw new Error(`NEXT_PUBLIC_API_URL is not a valid address: "${url}"`);
  }
}

const OSM_TILES = "https://tile.openstreetmap.org";
// Wikimedia's two image hosts (big originals get thumbnails from thumb.*).
const WIKIMEDIA_THUMBS = "https://upload.wikimedia.org https://thumb.wikimedia.org";

const contentSecurityPolicy = [
  "default-src 'self'",
  // 'unsafe-eval' only while developing: React uses it for better error pages.
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  `img-src 'self' blob: data: ${OSM_TILES} ${WIKIMEDIA_THUMBS}`,
  "font-src 'self'",
  // ws: only while developing: the live-reload connection of `npm run dev`.
  `connect-src 'self' ${backendOrigin()}${isDev ? " ws://localhost:* ws://127.0.0.1:*" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
  ...(isDev ? [] : ["upgrade-insecure-requests"]),
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()",
  },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  ...(isDev ? [] : [{ key: "Strict-Transport-Security", value: "max-age=63072000" }]),
];

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // Do not announce "X-Powered-By: Next.js" (no need to tell attackers).
  poweredByHeader: false,
  async headers() {
    return [{ source: "/(.*)", headers: securityHeaders }];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
