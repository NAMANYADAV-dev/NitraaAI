/**
 * SamplePhoto.tsx  -  the little landscape "holiday photo" used in demos.
 *
 * WHAT IT DOES:
 *   Draws one simple landscape (sky, sun, hills) as SVG, so no image file is
 *   needed. The hero's sample print and the "How it works" walkthrough both
 *   use it, so visitors follow the SAME photo through every step.
 *
 *   `ring` adds the dashed saffron circle around the "edited" spot.
 *   `gradientId` must be unique per copy on the page (SVG ids are global).
 */

interface SamplePhotoProps {
  gradientId: string;
  ring?: boolean;
  className?: string;
}

export default function SamplePhoto({ gradientId, ring = false, className = "" }: SamplePhotoProps) {
  return (
    <svg viewBox="0 0 220 140" className={`block ${className}`} aria-hidden>
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#9fc9c6" />
          <stop offset="1" stopColor="#e3f3f2" />
        </linearGradient>
      </defs>
      <rect width="220" height="140" fill={`url(#${gradientId})`} />
      <circle cx="168" cy="38" r="14" fill="#ffd9a3" />
      <path d="M0 96 L42 62 L74 84 L112 50 L152 82 L186 64 L220 86 V140 H0 Z" fill="#4d6b7e" />
      <path d="M0 112 L52 92 L98 108 L150 90 L220 110 V140 H0 Z" fill="#0e1630" />
      {ring && (
        <circle cx="112" cy="58" r="17" fill="none" stroke="#ff9f1c" strokeWidth="2" strokeDasharray="4 3" />
      )}
    </svg>
  );
}
