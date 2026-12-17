/**
 * StegoPanel.tsx  -  the Hidden bits tab (Phase 4): data hidden in the
 * lowest bits of the pixels (steganography).
 *
 * WHAT IT DOES:
 *   1. The answer in one box: nothing found, maybe, or data hidden. For a
 *      JPEG / palette / tiny image: why the tests do not apply. When the
 *      Pixel engine READ a file or message, that (stronger) answer is shown.
 *   1a. For a JPEG: the Frequency engine's test of the stored numbers
 *      (JSteg chi-square share; the F5 estimate is shown only).
 *   1b. What the Pixel engine read out of the lowest bits (zsteg-style):
 *      each way that gave a file or text, with its first characters.
 *   2. The bit planes: bit 0 (lowest) and bit 1 of each colour, side by
 *      side, drawn pixel-sharp. Drawn for every image, JPEG too.
 *   2b. Viewer filters (StegoFiltersBox): any bit plane, XOR of two planes,
 *      random colours, made in the browser and shown in the image above.
 *   3. The two numbers: the RS estimate and the chi-square "written from
 *      the top" share, per colour. Then the Statistical engine's second
 *      opinion (SPA, RS + SPA mix, ±1 test), shown only, never scored.
 *   4. The chi-square slices from top to bottom as a small bar chart (with
 *      every value also readable as text).
 *   5. How to read it, honestly (small messages and smarter tools slip by).
 */

import { SEVERITY } from "@/lib/severity";
import type { AnalysisResult, ChannelStego, Finding, PixelHit } from "@/types/api";

import type { StageCompare } from "./ColoursPanel";
import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";
import StegoFiltersBox from "./StegoFiltersBox";

const INTRO =
  "Every colour value is a number from 0 to 255, stored as 8 bits. Changing the lowest bit changes the colour by 1, which no eye can see, so steganography tools hide text or files there. This check looks at those bits.";

const NAMES: Record<ChannelStego["channel"], string> = { red: "Red", green: "Green", blue: "Blue", grey: "Grey" };

const COLOUR: Record<string, string> = { r: "red", g: "green", b: "blue", a: "alpha", grey: "grey" };

/** "bit 0 of red, green and blue · rows · highest bit first". */
function howRead(hit: PixelHit): string {
  const colours = hit.channels === "grey" ? ["grey"] : [...hit.channels].map((ch) => COLOUR[ch] ?? ch);
  const listed = colours.length === 1 ? colours[0] : `${colours.slice(0, -1).join(", ")} and ${colours.at(-1)}`;
  return [
    `${hit.bits === 1 ? "bit 0" : "bits 1 and 0"} of ${listed}`,
    hit.order === "rows" ? "row by row" : "column by column",
    hit.bit_order === "msb" ? "highest bit first" : "lowest bit first",
    ...(hit.offset ? ["after a 4-byte length"] : []),
  ].join(" · ");
}

/** The more serious of two findings (the Pixel engine's wins a tie). */
function stronger(a: Finding | undefined, b: Finding | undefined): Finding | undefined {
  if (!a) return b;
  if (!b) return a;
  return SEVERITY[b.severity].rank >= SEVERITY[a.severity].rank ? b : a;
}

function pct(share: number): string {
  return `${Math.round(share * 100)}%`;
}

/** The chi-square p of each slice, top of the image on the left. */
function SliceChart({ channel }: { channel: ChannelStego }) {
  const n = channel.chi_curve.length;
  const width = 240;
  const height = 48;
  const bar = width / Math.max(n, 1);
  return (
    <figure>
      <figcaption className="mb-1 text-xs font-semibold text-ink">{NAMES[channel.channel]}</figcaption>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-12 w-full rounded-sm bg-paper"
        role="img"
        aria-label={`${NAMES[channel.channel]}: chi-square p of ${n} slices from top to bottom: ${channel.chi_curve
          .map((p) => p.toFixed(2))
          .join(", ")}`}
      >
        {channel.chi_curve.map((p, i) => (
          <rect
            key={i}
            x={i * bar + 0.5}
            y={height * (1 - p)}
            width={Math.max(bar - 1, 0.5)}
            height={height * p}
            className={p >= 0.95 ? "fill-warn" : "fill-muted/40"}
          >
            <title>{`Slice ${i + 1} of ${n}: p = ${p.toFixed(3)}`}</title>
          </rect>
        ))}
        {/* The 0.95 line: bars above it have evened-out pairs. */}
        <line x1="0" x2={width} y1={height * 0.05} y2={height * 0.05} className="stroke-ink/30" strokeDasharray="3 3" />
      </svg>
    </figure>
  );
}

