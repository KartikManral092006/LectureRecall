"use client";

import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useLayoutEffect, useRef } from "react";
import styles from "./Landing.module.css";
import usePrefersReducedMotion from "./usePrefersReducedMotion.js";

const QUESTION = "semaphore kya hai";

const CITATIONS = [
  { number: 1, time: "14:32", lecture: "Lecture 12: Process synchronisation" },
  { number: 2, time: "16:05", lecture: "Lecture 12: Process synchronisation" },
];

function playDemo(card) {
  const typed = card.querySelector("[data-typed]");
  const letters = { count: 0 };
  const timeline = gsap.timeline({
    scrollTrigger: { trigger: card, start: "top 70%", once: true },
  });
  timeline
    .set(typed, { textContent: "" })
    .set("[data-reveal]", { autoAlpha: 0, y: 12 })
    .to(letters, {
      count: QUESTION.length,
      duration: QUESTION.length * 0.06,
      ease: "none",
      onUpdate: () => {
        typed.textContent = QUESTION.slice(0, Math.round(letters.count));
      },
    })
    .to(
      "[data-reveal]",
      { autoAlpha: 1, y: 0, duration: 0.5, ease: "power2.out", stagger: 0.12 },
      "+=0.25",
    );
}

function CitationChip({ number }) {
  return (
    <span className={styles.demoChip} aria-label={`source ${number}`}>
      {number}
    </span>
  );
}

export default function AnswerDemo() {
  const cardRef = useRef(null);
  const reducedMotion = usePrefersReducedMotion();

  useLayoutEffect(() => {
    if (reducedMotion) {
      return undefined;
    }
    gsap.registerPlugin(ScrollTrigger);
    const context = gsap.context(() => playDemo(cardRef.current), cardRef);
    return () => context.revert();
  }, [reducedMotion]);

  return (
    <section className={styles.demo} aria-labelledby="demo-heading">
      <h2 id="demo-heading" className={styles.sectionTitle}>
        Answers you can check
      </h2>
      <p className={styles.sectionText}>
        Every sentence names the lecture moment it came from, so you can hear it said in class.
      </p>
      <figure ref={cardRef} className={styles.demoCard}>
        <p className={styles.demoQuestion}>
          <span className={styles.visuallyHidden}>Question: {QUESTION}</span>
          <span aria-hidden="true" data-typed>
            {QUESTION}
          </span>
          <span className={styles.caret} aria-hidden="true" />
        </p>
        <p className={styles.demoAnswer} data-reveal>
          A semaphore is a counter that processes wait on and signal <CitationChip number={1} />.
          When it reaches zero, the next process waits until another one signals{" "}
          <CitationChip number={2} />.
        </p>
        <ol className={styles.demoSources} data-reveal>
          {CITATIONS.map((citation) => (
            <li key={citation.number} className={styles.demoSource}>
              <span className={styles.marginTime}>{citation.time}</span>
              <span>
                <CitationChip number={citation.number} /> {citation.lecture}
              </span>
            </li>
          ))}
        </ol>
        <figcaption className={styles.demoCaption}>
          An example answer. In the app, each source opens the lecture video at that minute.
        </figcaption>
      </figure>
    </section>
  );
}
