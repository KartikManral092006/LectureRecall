"use client";

import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { useEffect } from "react";

export default function useSmoothScroll(enabled) {
  useEffect(() => {
    if (!enabled) {
      return undefined;
    }
    gsap.registerPlugin(ScrollTrigger);
    const lenis = new Lenis({ duration: 1.1, anchors: true });
    lenis.on("scroll", ScrollTrigger.update);
    function advance(timeInSeconds) {
      lenis.raf(timeInSeconds * 1000);
    }
    gsap.ticker.add(advance);
    gsap.ticker.lagSmoothing(0);
    return () => {
      gsap.ticker.remove(advance);
      gsap.ticker.lagSmoothing(500, 33);
      lenis.destroy();
    };
  }, [enabled]);
}
