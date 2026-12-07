"use client";

import { gsap } from "gsap";
import { Fragment, useLayoutEffect, useRef } from "react";
import styles from "./Landing.module.css";
import usePrefersReducedMotion from "./usePrefersReducedMotion.js";

export default function HeadlineReveal({ id, text, className }) {
  const headingRef = useRef(null);
  const reducedMotion = usePrefersReducedMotion();
  const words = text.split(" ");

  useLayoutEffect(() => {
    if (reducedMotion) {
      return undefined;
    }
    const context = gsap.context(() => {
      gsap.from("[data-word]", {
        yPercent: 110,
        duration: 0.9,
        ease: "expo.out",
        stagger: 0.06,
        delay: 0.1,
      });
    }, headingRef);
    return () => context.revert();
  }, [reducedMotion]);

  return (
    <h1 ref={headingRef} id={id} className={className}>
      {words.map((word, index) => (
        <Fragment key={`${word}-${index}`}>
          <span className={styles.wordMask}>
            <span data-word className={styles.word}>
              {word}
            </span>
          </span>
          {index < words.length - 1 ? " " : ""}
        </Fragment>
      ))}
    </h1>
  );
}
