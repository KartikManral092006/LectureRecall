"use client";

import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useLayoutEffect, useRef } from "react";
import ProductMockup from "./ProductMockup.js";
import { buildTourTimeline, restoreFinishedTour } from "./productTourTimeline.js";
import styles from "./Tour.module.css";

const WIDE = "(min-width: 64rem) and (prefers-reduced-motion: no-preference)";
const NARROW = "(max-width: 63.99rem) and (prefers-reduced-motion: no-preference)";

const STEPS = [
  {
    title: "Ask in your own words",
    text: "Type in English, Hindi or Hinglish, the way you would ask a friend after class.",
  },
  {
    title: "Read an answer you can check",
    text: "Every sentence cites the lecture moment it came from. If the lectures don't cover your question, it says so.",
  },
  {
    title: "Jump to the minute",
    text: "Open a citation and the lecture plays from that moment, with the transcript following along.",
  },
];

function scrollTriggerFor(root, isWide) {
  if (isWide) {
    return { trigger: root, start: "top top", end: "+=240%", pin: true, scrub: 0.6 };
  }
  return { trigger: root, start: "top 55%", toggleActions: "play none none none" };
}

export default function ProductTour() {
  const rootRef = useRef(null);

  useLayoutEffect(() => {
    gsap.registerPlugin(ScrollTrigger);
    const media = gsap.matchMedia();
    media.add({ wide: WIDE, narrow: NARROW }, (context) => {
      const root = rootRef.current;
      root.dataset.animated = "true";
      const parts = buildTourTimeline(root, scrollTriggerFor(root, context.conditions.wide));
      return () => {
        restoreFinishedTour(parts);
        delete root.dataset.animated;
        delete root.dataset.tourStep;
      };
    });
    return () => media.revert();
  }, []);

  return (
    <section ref={rootRef} className={styles.tour} aria-labelledby="tour-heading">
      <div className={styles.copy}>
        <h2 id="tour-heading" className={styles.title}>
          An answer you can check, in three steps
        </h2>
        <ol className={styles.steps}>
          {STEPS.map((step, index) => (
            <li key={step.title} className={styles.step} data-step-index={index}>
              <span className={styles.stepNumber} aria-hidden="true">
                {index + 1}
              </span>
              <span>
                <span className={styles.stepTitle}>{step.title}</span>
                <span className={styles.stepText}>{step.text}</span>
              </span>
            </li>
          ))}
        </ol>
        <p className={styles.caption}>The lecture, question and answer shown are an example.</p>
      </div>
      <ProductMockup />
    </section>
  );
}
