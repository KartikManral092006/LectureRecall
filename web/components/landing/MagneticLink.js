"use client";

import { gsap } from "gsap";
import Link from "next/link";
import { useEffect, useRef } from "react";
import usePrefersReducedMotion from "./usePrefersReducedMotion.js";

const PULL = 0.3;

export default function MagneticLink({ href, className, children }) {
  const linkRef = useRef(null);
  const reducedMotion = usePrefersReducedMotion();

  useEffect(() => {
    const link = linkRef.current;
    if (reducedMotion || !window.matchMedia("(pointer: fine)").matches) {
      return undefined;
    }
    const moveX = gsap.quickTo(link, "x", { duration: 0.4, ease: "power3.out" });
    const moveY = gsap.quickTo(link, "y", { duration: 0.4, ease: "power3.out" });
    function followPointer(event) {
      const box = link.getBoundingClientRect();
      moveX((event.clientX - (box.left + box.width / 2)) * PULL);
      moveY((event.clientY - (box.top + box.height / 2)) * PULL);
    }
    function returnToRest() {
      moveX(0);
      moveY(0);
    }
    link.addEventListener("pointermove", followPointer);
    link.addEventListener("pointerleave", returnToRest);
    return () => {
      link.removeEventListener("pointermove", followPointer);
      link.removeEventListener("pointerleave", returnToRest);
      gsap.set(link, { x: 0, y: 0 });
    };
  }, [reducedMotion]);

  return (
    <Link ref={linkRef} href={href} className={className}>
      {children}
    </Link>
  );
}
