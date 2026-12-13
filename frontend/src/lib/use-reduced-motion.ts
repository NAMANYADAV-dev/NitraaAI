"use client";
/**
 * use-reduced-motion.ts  -  true when the visitor's system asks for less motion.
 *
 * Windows ("Show animations" off), macOS ("Reduce motion") and phones have
 * this setting. When it is on, NetraAI shows every animation's END state
 * right away instead of playing it. The hook also follows changes to the
 * setting while the page is open.
 */

import { useEffect, useState } from "react";

export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return reduced;
}
