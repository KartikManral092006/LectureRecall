"use client";

import { useSyncExternalStore } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";

function subscribe(onChange) {
  const media = window.matchMedia(QUERY);
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}

function readPreference() {
  return window.matchMedia(QUERY).matches;
}

function assumeReducedOnServer() {
  return true;
}

export default function usePrefersReducedMotion() {
  return useSyncExternalStore(subscribe, readPreference, assumeReducedOnServer);
}
