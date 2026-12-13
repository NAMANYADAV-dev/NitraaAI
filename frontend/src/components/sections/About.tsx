"use client";
/**
 * About.tsx  -  the "About" section (navbar link: 03 About).
 *
 * WHAT IT DOES:
 *   Six parts, top to bottom:
 *     1. The name: the Sanskrit word "नेत्र" (netra, "eye") set very large.
 *        Devanagari letters hang from a top bar (the shirorekha), which is
 *        exactly where the NetraAI logo comes from. When it scrolls into
 *        view, a teal "eye" line scans across it and the word appears
 *        behind it. Next to it, what NetraAI is, in two short paragraphs.
 *     2. NetraAI in numbers: four true numbers that count up.
 *     3. Who it is for: three cards, each with a real situation and the
 *        checks that answer it.
 *     4. What we promise: four honest principles, including the AI rule.
 *     5. Built on open data: the outside sources the facts come from.
 *     6. A closing call to action on a dark panel, with a faint real photo
 *        behind it and a slowly turning "iris" ring.
 *
 *   The animations play once, when each part is first seen (useInView),
 *   and not at all with the system "reduce motion" setting (globals.css).
 *
 * KEEP IT TRUE:
 *   The privacy promise says images are analysed in memory and not saved.
 *   That is how the backend works today. If that ever changes (for example
 *   saved case history in Phase 9), change this text in the same update.
 *   The numbers must stay true too: TOOLS_ON_EVERY_PHOTO counts the tools
 *   /api/analyze runs (24 today, shown as "20+"), TESTS the backend tests
 *   (1,157 today, shown as "1150+"). The AI promise matches the backend:
 *   AI answers are labelled and never change the risk score.
 *
 * WHY "use client":
 *   The closing button opens the file picker (a browser action).
 */

import Link from "next/link";
import type { ReactNode } from "react";

import DemoPhoto from "@/components/home/DemoPhoto";
import CountUp, { motionVars as v } from "@/components/motion/CountUp";
import { useInView } from "@/lib/use-in-view";

/* ---- Tiny line icons, drawn with the current text colour -------------- */
function Icon({ children }: { children: ReactNode }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {children}
    </svg>
  );
}

const AUDIENCE = [
  {
    title: "Journalists and fact-checkers",
    scene: "A flood photo goes viral. Was it edited, and do its GPS and date fit the story?",
    checks: ["Edited areas", "GPS and address", "Sent through WhatsApp?"],
    // newspaper
    icon: (
      <Icon>
        <path d="M4 5h13v14H6a2 2 0 0 1-2-2Z" />
        <path d="M17 9h3v8a2 2 0 0 1-2 2M8 9h5M8 13h5M8 16h3" />
      </Icon>
    ),
  },
  {
    title: "Investigators and security teams",
    scene: "A .jpg arrives from an unknown sender. Is a ZIP file or a script hidden inside it?",
    checks: ["Hidden files", "Scripts in metadata", "VirusTotal check"],
    // shield with a check
    icon: (
      <Icon>
        <path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6Z" />
        <path d="M9 12l2 2 4-4" />
      </Icon>
    ),
  },
  {
    title: "Students and researchers",
    scene: "See error levels, noise and hidden bits on your own photo, each with a plain explanation.",
    checks: ["Error levels", "Noise", "Hidden bits"],
    // open book
    icon: (
      <Icon>
        <path d="M3 5.5C5.5 4.5 8.5 4.5 12 6.5v13c-3.5-2-6.5-2-9-1Z" />
        <path d="M21 5.5c-2.5-1-5.5-1-9 1v13c3.5-2 6.5-2 9-1Z" />
      </Icon>
    ),
  },
];

const PROMISES = [
  {
    title: "Your image stays private",
    text: "It is analysed in memory and never saved on our server. No accounts, cookies or tracking.",
    // lock
    icon: (
      <Icon>
        <rect x="5" y="10.5" width="14" height="10" rx="2" />
        <path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" />
      </Icon>
    ),
  },
  {
    title: "Evidence, not guesses",
    text: "Every finding says what was found and where, so you can check it yourself.",
    // magnifier
    icon: (
      <Icon>
        <circle cx="11" cy="11" r="6.5" />
        <path d="M16 16l4.5 4.5" />
      </Icon>
    ),
  },
  {
    title: "AI is labelled, and never scores",
    text: "Where AI helps (guessing a place, looking up a phone), it is marked as AI and never changes the risk score.",
    // sparkle
    icon: (
      <Icon>
        <path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9Z" />
        <path d="M18.5 16v4M16.5 18h4" />
      </Icon>
    ),
  },
  {
    title: "Honest about limits",
    text: "When a check cannot decide, NetraAI says so instead of guessing.",
    // info circle
    icon: (
      <Icon>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 11v5M12 7.5v.01" />
      </Icon>
    ),
  },
];

