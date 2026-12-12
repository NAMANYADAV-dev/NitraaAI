/**
 * StegoPanel.tsx  -  the Hidden bits tab (Phase 4): data hidden in the
 * lowest bits of the pixels (steganography).
 *
 * WHAT IT DOES:
 *   1. The answer in one box: nothing found, maybe, or data hidden. For a
 *      JPEG / palette / tiny image: why the tests do not apply.
 *   2. The bit planes: bit 0 (lowest) and bit 1 of each colour, side by
 *      side, drawn pixel-sharp. Drawn for every image, JPEG too.
 *   3. The two numbers: the RS estimate and the chi-square "written from
 *      the top" share, per colour.
 *   4. The chi-square slices from top to bottom as a small bar chart (with
 *      every value also readable as text).
 *   5. How to read it, honestly (small messages and smarter tools slip by).
 */

import type { AnalysisResult, ChannelStego } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

const INTRO =
  "Every colour value is a number from 0 to 255, stored as 8 bits. Changing the lowest bit changes the colour by 1, which no eye can see, so steganography tools hide text or files there. This check looks at those bits.";

const NAMES: Record<ChannelStego["channel"], string> = { red: "Red", green: "Green", blue: "Blue", grey: "Grey" };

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

export default function StegoPanel({ result }: { result: AnalysisResult }) {
  const stego = result.stego;

  if (!stego || stego.planes.length === 0) {
    return (
      <ToolPanel title="Hidden bits" intro={INTRO}>
        <NotApplicable reason="The image could not be read for the hidden-bit check." />
      </ToolPanel>
    );
  }

  const finding = stego.findings[0];
  const answer = !stego.applicable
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
          tools write into the compressed numbers, which this check does not read.
        </p>
      </HowToRead>
    </ToolPanel>
  );
}
