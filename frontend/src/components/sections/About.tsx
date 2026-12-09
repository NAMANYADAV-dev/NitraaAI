"use client";
/**
 * About.tsx  -  the "About" section (navbar link: 03 About).
 *
 * WHAT IT DOES:
 *   Four parts, top to bottom:
 *     1. The name: the Sanskrit word "नेत्र" (netra, "eye") set very large.
 *        Devanagari letters hang from a top bar (the shirorekha), which is
 *        exactly where the NetraAI logo comes from. Next to it, what NetraAI
 *        is, in two short paragraphs.
 *     2. Who it is for: three kinds of people and what each uses it for.
 *     3. What we promise: three honest principles.
 *     4. A closing call to action on a dark panel: "Choose an image".
 *
 * KEEP IT TRUE:
 *   The privacy promise says images are analysed in memory and not saved.
 *   That is how the backend works today. If that ever changes (for example
 *   saved case history in Phase 9), change this text in the same update.
 *
 * WHY "use client":
 *   The closing button opens the file picker (a browser action).
 */

import Link from "next/link";
import type { ReactNode } from "react";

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
    text: "Check a viral photo before you publish it.",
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
    text: "Find hidden files, fake metadata and edited evidence.",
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
    text: "Learn digital forensics on real images, step by step.",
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

/** A short list with an icon tile, a bold title and one line of text. */
function IconList({ items }: { items: typeof AUDIENCE }) {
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
        <div>
          <h2 className="font-display text-4xl font-extrabold tracking-[-0.03em] sm:text-5xl">About NetraAI</h2>

          {/* The Sanskrit word, big. lang="sa" tells browsers and screen
              readers it is Sanskrit. */}
          <p className="mt-14 flex items-end gap-5">
            <span lang="sa" className="text-[6.5rem] font-bold leading-[0.9] text-ink sm:text-[8rem]">
              नेत्र
            </span>
            <span className="pb-3 text-sm leading-snug text-muted">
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
            Photos travel fast and are easy to fake. Editing apps, AI generators and hidden payloads make it hard to
            trust what you see. NetraAI looks underneath the picture, at its pixels, its bytes and its metadata, and
            shows you what it found, marked on the image itself.
          </p>
        </div>
      </div>

      {/* =============== 2 + 3. Who it is for / What we promise =============== */}
      <div className="mt-16 grid gap-12 md:grid-cols-2 lg:gap-16">
        <div>
          <h3 className="mb-5 font-display text-xl font-bold tracking-[-0.01em]">Who it is for</h3>
          <IconList items={AUDIENCE} />
        </div>
        <div>
          <h3 className="mb-5 font-display text-xl font-bold tracking-[-0.01em]">What we promise</h3>
          <IconList items={PROMISES} />
          <Link href="/privacy" className="mt-6 inline-block font-display text-[15px] font-semibold text-iris hover:underline">
            Read exactly what happens to your photo &rarr;
          </Link>
        </div>
      </div>

      {/* =============== 4. Closing call to action =============== */}
      <div className="relative mt-20 overflow-hidden rounded-xl bg-ink px-8 py-12 text-paper sm:px-12">
        {/* Decoration: a big faint iris ring on the right. */}
        <svg
          aria-hidden
          className="pointer-events-none absolute -right-16 -top-16 size-80 text-paper opacity-[0.07]"
          viewBox="0 0 100 100"
          fill="none"
          stroke="currentColor"
        >
          <circle cx="50" cy="50" r="46" strokeWidth="2" />
          <circle cx="50" cy="50" r="28" strokeWidth="10" />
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
            className="inline-flex shrink-0 items-center gap-2.5 self-start rounded-md bg-tag px-6 py-3.5 font-display text-[15px] font-bold text-tag-ink transition-colors hover:bg-tag/90 md:self-auto"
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
