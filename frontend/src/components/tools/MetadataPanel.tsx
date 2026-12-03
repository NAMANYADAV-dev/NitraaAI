/**
 * MetadataPanel.tsx  -  shows the metadata tool's full result (Phase 2).
 *
 * WHAT IT DOES:
 *   Three parts, using the `metadata` field of the analysis result:
 *     1. Key facts: camera, software, date taken, date last saved.
 *     2. Location: the GPS position, with a link that opens it on
 *        OpenStreetMap (a free map, no account needed).
 *     3. All tags: every EXIF tag in a table, folded away by default
 *        inside a native <details> element ("Show all 42 tags").
 *   If the photo had no EXIF at all, it says so instead.
 *
 * SAFETY:
 *   Every value here was written by whoever made the file, so it is
 *   untrusted. React shows it as plain text (it escapes it), so even a tag
 *   containing <script> can never run. The map link is built only from the
 *   two GPS NUMBERS, never from tag text.
 *
 *   No state or browser actions, so it needs no "use client".
 */

import type { MetadataResult } from "@/types/api";

/** One row of the key facts: a label and its value (or "Not recorded"). */
function Fact({ label, value }: { label: string; value: string | null }) {
  return (
    <div className="border-t border-line py-3">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className={`mt-0.5 break-words font-medium ${value ? "text-ink" : "text-muted"}`}>
        {value ?? "Not recorded"}
      </dd>
    </div>
  );
}

export default function MetadataPanel({ metadata }: { metadata: MetadataResult }) {
  const tagEntries = Object.entries(metadata.tags);
  const device =
    [metadata.camera_make, metadata.camera_model].filter(Boolean).join(" ") || null;

  return (
    <section aria-labelledby="metadata-heading" className="rounded-md border border-line bg-surface p-6 sm:p-8">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="metadata-heading" className="font-display text-2xl font-extrabold tracking-[-0.02em]">
          Metadata
        </h2>
        <p className="text-sm text-muted">
          {metadata.has_exif ? `${tagEntries.length} tags found in the file` : "No EXIF data in this file"}
        </p>
      </div>

      {!metadata.has_exif ? (
        <p className="mt-4 max-w-[60ch] leading-relaxed text-muted">
          This image carries no camera metadata. Social media apps and messengers remove it automatically, but it
          can also be removed on purpose to hide where a photo came from.
        </p>
      ) : (
        <>
          {/* ================= 1 + 2. Key facts and location ================= */}
          <div className="mt-4 grid gap-x-10 md:grid-cols-2">
            <dl>
              <Fact label="Camera or phone" value={device} />
              <Fact label="Software" value={metadata.software} />
              <Fact label="Taken" value={metadata.taken_at} />
              <Fact label="Last saved" value={metadata.modified_at} />
            </dl>

            <div className="border-t border-line py-3">
              <p className="text-sm text-muted">Location</p>
              {metadata.gps ? (
                <>
                  <p className="mt-0.5 font-mono text-sm text-ink">
                    {metadata.gps.latitude}, {metadata.gps.longitude}
                  </p>
                  <a
                    // Built from numbers only. rel="noopener noreferrer": the map
                    // site gets no link back to this page and no referrer.
                    href={`https://www.openstreetmap.org/?mlat=${metadata.gps.latitude}&mlon=${metadata.gps.longitude}#map=16/${metadata.gps.latitude}/${metadata.gps.longitude}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="mt-3 inline-flex items-center gap-2 rounded-md border border-line px-3.5 py-2 text-sm font-semibold text-iris transition-colors hover:border-iris"
                  >
                    {/* map pin */}
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                      <path d="M12 21s7-6.2 7-11.5a7 7 0 0 0-14 0C5 14.8 12 21 12 21Z" />
                      <circle cx="12" cy="9.5" r="2.5" />
                    </svg>
                    Open in map
                    <span className="sr-only">(opens OpenStreetMap in a new tab)</span>
                  </a>
                  <p className="mt-3 text-sm leading-relaxed text-muted">
                    Anyone with this file can see where it was taken.
                  </p>
                </>
              ) : (
                <p className="mt-0.5 font-medium text-muted">Not recorded</p>
              )}
            </div>
          </div>

          {/* ================= 3. All tags ================= */}
          {/* <details> is the browser's own open/close box: keyboard and
              screen-reader friendly with no extra code. */}
          <details className="group mt-6 border-t border-line pt-4">
            <summary className="flex cursor-pointer list-none items-center gap-2 font-semibold text-ink hover:text-iris">
              {/* chevron turns when open */}
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden
                className="transition-transform group-open:rotate-90"
              >
                <path d="M9 6l6 6-6 6" />
              </svg>
              Show all {tagEntries.length} tags
            </summary>

            <div className="mt-4 max-h-96 overflow-auto rounded-sm border border-line">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 bg-paper">
                  <tr>
                    <th scope="col" className="px-4 py-2.5 font-semibold">Tag</th>
                    <th scope="col" className="px-4 py-2.5 font-semibold">Value</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {tagEntries.map(([name, value]) => (
                    <tr key={name}>
                      <td className="whitespace-nowrap px-4 py-2 align-top text-muted">{name}</td>
                      {/* Monospace: raw values, read exactly as stored. */}
                      <td className="break-all px-4 py-2 font-mono text-xs text-ink">{value}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  );
}
