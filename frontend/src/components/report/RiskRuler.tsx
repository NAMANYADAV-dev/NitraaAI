/**
 * RiskRuler.tsx  -  the risk score drawn as a ruler.
 *
 * WHAT IT DOES:
 *   Shows the 0-100 risk score as a thin bar with tick marks underneath, the
 *   same ruler language as the light table. The bar colour follows the score:
 *   green (low), amber (medium), red (high). The number is always printed
 *   too, so the meaning never depends on colour alone.
 *
 *   `role="meter"` tells screen readers "this is a value on a scale".
 */

interface RiskRulerProps {
  /** 0 = nothing suspicious ... 100 = very dangerous. */
  score: number;
}

function barColour(score: number): string {
  if (score < 25) return "bg-ok";
  if (score < 60) return "bg-warn";
  return "bg-bad";
}

export default function RiskRuler({ score }: RiskRulerProps) {
  // Keep the drawing inside the bar even if a bad value ever arrives.
  const clamped = Math.min(100, Math.max(0, score));

  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between text-sm">
        <span className="text-muted">Risk score</span>
        <span className="font-semibold">
          {clamped} <span className="font-normal text-muted">out of 100</span>
        </span>
      </div>

      <div
        role="meter"
        aria-label="Risk score"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={clamped}
        className="relative h-1.5 rounded-full bg-line"
      >
        <div className={`h-full rounded-full ${barColour(clamped)}`} style={{ width: `${clamped}%` }} />
      </div>

      {/* Tick marks: one every 10 points. */}
      <div
        aria-hidden
        className="mt-1.5 h-2 text-muted opacity-70"
        style={{
          backgroundImage: "repeating-linear-gradient(90deg, currentColor 0 1px, transparent 1px 10%)",
          backgroundSize: "calc(100% + 1px) 100%",
        }}
      />
    </div>
  );
}
