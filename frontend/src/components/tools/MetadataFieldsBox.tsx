/**
 * MetadataFieldsBox.tsx  -  steganography engine 6 (Metadata) on the Files &
 * scripts tab: data hidden INSIDE the metadata fields.
 *
 * WHAT IT SHOWS (from `result.stego_metadata`, backend stego_metadata.py):
 *   1. The engine's warning, if any (encoded block, random text, text after
 *      the zero byte, oversize field), as a coloured box.
 *   2. Every odd value: where it is (EXIF ImageDescription, XMP dc:note ...),
 *      what is odd about it, its size, what it decodes to, and a preview.
 *      Normal encoded data apps keep on purpose (Google depth maps ...) and
 *      files already reported under Hidden files are listed too, marked so.
 *   3. A one-line summary of how many fields were checked, and where.
 *
 * The box is left out when the file has no metadata at all.
 * Colour is never the only signal: every row also says its status in words.
 */

import { SEVERITY } from "@/lib/severity";
import { formatBytes } from "@/lib/format";
import type { AnalysisResult, MetadataHit } from "@/types/api";

/** Plain words for each issue the engine reports. */
const ISSUE: Record<string, string> = {
  "base64 block": "Base64 block (bytes written as letters)",
  "hex block": "Hex block (bytes written as 0–9 a–f)",
  "random text": "Random-looking text, no spaces",
  "text after NUL": "Text after the end of the value",
  "oversize field": "Far longer than this field is used for",
  "binary data": "Encrypted-looking binary data",
};

function status(hit: MetadataHit): { label: string; tone: string } {
  if (hit.known) return { label: "normal app data", tone: "text-muted" };
  if (hit.already_reported) return { label: "see Hidden files", tone: "text-muted" };
  return { label: SEVERITY[hit.severity].label, tone: SEVERITY[hit.severity].text };
}

export default function MetadataFieldsBox({ result }: { result: AnalysisResult }) {
  const meta = result.stego_metadata;
  if (!meta || meta.fields_checked === 0) return null;
  const warnings = meta.findings.filter((f) => f.severity !== "info");

  return (
    <section aria-label="Inside the metadata fields" className="mb-6">
      <h3 className="font-display text-lg font-bold">Inside the metadata fields</h3>
      <p className="mt-1 text-sm text-muted">
        Checked {meta.fields_checked.toLocaleString()} field{meta.fields_checked === 1 ? "" : "s"} in{" "}
        {meta.sources.join(", ")}. Fields should hold short readable values (a camera name, a date, a caption);
        long encoded blocks, random-looking text or text after a value&apos;s end are how hiding tools tuck data in.
      </p>

      {warnings.map((finding) => (
        <div
          key={finding.title}
          className={`mt-3 rounded-md border px-5 py-4 text-sm ${finding.severity === "high" ? "border-bad/40 bg-bad/5" : "border-warn/40 bg-warn/5"}`}
        >
          <p className={`font-semibold ${SEVERITY[finding.severity].text}`}>{finding.title}</p>
          <p className="mt-1 leading-relaxed text-ink">{finding.detail}</p>
        </div>
      ))}

      {meta.hits.length > 0 ? (
        <ul className="mt-3 divide-y divide-line rounded-md border border-line text-sm">
          {meta.hits.map((hit, i) => {
            const { label, tone } = status(hit);
            return (
              <li key={i} className="px-4 py-2.5">
                <p className="flex flex-wrap justify-between gap-x-4">
                  <span className="font-semibold text-ink">
                    {hit.source} <span className="font-mono text-xs">{hit.field}</span>
                  </span>
                  <span className={`text-xs font-semibold ${tone}`}>{label}</span>
                </p>
                <p className="text-xs text-muted">
                  {ISSUE[hit.issue] ?? hit.issue} · {hit.size.toLocaleString()} characters
                  {hit.decoded &&
                    ` · decodes to ${hit.decoded.kind}, ${formatBytes(hit.decoded.size)}, entropy ${hit.decoded.entropy.toFixed(1)}`}
                </p>
                {/* Untrusted text from the file: React shows it as plain text, never as HTML. */}
                {hit.preview && (
                  <p className="mt-1 rounded-sm bg-paper px-2 py-1 font-mono text-xs text-ink [overflow-wrap:anywhere]">
                    {hit.preview}
                  </p>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="mt-2 text-sm text-ink">Nothing hidden: every value looks like ordinary metadata.</p>
      )}
    </section>
  );
}
