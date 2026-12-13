/**
 * CountUp.tsx  -  a number that counts up from 0 when its part of the page plays.
 *
 * Plain CSS (the .bt-count animation in globals.css): it waits paused until
 * an ancestor has data-play="true". Screen readers get the plain number,
 * because CSS-generated text is not read the same way everywhere.
 */

import type { CSSProperties } from "react";

/** CSS variables for an animated piece: its delay and any extra values. */
export function motionVars(delay: number, extra: Record<string, string | number> = {}): CSSProperties {
  return { "--d": `${delay}ms`, ...extra } as CSSProperties;
}

export default function CountUp({ to, delay = 0, className = "" }: { to: number; delay?: number; className?: string }) {
  return (
    <span className={className}>
      <span aria-hidden className="bt-anim bt-count tabular-nums" style={motionVars(delay, { "--to": to })} />
      <span className="sr-only">{to}</span>
    </span>
  );
}
