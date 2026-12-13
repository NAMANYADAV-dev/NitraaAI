"use client";
/**
 * BeyondTools.tsx  -  "Beyond the usual forensics tools" (under How it works).
 *
 * WHAT IT DOES:
 *   Six cards, each about one thing NetraAI checks on top of the classic
 *   forensics maps (error levels, noise, ...). Every card has a small
 *   animated picture that tells its story in about two seconds:
 *
 *     1 One clear verdict     score dial counts up, numbered pins drop on
 *     2 Is the phone safe?    update status, known bugs, bugs used in attacks
 *     3 Hidden code           hex bytes are scanned, "<?php" lights up red
 *     4 Hidden messages       the lowest bits are drawn, a hidden block shows
 *     5 Sent through WhatsApp the file name gives it away, traces slide in
 *     6 Nothing kept          the photo fades away, the privacy promises tick
 *
 *   Every claim here matches a real NetraAI tool (no guess-based features).
 *   The photo in cards 1, 4 and 6 is a real one (DemoPhoto "alps").
 *
 * WHEN THE ANIMATIONS PLAY:
 *   - once, when the cards scroll into view (IntersectionObserver);
 *   - again when the mouse moves onto a card (its picture is rebuilt with a
 *     new `key`, which restarts its CSS animations);
 *   - never with the system "reduce motion" setting: the end state shows
 *     at once (see .bt-anim in globals.css).
 *   Until then every animated piece waits at its start state, paused.
 *
 *   The animations are plain CSS (globals.css, "Beyond the usual tools"),
 *   so the page needs no animation library.
 */

import { useEffect, useRef, useState, type ReactNode } from "react";

import DemoPhoto from "@/components/home/DemoPhoto";
import CountUp, { motionVars } from "@/components/motion/CountUp";

/** A replay on hover waits at least this long after the last one. */
const REPLAY_GAP_MS = 2200;

/** Short names for the shared motion helpers. */
const v = motionVars;
const Count = CountUp;

/* ======================================================================== */
/* The six pictures                                                         */
/* ======================================================================== */

/** 1. Score dial and pins on the photo. */
function VerdictArt() {
  const score = 62;
  const circumference = 2 * Math.PI * 30; // r = 30
  return (
    <div className="flex items-center gap-5">
      <div className="relative">
        <DemoPhoto name="alps" sizes="128px" className="w-32 rounded-[2px] shadow-sm" />
        {[
          { n: 1, x: 49, y: 38, d: 700 },
          { n: 2, x: 82, y: 72, d: 900 },
          { n: 3, x: 14, y: 80, d: 1100 },
        ].map((pin) => (
          <span
            key={pin.n}
            className="bt-anim bt-drop absolute grid size-5 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full bg-tag text-[10px] font-bold text-tag-ink ring-2 ring-tag/30"
            style={{ left: `${pin.x}%`, top: `${pin.y}%`, ...v(pin.d) }}
          >
            {pin.n}
          </span>
        ))}
      </div>
      <div className="relative grid size-[76px] place-items-center">
        <svg viewBox="0 0 76 76" className="absolute inset-0 -rotate-90" aria-hidden>
          <circle cx="38" cy="38" r="30" fill="none" strokeWidth="6" className="stroke-line" />
          <circle
            cx="38"
            cy="38"
            r="30"
            fill="none"
            strokeWidth="6"
            strokeLinecap="round"
            className="bt-anim bt-dial stroke-warn"
            style={v(150, {
              strokeDasharray: circumference,
              "--dial-full": circumference,
              "--dial-end": circumference * (1 - score / 100),
            })}
          />
        </svg>
        <span className="text-center leading-none">
          <Count to={score} delay={150} className="block font-display text-xl font-extrabold text-ink" />
          <span className="text-[9px] font-semibold uppercase tracking-wider text-muted">/ 100</span>
        </span>
      </div>
    </div>
  );
}

