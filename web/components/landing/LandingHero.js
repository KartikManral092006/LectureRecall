"use client";

import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useLayoutEffect, useRef } from "react";
import { FINAL_PROGRESS, stageForProgress } from "@/lib/timeline-bars.js";
import HeadlineReveal from "./HeadlineReveal.js";
import styles from "./Hero.module.css";
import HeroScene from "./HeroScene.js";
import MagneticLink from "./MagneticLink.js";
import usePrefersReducedMotion from "./usePrefersReducedMotion.js";

const STAGES = ["A recorded lecture", "Cut into searchable moments", "Your answer, at the minute"];

const MOTION = "(prefers-reduced-motion: no-preference)";

function headerHeight() {
  return document.querySelector("header")?.offsetHeight ?? 0;
}

function pinWhileScrolling(hero, progressRef) {
  ScrollTrigger.create({
    trigger: hero,
    start: () => `top ${headerHeight()}px`,
    end: "+=110%",
    pin: true,
    scrub: 0.5,
    onUpdate: (trigger) => {
      progressRef.current = trigger.progress * FINAL_PROGRESS;
      hero.dataset.stage = String(stageForProgress(progressRef.current));
    },
  });
}

export default function LandingHero({ actionHref, actionLabel }) {
  const heroRef = useRef(null);
  const progressRef = useRef(0);
  const reducedMotion = usePrefersReducedMotion();

  useLayoutEffect(() => {
    const hero = heroRef.current;
    gsap.registerPlugin(ScrollTrigger);
    const media = gsap.matchMedia();
    media.add(MOTION, () => {
      hero.dataset.stage = "0";
      pinWhileScrolling(hero, progressRef);
      return () => {
        progressRef.current = 0;
        hero.dataset.stage = "2";
      };
    });
    return () => media.revert();
  }, []);

  return (
    <section ref={heroRef} className={styles.hero} aria-labelledby="hero-heading" data-stage="2">
      <div className={styles.copy}>
        <HeadlineReveal
          id="hero-heading"
          text="Find the moment your teacher explained it."
          className={styles.headline}
        />
        <p className={styles.lede}>
          Search your course&apos;s recorded lectures in English, Hindi or Hinglish. Every answer
          cites the lecture and minute it came from, and plays the video from there.
        </p>
        <div className={styles.actions}>
          <MagneticLink href={actionHref} className={styles.primaryAction}>
            {actionLabel}
          </MagneticLink>
          <a href="#how-it-works" className={styles.quietAction}>
            How it works
          </a>
        </div>
      </div>
      <div className={styles.visual}>
        <HeroScene progressRef={progressRef} reducedMotion={reducedMotion} />
        <ol className={styles.stages} aria-label="What the picture shows">
          {STAGES.map((stage, index) => (
            <li key={stage} className={styles.stage} data-stage-index={index}>
              {stage}
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