export default function StegoPanel({
  result,
  file,
  onCompare,
}: {
  result: AnalysisResult;
  /** The uploaded file, for the viewer filters (its exact pixels). */
  file: File | null;
  /** Shows a viewer filter in the image area above. */
  onCompare: (compare: StageCompare | null) => void;
}) {
  const stego = result.stego;

  if (!stego || stego.planes.length === 0) {
    return (
      <ToolPanel title="Hidden bits" intro={INTRO}>
        <NotApplicable reason="The image could not be read for the hidden-bit check." />
      </ToolPanel>
    );
  }

  const pixel = result.stego_pixel ?? null;
  // A file or message READ out of the bits beats a measurement.
  const pixelFinding = pixel?.findings.find((f) => f.severity !== "info");
  const frequency = result.stego_frequency?.applicable ? result.stego_frequency : null;
  const finding = frequency
    ? frequency.findings[0]                 // a JPEG: its stored numbers are what can be tested
    : stronger(stego.findings[0], pixelFinding);
  const answer = !stego.applicable && !frequency
    ? { tone: "border-line bg-paper", colour: "text-ink", title: "Tests do not apply to this file", text: stego.reason }
    : finding?.severity === "high"
      ? { tone: "border-bad/40 bg-bad/5", colour: "text-bad", title: finding.title, text: finding.detail }
      : finding?.severity === "medium"
        ? { tone: "border-warn/40 bg-warn/5", colour: "text-warn", title: finding.title, text: finding.detail }
        : { tone: "border-ok/40 bg-ok/5", colour: "text-ok", title: finding?.title ?? "No data found", text: finding?.detail ?? "" };

  // Group the planes by colour: one row per colour, bit 0 then bit 1.
  const colours = [...new Set(stego.planes.map((p) => p.channel))];

  return (
    <ToolPanel title="Hidden bits" intro={INTRO}>
      {/* ---- 1. The answer ---- */}
      <div className={`rounded-md border px-5 py-4 ${answer.tone}`}>
        <p className={`font-display text-lg font-bold ${answer.colour}`}>{answer.title}</p>
        <p className="mt-1 text-sm leading-relaxed text-ink">{answer.text}</p>
      </div>

      {/* ---- 1a. A JPEG's stored numbers (Frequency engine) ---- */}
      {frequency && (
        <section aria-label="The JPEG's stored numbers" className="mt-6">
          <h3 className="font-display text-base font-bold">The JPEG&apos;s stored numbers</h3>
          <p className="mt-1 text-sm text-muted">
            A JPEG keeps 64 numbers for every 8×8 block (DCT coefficients). JPEG hiding tools write there, so these
            tests read those numbers back. The lowest pixel bits below cannot hold data in a JPEG.
          </p>
          <dl className="mt-3 grid grid-cols-3 gap-x-6">
            <Stat label="Evened-out from the start" value={pct(frequency.jsteg_share)} />
            <Stat
              label="F5 estimate (shown only)"
              value={frequency.f5_estimate === null ? "n/a" : frequency.f5_estimate.toFixed(2)}
            />
            <Stat label="Blocks tested" value={frequency.blocks_tested.toLocaleString()} />
          </dl>
          <p className="mt-2 text-xs text-muted">
            JSteg writes message bits into the lowest bit of these numbers from the first block on, which evens out
            pairs of values (2 and 3, 4 and 5 …); no clean JPEG we measured showed that. The F5 estimate overlaps clean
            photos, so it never changes the score.
          </p>
        </section>
      )}

      {/* ---- 1b. Read out of the lowest bits (Pixel engine) ---- */}
      {pixel?.applicable && (
        <section aria-label="Read out of the lowest bits" className="mt-6">
          <h3 className="font-display text-base font-bold">Read out of the lowest bits</h3>
          {pixel.hits.length === 0 ? (
            <p className="mt-1 text-sm text-muted">
              Tried {pixel.ways_tried} ways of reading them (each colour order, 1 or 2 bits, rows or columns, highest
              or lowest bit first), as the zsteg tool does. None gave a file or readable text.
            </p>
          ) : (
            <>
              <p className="mt-1 text-sm text-muted">
                Tried {pixel.ways_tried} ways; these gave something. When several give text, the longest is the real
                message: reading with the wrong number of bits can give half-letters too.
              </p>
              <ul className="mt-2 divide-y divide-line rounded-md border border-line">
                {[...pixel.hits]
                  .sort((a, b) => b.length - a.length)
                  .map((hit, i) => (
                    <li key={i} className="px-4 py-2.5 text-sm">
                      <p className="font-semibold text-ink">
                        {hit.kind === "text" ? "Text" : hit.kind === "code" ? "Program code" : hit.kind}
                      </p>
                      <p className="text-xs text-muted">{howRead(hit)}</p>
                      {/* Untrusted text from the file: React shows it as plain text, never as HTML. */}
                      {hit.preview && (
                        <p className="mt-1 rounded-sm [overflow-wrap:anywhere] bg-paper px-2 py-1 font-mono text-xs text-ink">
                          {hit.preview}
                        </p>
                      )}
                    </li>
                  ))}
              </ul>
            </>
          )}
        </section>
      )}

      {/* ---- 2. The bit planes ---- */}
      <h3 className="mt-6 font-display text-base font-bold">Bit planes</h3>
      <p className="mt-1 text-sm text-muted">
        White = the bit is 1, black = 0. In a clean photo the lowest bit is grain that still follows the picture a
        little; hidden data turns it into even, featureless noise, often only in one part.
      </p>
      <div className="mt-3 space-y-4">
        {colours.map((channel) => (
          <div key={channel} className="grid grid-cols-2 gap-4">
            {stego.planes
              .filter((p) => p.channel === channel)
              .map((plane) => (
                <figure key={plane.bit}>
                  {/* eslint-disable-next-line @next/next/no-img-element -- a data URL made by the backend */}
                  <img
                    src={plane.image}
                    alt={`${NAMES[plane.channel]} bit ${plane.bit}${plane.bit === 0 ? " (lowest)" : ""} of every pixel`}
                    className="w-full rounded-sm border border-line [image-rendering:pixelated]"
                  />
                  <figcaption className="mt-1 text-xs text-muted">
                    <span className="font-semibold text-ink">{NAMES[plane.channel]}</span> · bit {plane.bit}
                    {plane.bit === 0 ? " (lowest, where data is hidden)" : " (for comparison)"}
                  </figcaption>
                </figure>
              ))}
          </div>
        ))}
      </div>

      {/* ---- 2b. Viewer filters (StegSolve-style, in the browser) ---- */}
      <StegoFiltersBox file={file} onCompare={onCompare} />

      {stego.applicable && (
        <>
          {/* ---- 3. The numbers ---- */}
          <dl className="mt-6 grid grid-cols-4 gap-x-6">
            <Stat label="RS estimate" value={pct(stego.rs_estimate)} />
            <Stat label="Written from the top" value={pct(stego.chi_embedded_share)} />
            {stego.channels.map((c) => (
              <Stat key={c.channel} label={`${NAMES[c.channel]} RS`} value={pct(c.rs_estimate)} />
            ))}
          </dl>
          {/* ---- 3b. Second opinion (Statistical engine; shown, not scored) ---- */}
          {result.stego_stats?.applicable && (
            <>
              <h3 className="mt-6 font-display text-base font-bold">Second opinion</h3>
              <p className="mt-1 text-sm text-muted">
                Sample Pairs Analysis measures the same thing as RS in another way; the mix is their average. The ±1
                ratio looks for tools that change values by one instead of replacing the last bit (lower = smoother
                histogram). These numbers do not change the score yet: noisy photos with clipped black or white
                areas can raise them too, so they are checked against real labelled photos first.
              </p>
              <dl className="mt-3 grid grid-cols-4 gap-x-6">
                <Stat label="SPA estimate" value={pct(result.stego_stats.spa_estimate)} />
                <Stat label="RS + SPA mix" value={pct(result.stego_stats.mixed_estimate)} />
                <Stat
                  label="±1 ratio"
                  value={result.stego_stats.matching_ratio === null ? "n/a" : result.stego_stats.matching_ratio.toFixed(2)}
                />
              </dl>
            </>
          )}
          {stego.sampled_rows_every > 1 && (
            <p className="mt-2 text-xs text-muted">
              A big image: every {stego.sampled_rows_every}th row of pixels was tested.
            </p>
          )}

          {/* ---- 4. Chi-square, slice by slice ---- */}
          <h3 className="mt-6 font-display text-base font-bold">Chi-square, top to bottom</h3>
          <p className="mt-1 text-sm text-muted">
            Each bar is one slice of the image. Tall saffron bars (above the dashed line) have pairs of values evened
            out, which writing message bits does. Hover a bar for its value.
          </p>
          <div className="mt-3 grid grid-cols-3 gap-6">
            {stego.channels.map((c) => (
              <SliceChart key={c.channel} channel={c} />
            ))}
          </div>
        </>
      )}

      {/* ---- 5. How to read it ---- */}
      <HowToRead>
        <p>
          <strong className="text-ink">RS estimate</strong> is the share of pixels whose lowest bit seems to carry a
          message. Clean photos measured 0–17%; this check warns from 22% and is sure from 40%.{" "}
          <strong className="text-ink">Written from the top</strong> is how far down the image a message written in
          order goes (simple tools start at the first pixel).
        </p>
        <p className="mt-2">
          A very small message (a few per cent of the pixels), or one hidden with a smarter tool that changes values by
          ±1 instead of replacing the bit, can go unseen. JPEG files cannot keep data in these bits at all: JPEG hiding
          tools write into the compressed numbers, which the JPEG section above tests.
        </p>
      </HowToRead>
    </ToolPanel>
  );
}
