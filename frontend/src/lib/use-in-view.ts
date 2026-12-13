"use client";
/**
 * use-in-view.ts  -  true once an element has scrolled into view.
 *
 * Used to start an animation the first time its part of the page is seen
 * (and never again: it stops watching after that).
 *
 *   const [ref, inView] = useInView<HTMLDivElement>();
 *   <div ref={ref} data-play={inView}>
 */

import { useEffect, useRef, useState } from "react";

export function useInView<T extends Element>(threshold = 0.2) {
  const ref = useRef<T>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setInView(true);
          observer.disconnect();
        }
      },
      { threshold },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [threshold]);
  return [ref, inView] as const;
}
