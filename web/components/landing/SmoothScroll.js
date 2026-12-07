"use client";

import usePrefersReducedMotion from "./usePrefersReducedMotion.js";
import useSmoothScroll from "./useSmoothScroll.js";

export default function SmoothScroll() {
  const reducedMotion = usePrefersReducedMotion();
  useSmoothScroll(!reducedMotion);
  return null;
}
