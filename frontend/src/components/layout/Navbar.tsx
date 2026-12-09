"use client";
/**
 * Navbar.tsx  -  the bar at the top of every page.
 *
 * WHAT IT DOES:
 *   Shows the NetraAI name on the left and three links on the right:
 *     Home          -> the image workbench at the top of the page
 *     How it works  -> the steps section
 *     About         -> the about section
 *   All three are sections of the home page, so the links jump (and glide,
 *   see globals.css) to them instead of loading new pages.
 *
 *   It stays stuck to the top while you scroll ("sticky"), and it highlights
 *   the link for the section you are currently looking at.
 *
 *   On other pages (e.g. /privacy) the links go back to those sections of
 *   the home page ("/#about"), and are always shown.
 *
 * WHY "use client":
 *   Knowing which section is on screen needs the browser (scroll position).
 *
 * LOGO:
 *   The "Shirorekha" wordmark (components/layout/Logo.tsx).
 */

import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import Logo from "@/components/layout/Logo";
import { useAnalysisStore } from "@/store/analysis-store";

const LINKS = [
  { id: "home", label: "Home" },
  { id: "how-it-works", label: "How it works" },
  { id: "about", label: "About" },
] as const;

type SectionId = (typeof LINKS)[number]["id"];

export default function Navbar() {
  const [active, setActive] = useState<SectionId>("home");
  // On the results screen (or while analysing) the home sections are gone,
  // so the links are replaced by one "New analysis" button.
  const pathname = usePathname();
  const onHomePage = pathname === "/";
  // Links are hidden only on the home page's results screen.
  const onHomeScreen = useAnalysisStore((s) => s.status === "idle") || !onHomePage;
  const reset = useAnalysisStore((s) => s.reset);
  // "#about" on the home page; "/#about" from another page.
  const sectionHref = (id: string) => (onHomePage ? `#${id}` : `/#${id}`);

  useEffect(() => {
    // On every scroll, work out which section the reader is in:
    // the LAST section whose top has passed 40% of the screen height.
    const update = () => {
      // The last section is short, so it may never reach that line.
      // At the very bottom of the page, it is the active one.
      const atBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
      if (atBottom) {
        setActive(LINKS[LINKS.length - 1].id);
        return;
      }
      let current: SectionId = LINKS[0].id;
      for (const { id } of LINKS) {
        const section = document.getElementById(id);
        if (section && section.getBoundingClientRect().top <= window.innerHeight * 0.4) current = id;
      }
      setActive(current);
    };

    update(); // right away, in case the page opened half-way down (e.g. /#about)
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);

    // Stop listening when the navbar unmounts.
    return () => {
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);

  return (
    <header className="sticky top-0 z-20 border-b border-line bg-paper/85 backdrop-blur">
      <nav aria-label="Main" className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between gap-3 px-5 sm:px-6">
        {/* The logo always goes home; on the results screen that also means
            clearing the current analysis. */}
        <a href={sectionHref("home")} aria-label="NetraAI home" onClick={() => !onHomeScreen && reset()}>
          <Logo />
        </a>

        {!onHomeScreen ? (
          <button
            type="button"
            onClick={reset}
            className="inline-flex items-center gap-2 rounded-md border border-line px-4 py-2 font-display text-[15px] font-semibold text-ink transition-colors hover:border-iris hover:text-iris"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden>
              <path d="M12 5v14M5 12h14" />
            </svg>
            New analysis
          </button>
        ) : (
        /* Each link: a small number (01, 02, 03 = the order of the sections
            down the page) and the label in the display font.
            The active link turns ink-dark with a teal number and a teal bar
            sitting on the navbar's bottom edge.
            On phones the numbers are hidden so all three links fit. */
        <ul className="flex h-full items-stretch gap-1 sm:gap-6">
          {LINKS.map(({ id, label }, index) => {
            const isActive = onHomePage && active === id;
            return (
              <li key={id} className="flex">
                <a
                  href={sectionHref(id)}
                  // aria-current tells screen readers which link is the current one.
                  aria-current={isActive ? "location" : undefined}
                  className={[
                    "group relative flex items-center gap-1.5 whitespace-nowrap px-2 transition-colors sm:px-0",
                    isActive ? "text-ink" : "text-muted hover:text-ink",
                  ].join(" ")}
                >
                  <span
                    aria-hidden
                    className={[
                      "hidden font-display text-[11px] font-bold tabular-nums sm:inline",
                      isActive ? "text-iris" : "text-muted/70 group-hover:text-iris",
                    ].join(" ")}
                  >
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <span className="font-display text-sm font-semibold tracking-[-0.01em] sm:text-[15px]">{label}</span>

                  {/* The teal bar under the active link, on the navbar's bottom border. */}
                  <span
                    aria-hidden
                    className={[
                      "absolute inset-x-0 -bottom-px h-0.5 rounded-full bg-iris transition-opacity",
                      isActive ? "opacity-100" : "opacity-0",
                    ].join(" ")}
                  />
                </a>
              </li>
            );
          })}
        </ul>
        )}
      </nav>
    </header>
  );
}
