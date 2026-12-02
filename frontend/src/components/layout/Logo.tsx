/**
 * Logo.tsx  -  the NetraAI "Shirorekha" wordmark.
 *
 * WHAT IT DOES:
 *   Draws the logo purely with text and CSS (no image file):
 *     - "netra" in lowercase, hanging from one thick top bar, like the
 *       shirorekha (headline bar) of Devanagari script
 *     - a teal dot (the iris) sitting on the left end of the bar
 *     - a small teal "AI" raised at the end
 *   Being text, it stays sharp at any size and loads instantly.
 *
 *   `aria-label` gives screen readers the plain name "NetraAI", because the
 *   visible pieces would otherwise be read as "netra AI".
 */

export default function Logo({ className = "" }: { className?: string }) {
  return (
    <span aria-label="NetraAI" role="img" className={`inline-flex items-start pl-3 pt-2 ${className}`}>
      {/* The bar is the top border; leading-[.74] pulls the letters up so
          they touch it. The ::before dot is the iris on the bar's left end. */}
      <span
        aria-hidden
        className={[
          "relative inline-block border-t-[5px] border-ink px-1",
          "font-display text-[1.6rem] font-extrabold lowercase leading-[.74] tracking-tight sm:text-[2rem]",
          "before:absolute before:-left-3.5 before:-top-[12px] before:size-[18px] before:rounded-full",
          "before:bg-iris before:ring-[3px] before:ring-paper before:content-['']",
        ].join(" ")}
      >
        netra
      </span>
      <span aria-hidden className="ml-1 mt-0.5 font-display text-sm font-bold leading-none text-iris">
        AI
      </span>
    </span>
  );
}
