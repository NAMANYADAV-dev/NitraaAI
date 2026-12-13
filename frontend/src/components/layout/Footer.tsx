/**
 * Footer.tsx  -  the bar at the bottom of every page.
 *
 * WHAT IT DOES:
 *   Top row:    the logo with one line about NetraAI, and the same three
 *               links as the navbar (Home, How it works, About).
 *   Bottom row: the copyright with the current year and the credit for the
 *               home page's example photos (Unsplash), and the privacy line.
 *
 *   No state and no browser actions, so it stays a server component
 *   (no "use client").
 *
 * THE YEAR (why getCurrentYear looks special):
 *   This project uses Next.js "Cache Components", which pre-builds pages.
 *   Reading `new Date()` directly while pre-building is an error, because the
 *   value changes over time. Marking the read with 'use cache' + cacheLife
 *   ('max') tells Next.js "this value is stable, cache it": the year only
 *   changes once a year. (This is the pattern from the Next.js docs.)
 *
 * KEEP IT TRUE:
 *   The privacy line must match how the backend really works (the full
 *   promise is app/privacy/page.tsx).
 */

import { cacheLife } from "next/cache";
import Link from "next/link";

import Logo from "@/components/layout/Logo";

async function getCurrentYear() {
  "use cache";
  cacheLife("max");
  return new Date().getFullYear();
}

// "/#..." so the links also work from other pages, such as /privacy.
const LINKS = [
  { href: "/#home", label: "Home" },
  { href: "/#how-it-works", label: "How it works" },
  { href: "/#about", label: "About" },
  { href: "/privacy", label: "Privacy" },
];

export default async function Footer() {
  const year = await getCurrentYear();

  return (
    <footer className="mt-auto border-t border-line bg-surface">
      <div className="mx-auto w-full max-w-6xl px-6 py-10">
        {/* ---------- top row ---------- */}
        <div className="flex flex-col gap-8 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <Link href="/#home" aria-label="NetraAI home">
              <Logo />
            </Link>
            <p className="mt-4 max-w-[34ch] text-sm leading-relaxed text-muted">
              Image forensics and security intelligence. A second pair of eyes for every photo.
            </p>
          </div>

          <nav aria-label="Footer">
            <ul className="flex flex-wrap gap-x-6 gap-y-2">
              {LINKS.map((link) => (
                <li key={link.href}>
                  <Link
                    href={link.href}
                    className="font-display text-[15px] font-semibold text-muted transition-colors hover:text-iris"
                  >
                    {link.label}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        </div>

        {/* ---------- bottom row ---------- */}
        <div className="mt-10 flex flex-col gap-2 border-t border-line pt-6 text-sm text-muted sm:flex-row sm:justify-between">
          <p>
            &copy; {year} NetraAI &middot; Example photos from{" "}
            <a
              href="https://unsplash.com"
              target="_blank"
              rel="noopener noreferrer"
              className="font-medium text-iris underline-offset-2 hover:underline"
            >
              Unsplash
            </a>
          </p>
          <p>
            Images are analysed in memory and never saved.{" "}
            <Link href="/privacy" className="font-medium text-iris underline-offset-2 hover:underline">
              How we handle your data
            </Link>
          </p>
        </div>
      </div>
    </footer>
  );
}
