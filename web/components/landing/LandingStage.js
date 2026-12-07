"use client";

import { useRef } from "react";
import HeadlineReveal from "./HeadlineReveal.js";
import styles from "./Landing.module.css";
import MagneticLink from "./MagneticLink.js";
import QuestionMarquee from "./QuestionMarquee.js";
import ScrollStory from "./ScrollStory.js";
import usePrefersReducedMotion from "./usePrefersReducedMotion.js";
import useSmoothScroll from "./useSmoothScroll.js";
import WaveformCanvas from "./WaveformCanvas.js";

export default function LandingStage({ actionHref, actionLabel }) {
  const progressRef = useRef(0);
  const reducedMotion = usePrefersReducedMotion();
  useSmoothScroll(!reducedMotion);

  return (
    <div className={styles.stage}>
      <WaveformCanvas progressRef={progressRef} reducedMotion={reducedMotion} />
      <section className={styles.hero} aria-labelledby="hero-heading">
        <HeadlineReveal
          id="hero-heading"
          text="Find the moment your teacher explained it."
          className={styles.headline}
        />
        <p className={styles.lede}>
          Search your course&apos;s recorded lectures in English, Hindi or Hinglish. Every answer
          points to the lecture and minute it came from, and plays the video from there.
        </p>
        <div className={styles.actions}>
          <MagneticLink href={actionHref} className={styles.primaryAction}>
            {actionLabel}
          </MagneticLink>
          <a href="#how-it-works" className={styles.quietAction}>
            How it works
          </a>
        </div>
      </section>
      <QuestionMarquee />
      <ScrollStory progressRef={progressRef} />
    </div>
  );
}
