"use client";

import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useLayoutEffect, useRef } from "react";
import styles from "./Landing.module.css";
import usePrefersReducedMotion from "./usePrefersReducedMotion.js";

const SHAPE_STAGES = 3;

const STEPS = [
  {
    title: "Your teacher's lecture is recorded.",
    text: "Nothing changes in class. The recording is added to the course after the lecture.",
  },
  {
    title: "Speech becomes text.",
    text: "An open speech model transcribes English, Hindi and the mix in between, and spells Hindi words the way students type them.",
  },
  {
    title: "The text becomes searchable moments.",
    text: "The transcript is cut into short passages, each tied to the second it starts in the video.",
  },
  {
    title: "Your question lands on a moment.",
    text: "Search by keyword or by meaning. Answers quote only these lectures and cite every claim, like Lecture 12, 14:32.",
  },
];

function followScroll(story, progressRef, activeClassName) {
  ScrollTrigger.create({
    trigger: story,
    start: "top 75%",
    end: "bottom bottom",
    scrub: 0.6,
    onUpdate: (trigger) => {
      progressRef.current = trigger.progress * SHAPE_STAGES;
    },
  });
  for (const step of story.querySelectorAll("[data-step]")) {
    ScrollTrigger.create({
      trigger: step,
      start: "top 65%",
      end: "bottom 35%",
      toggleClass: { targets: step, className: activeClassName },
    });
  }
}

export default function ScrollStory({ progressRef }) {
  const storyRef = useRef(null);
  const reducedMotion = usePrefersReducedMotion();

  useLayoutEffect(() => {
    const story = storyRef.current;
    if (reducedMotion) {
      return undefined;
    }
    gsap.registerPlugin(ScrollTrigger);
    story.dataset.animated = "true";
    const context = gsap.context(() => followScroll(story, progressRef, styles.activeStep), story);
    return () => {
      context.revert();
      delete story.dataset.animated;
    };
  }, [progressRef, reducedMotion]);

  return (
    <section id="how-it-works" className={styles.story} aria-labelledby="story-heading">
      <h2 id="story-heading" className={styles.sectionTitle}>
        From recording to the exact minute
      </h2>
      <ol ref={storyRef} className={styles.steps}>
        {STEPS.map((step, index) => (
          <li key={step.title} data-step className={styles.step}>
            <span className={styles.stepNumber} aria-hidden="true">
              {index + 1}
            </span>
            <h3 className={styles.stepTitle}>{step.title}</h3>
            <p className={styles.stepText}>{step.text}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}