/** True numbers about NetraAI (see KEEP IT TRUE at the top). */
const NUMBERS = [
  { value: 20, suffix: "+", label: "checks on every photo" },
  { value: 1150, suffix: "+", label: "automated tests" },
  { value: 0, suffix: "", label: "photos saved" },
  { value: 0, suffix: "", label: "accounts, cookies or trackers" },
];

/** Where NetraAI's outside facts come from (the Privacy page lists what each gets). */
const SOURCES = [
  { name: "NVD", what: "known security bugs" },
  { name: "CISA KEV", what: "bugs used in attacks" },
  { name: "endoflife.date", what: "update support" },
  { name: "OpenStreetMap", what: "addresses" },
  { name: "Wikipedia & Wikimedia", what: "place facts and photos" },
  { name: "VirusTotal", what: "known malware" },
];

/** A short list with an icon tile, a bold title and one line of text. */
function IconList({ items }: { items: { title: string; text: string; icon: ReactNode }[] }) {
  return (
    <ul className="divide-y divide-line border-y border-line">
      {items.map((item) => (
        <li key={item.title} className="flex gap-4 py-5">
          <span className="grid size-10 shrink-0 place-items-center rounded-md bg-iris-soft text-iris">{item.icon}</span>
          <span>
            <span className="block font-display text-[17px] font-bold tracking-[-0.01em]">{item.title}</span>
            <span className="mt-0.5 block text-sm leading-relaxed text-muted">{item.text}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

export default function About() {
  // Each part plays its animation the first time it is seen.
  const [nameRef, nameIn] = useInView<HTMLDivElement>(0.4);
  const [numbersRef, numbersIn] = useInView<HTMLDListElement>(0.4);
  const [cardsRef, cardsIn] = useInView<HTMLUListElement>(0.2);
  const [sourcesRef, sourcesIn] = useInView<HTMLUListElement>(0.4);

  // Open the hero's file picker if it is on screen; otherwise (a result is
  // showing) go back up to the workbench.
  const startAnalysis = () => {
    const input = document.getElementById("image-upload");
    if (input) input.click();
    else document.getElementById("home")?.scrollIntoView();
  };

  return (
    <section id="about" className="border-t border-line py-20">
      {/* =============== 1. The name =============== */}
      <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] lg:gap-16">
        <div ref={nameRef} data-play={nameIn}>
          <h2 className="font-display text-4xl font-extrabold tracking-[-0.03em] sm:text-5xl">About NetraAI</h2>

          {/* The Sanskrit word, big. lang="sa" tells browsers and screen
              readers it is Sanskrit. The teal line is the "eye" scanning
              across it; the word appears behind the line. */}
          <p className="mt-14 flex items-end gap-5">
            <span className="relative inline-block">
              <span lang="sa" className="ab-wipe bt-anim block text-[6.5rem] font-bold leading-[0.9] text-ink sm:text-[8rem]" style={v(150)}>
                नेत्र
              </span>
              <span
                aria-hidden
                className="ab-scan bt-anim pointer-events-none absolute -inset-y-2 left-0 w-0.5 rounded-full bg-iris shadow-[0_0_14px_3px_rgb(11_122_117/0.45)]"
                style={v(150)}
              />
            </span>
            <span className="bt-anim bt-rise pb-3 text-sm leading-snug text-muted" style={v(1100)}>
              <span className="block font-semibold text-ink">netra</span>
              Sanskrit for &ldquo;eye&rdquo;
            </span>
          </p>
        </div>

        <div className="lg:pt-2">
          <p className="font-display text-2xl font-semibold leading-snug tracking-[-0.015em] text-ink sm:text-[1.75rem]">
            A second pair of eyes for every photo. NetraAI checks whether an image was edited, what it hides, and
            where and how it was taken.
          </p>
          <p className="mt-5 max-w-[60ch] leading-relaxed text-muted">
            Photos travel fast and are easy to change. Editing apps, chat apps that strip the details and files
            with something hidden inside make it hard to trust what you see. NetraAI looks underneath the picture,
            at its pixels, its bytes and its metadata, and shows you what it found, marked on the image itself.
          </p>
        </div>
      </div>

      {/* =============== 2. NetraAI in numbers =============== */}
      <dl
        ref={numbersRef}
        data-play={numbersIn}
        className="mt-16 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line md:grid-cols-4"
      >
        {NUMBERS.map((item, index) => (
          <div key={item.label} className="bt-anim bt-rise bg-surface px-6 py-6" style={v(index * 120)}>
            <dt className="sr-only">{item.label}</dt>
            <dd className="font-display text-4xl font-extrabold tracking-[-0.03em] text-ink sm:text-5xl">
              {item.value > 0 ? <CountUp to={item.value} delay={index * 120 + 150} /> : "0"}
              <span className="text-iris">{item.suffix}</span>
            </dd>
            <dd aria-hidden className="mt-1 text-sm text-muted">
              {item.label}
            </dd>
          </div>
        ))}
      </dl>

      {/* =============== 3. Who it is for =============== */}
      <h3 className="mt-20 font-display text-xl font-bold tracking-[-0.01em]">Who it is for</h3>
      <ul ref={cardsRef} data-play={cardsIn} className="mt-5 grid gap-5 md:grid-cols-3">
        {AUDIENCE.map((item, index) => (
          <li
            key={item.title}
            className="bt-anim bt-rise group flex flex-col rounded-lg border border-line bg-surface p-5 transition-[border-color,box-shadow,transform] duration-300 hover:-translate-y-1 hover:border-iris/40 hover:shadow-[0_18px_36px_-22px_rgb(14_22_48/0.45)]"
            style={v(index * 110)}
          >
            <span className="grid size-10 place-items-center rounded-md bg-iris-soft text-iris transition-colors group-hover:bg-iris group-hover:text-white">
              {item.icon}
            </span>
            <span className="mt-4 font-display text-[17px] font-bold tracking-[-0.01em]">{item.title}</span>
            <span className="mt-2 flex-1 border-l-2 border-tag pl-3 text-sm leading-relaxed text-ink/80">{item.scene}</span>
            <span className="mt-4 flex flex-wrap gap-1.5">
              {item.checks.map((check) => (
                <span key={check} className="rounded-full bg-paper px-2.5 py-1 text-xs font-semibold text-muted ring-1 ring-line">
                  {check}
                </span>
              ))}
            </span>
          </li>
        ))}
      </ul>

      {/* =============== 4 + 5. What we promise / Built on open data =============== */}
      <div className="mt-16 grid gap-12 md:grid-cols-2 lg:gap-16">
        <div>
          <h3 className="mb-5 font-display text-xl font-bold tracking-[-0.01em]">What we promise</h3>
          <IconList items={PROMISES} />
          <Link href="/privacy" className="mt-6 inline-block font-display text-[15px] font-semibold text-iris hover:underline">
            Read exactly what happens to your photo &rarr;
          </Link>
        </div>
        <div>
          <h3 className="font-display text-xl font-bold tracking-[-0.01em]">Built on open data</h3>
          <p className="mt-2 max-w-[48ch] text-sm leading-relaxed text-muted">
            Outside facts come from public sources you can check yourself, never from a guess. Each one gets only
            what it needs.
          </p>
          <ul ref={sourcesRef} data-play={sourcesIn} className="mt-5 grid grid-cols-2 gap-2.5">
            {SOURCES.map((source, index) => (
              <li
                key={source.name}
                className="bt-anim bt-pop rounded-md border border-line bg-surface px-3.5 py-3 transition-colors hover:border-iris/40"
                style={v(index * 90)}
              >
                <span className="block font-display text-[15px] font-bold text-ink">{source.name}</span>
                <span className="block text-xs text-muted">{source.what}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* =============== 6. Closing call to action =============== */}
      <div className="relative mt-20 overflow-hidden rounded-xl bg-ink px-8 py-12 text-paper sm:px-12">
        {/* Decoration: a faint real photo, darkened so the text stays readable. */}
        <DemoPhoto
          name="alps"
          sizes="(min-width: 1200px) 1152px, 100vw"
          className="pointer-events-none absolute inset-0 !h-full w-full object-cover opacity-[0.16] grayscale"
        />
        <div aria-hidden className="pointer-events-none absolute inset-0 bg-gradient-to-r from-ink via-ink/85 to-ink/40" />

        {/* Decoration: a big faint iris ring on the right, turning slowly. */}
        <svg
          aria-hidden
          className="ab-spin pointer-events-none absolute -right-16 -top-16 size-80 text-paper opacity-[0.1]"
          viewBox="0 0 100 100"
          fill="none"
          stroke="currentColor"
        >
          <circle cx="50" cy="50" r="46" strokeWidth="2" strokeDasharray="6 5" />
          <circle cx="50" cy="50" r="28" strokeWidth="10" strokeDasharray="30 6" />
          <circle cx="50" cy="50" r="9" fill="currentColor" />
        </svg>

        <div className="relative flex flex-col gap-8 md:flex-row md:items-center md:justify-between">
          <div>
            <p className="font-display text-3xl font-extrabold tracking-[-0.03em] sm:text-4xl">
              Have a photo you&rsquo;re not sure about?
            </p>
            <p className="mt-3 text-paper/70">Drop it on NetraAI and see what it is hiding. No sign-up needed.</p>
          </div>
          <button
            type="button"
            onClick={startAnalysis}
            className="inline-flex shrink-0 items-center gap-2.5 self-start rounded-md bg-tag px-6 py-3.5 font-display text-[15px] font-bold text-tag-ink shadow-[0_10px_30px_-10px_rgb(255_159_28/0.7)] transition-[background-color,transform] hover:-translate-y-0.5 hover:bg-tag/90 md:self-auto"
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="M12 16V4M7 9l5-5 5 5M5 20h14" />
            </svg>
            Choose an image
          </button>
        </div>
      </div>
    </section>
  );
}