/** 2. The phone's security facts. */
function PhoneArt() {
  const rows: { label: string; value: ReactNode; tone: string; d: number }[] = [
    { label: "Security updates", value: "Ended Apr 2026", tone: "text-bad", d: 350 },
    { label: "Known bugs", value: <Count to={1247} delay={650} />, tone: "text-ink", d: 650 },
    {
      label: "Used in real attacks",
      value: (
        <span className="inline-flex items-center gap-1.5">
          <span className="bt-anim bt-ping size-1.5 rounded-full bg-bad" style={v(1500)} />
          <Count to={21} delay={950} />
        </span>
      ),
      tone: "text-bad",
      d: 950,
    },
  ];
  return (
    <div className="w-full max-w-[15.5rem] rounded-md border border-line bg-surface p-3 shadow-sm">
      <p className="flex items-center gap-2 text-xs font-semibold text-ink">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
          <rect x="6" y="2.5" width="12" height="19" rx="2.5" />
          <path d="M11 18.5h2" strokeLinecap="round" />
        </svg>
        iPhone XR
        <span className="ml-auto font-mono text-[10px] font-medium text-muted">iOS 17.2.1</span>
      </p>
      <ul className="mt-2.5 space-y-1.5 text-[11px]">
        {rows.map((row) => (
          <li key={row.label} className="bt-anim bt-rise flex items-center justify-between gap-2 border-t border-line pt-1.5" style={v(row.d)}>
            <span className="text-muted">{row.label}</span>
            <span className={`font-semibold ${row.tone}`}>{row.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** 3. Hex bytes scanned until the hidden script is found. */
function MalwareArt() {
  const rows = [
    { off: "0000", hex: "FF D8 FF E1 1C 45", txt: "....E" },
    { off: "0010", hex: "45 78 69 66 00 00", txt: "Exif.." },
    { off: "0020", hex: "3C 3F 70 68 70 20", txt: "<?php ", hit: true },
    { off: "0030", hex: "65 76 61 6C 28 24", txt: "eval($" },
  ];
  return (
    <div className="relative w-full max-w-[15.5rem]">
      <div className="relative overflow-hidden rounded-md border border-line bg-surface px-3 py-2 font-mono text-[10.5px] leading-[1.9] shadow-sm">
        {/* the scanner bar moving down the rows, stopping on the hit */}
        <span aria-hidden className="bt-anim bt-scanrows absolute inset-x-0 top-2 h-[20px] bg-iris/10" style={v(100)} />
        {rows.map((row) => (
          <p key={row.off} className="relative flex gap-2.5 whitespace-nowrap">
            <span className="text-muted/70">{row.off}</span>
            <span className={row.hit ? "bt-anim bt-hit rounded-[2px] px-0.5" : "text-muted"} style={row.hit ? v(1150) : undefined}>
              {row.hex}
            </span>
            <span className={row.hit ? "bt-anim bt-hit rounded-[2px] px-0.5 font-semibold" : "text-muted/70"} style={row.hit ? v(1150) : undefined}>
              {row.txt}
            </span>
          </p>
        ))}
      </div>
      <p className="bt-anim bt-pop absolute -bottom-3 right-2 rounded-full bg-bad px-2.5 py-0.5 text-[10px] font-semibold text-white shadow" style={v(1450)}>
        Script found in metadata
      </p>
    </div>
  );
}

/** 4. The lowest bit of each pixel, drawn as a grid: a written block shows up. */
function StegoArt() {
  const size = 10;
  // A fixed "random" pattern (the same on server and browser), with the top
  // three rows replaced by an even, written-looking block.
  const cells = Array.from({ length: size * size }, (_, i) => {
    const row = Math.floor(i / size);
    const noisy = ((i * 37 + 11) % 7) % 3 === 0;
    return { row, on: row < 3 ? i % 2 === 0 : noisy };
  });
  return (
    <div className="flex items-center gap-4">
      <DemoPhoto name="alps" sizes="96px" className="w-24 rounded-[2px] shadow-sm" />
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-muted" aria-hidden>
        <path d="M5 12h14M13 6l6 6-6 6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <div className="relative">
        <div className="grid grid-cols-10 gap-[2px] rounded-[3px] bg-surface p-1 shadow-sm ring-1 ring-line">
          {cells.map((cell, i) => (
            <span
              key={i}
              className={`bt-anim bt-cell size-[7px] rounded-[1px] ${cell.on ? "bg-ink/80" : "bg-line"}`}
              style={v(150 + cell.row * 70 + (i % size) * 12)}
            />
          ))}
        </div>
        {/* the block the tests flag */}
        <span
          aria-hidden
          className="bt-anim bt-frame absolute inset-x-0 top-0 h-[31px] rounded-[3px] border-2 border-iris bg-iris/10"
          style={v(1300)}
        />
        {/* centred by its wrapper: the pop animation uses `transform` itself */}
        <span className="absolute -bottom-6 left-1/2 -translate-x-1/2">
          <span className="bt-anim bt-pop block whitespace-nowrap rounded-full bg-iris px-2 py-0.5 text-[10px] font-semibold text-white" style={v(1550)}>
            Hidden data
          </span>
        </span>
      </div>
    </div>
  );
}

/** 5. A WhatsApp file name and the traces the app leaves. */
function SharedArt() {
  const chips = ["WhatsApp file name", "Camera metadata removed", "Resized to 1600 px"];
  return (
    <div className="flex w-full max-w-[15.5rem] flex-col items-start gap-2.5">
      <p className="bt-anim bt-rise rounded-md border border-line bg-surface px-2.5 py-1.5 font-mono text-[11px] text-ink shadow-sm" style={v(100)}>
        IMG-20240301-
        <span className="bt-anim bt-mark rounded-[2px] px-0.5" style={v(600)}>
          WA
        </span>
        0012.jpg
      </p>
      <ul className="flex flex-col gap-1.5">
        {chips.map((chip, i) => (
          <li
            key={chip}
            className="bt-anim bt-slide inline-flex items-center gap-1.5 rounded-full bg-iris-soft px-2.5 py-1 text-[11px] font-semibold text-iris"
            style={v(900 + i * 220)}
          >
            <span className="size-1.5 rounded-full bg-iris" />
            {chip}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** 6. The photo goes away, nothing is kept. */
function PrivacyArt() {
  const promises = ["Not saved after the analysis", "No account needed", "No cookies, no tracking"];
  return (
    <div className="flex items-center gap-5">
      <div className="relative grid h-[72px] w-24 place-items-center rounded-[3px] border-2 border-dashed border-line">
        <DemoPhoto name="alps" sizes="96px" className="bt-anim bt-vanish absolute inset-0 !h-full w-full rounded-[2px] object-cover" />
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          className="bt-anim bt-pop text-iris"
          style={v(1000)}
          aria-hidden
        >
          <rect x="5" y="11" width="14" height="10" rx="2" />
          <path d="M8 11V8a4 4 0 0 1 8 0v3" />
        </svg>
      </div>
      <ul className="space-y-1.5 text-[11px] font-medium text-ink">
        {promises.map((line, i) => (
          <li key={line} className="bt-anim bt-rise flex items-center gap-1.5" style={v(1100 + i * 200)}>
            <span className="grid size-4 place-items-center rounded-full bg-ok/10 text-ok">
              <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                <path d="M5 12.5l4.5 4.5L19 7.5" />
              </svg>
            </span>
            {line}
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ======================================================================== */
/* The cards                                                                */
/* ======================================================================== */

const CARDS: { title: string; text: string; art: () => ReactNode }[] = [
  {
    title: "One clear verdict",
    text: "A risk score from 0 to 100 and numbered findings pinned to their exact spot, instead of a pile of raw maps to read yourself.",
    art: VerdictArt,
  },
  {
    title: "Is the phone still safe?",
    text: "From the photo's own metadata: does the phone still get security updates, and which known bugs (NVD, CISA) affect its software.",
    art: PhoneArt,
  },
  {
    title: "Hidden code and files",
    text: "Scripts such as <?php hidden in the metadata, a ZIP glued after the image, or a program renamed to .jpg.",
    art: MalwareArt,
  },
  {
    title: "Hidden messages",
    text: "Chi-square and RS tests check the lowest bit of every pixel for data hidden by steganography tools.",
    art: StegoArt,
  },
  {
    title: "Sent through WhatsApp?",
    text: "Chat apps wipe evidence. NetraAI spots WhatsApp, Telegram, Facebook and Instagram traces, so you know how much the other checks can see.",
    art: SharedArt,
  },
  {
    title: "Nothing kept",
    text: "Your photo is analysed and not saved. The Privacy page lists every outside service and exactly what it gets.",
    art: PrivacyArt,
  },
];

function Card({ index, title, text, art: Art, play }: { index: number; title: string; text: string; art: () => ReactNode; play: boolean }) {
  // Bumping `run` rebuilds the picture, which restarts its animations.
  const [run, setRun] = useState(0);
  const lastRun = useRef(0);
  const replay = () => {
    if (!play) return;
    const now = Date.now();
    if (now - lastRun.current < REPLAY_GAP_MS) return;
    lastRun.current = now;
    setRun((r) => r + 1);
  };

  return (
    <article
      data-play={play}
      onMouseEnter={replay}
      className="bt-card bt-anim bt-rise group flex flex-col rounded-lg border border-line bg-surface p-3 transition-[border-color,box-shadow,transform] duration-300 hover:-translate-y-1 hover:border-iris/40 hover:shadow-[0_18px_36px_-22px_rgb(14_22_48/0.45)]"
      style={v(index * 90)}
    >
      <div
        aria-hidden
        className="relative grid h-44 place-items-center overflow-hidden rounded-md border border-line bg-paper bg-[radial-gradient(rgb(14_22_48/0.06)_1px,transparent_1px)] bg-[length:14px_14px] px-4"
      >
        <div key={run} className="contents">
          <Art />
        </div>
      </div>
      <div className="px-1.5 pb-1.5 pt-4">
        <h4 className="flex items-baseline gap-2 font-display text-lg font-bold tracking-[-0.01em] text-ink">
          <span className="font-mono text-xs font-medium text-iris">{String(index + 1).padStart(2, "0")}</span>
          {title}
        </h4>
        <p className="mt-1.5 text-sm leading-relaxed text-muted">{text}</p>
      </div>
    </article>
  );
}

export default function BeyondTools() {
  const gridRef = useRef<HTMLDivElement>(null);
  const [play, setPlay] = useState(false);

  // Start the animations the first time the cards are on screen.
  useEffect(() => {
    const grid = gridRef.current;
    if (!grid) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setPlay(true);
          observer.disconnect();
        }
      },
      { threshold: 0.2 },
    );
    observer.observe(grid);
    return () => observer.disconnect();
  }, []);

  return (
    <div className="mt-24">
      <div className="grid gap-4 lg:grid-cols-2 lg:items-end">
        <div>
          <p className="font-display text-sm font-semibold uppercase tracking-[0.12em] text-iris">Beyond the usual forensics tools</p>
          <h3 className="mt-3 font-display text-3xl font-extrabold tracking-[-0.025em] sm:text-4xl">More than error-level maps</h3>
        </div>
        <p className="max-w-[46ch] text-lg leading-relaxed text-muted lg:justify-self-end">
          Classic forensics tools show raw maps and leave the reading to you. NetraAI reads them for you, and checks these too.
        </p>
      </div>

      <div ref={gridRef} className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {CARDS.map((card, index) => (
          <Card key={card.title} index={index} play={play} {...card} />
        ))}
      </div>
    </div>
  );
}
