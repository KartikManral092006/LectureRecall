"use client";

import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useLayoutEffect, useRef } from "react";
import styles from "./Pipeline.module.css";
import {
  AnswerIcon,
  AudioIcon,
  MomentsIcon,
  SearchIcon,
  TranscriptIcon,
  VideoIcon,
} from "./PipelineIcons.js";

const MOTION = "(prefers-reduced-motion: no-preference)";

const STAGES = [
  {
    Icon: VideoIcon,
    title: "Lecture video",
    text: "The teacher's recording is added to the course.",
  },
  {
    Icon: AudioIcon,
    title: "Audio",
    text: "The sound track is taken out of the video.",
  },
  {
    Icon: TranscriptIcon,
    title: "Transcript",
    text: "Whisper writes down every word, with the second it was said.",
  },
  {
    Icon: MomentsIcon,
    title: "Moments",
    text: "The transcript is cut into 45-second passages that overlap by 5 seconds.",
  },
  {
    Icon: SearchIcon,
    title: "Search",
    text: "Keyword and meaning search run together, then a reranker orders the best moments.",
  },
  {
    Icon: AnswerIcon,
    title: "Cited answer",
    text: "A language model answers from those moments only, and cites each one.",
  },
];

function drawPipeline(list) {
  const stages = list.querySelectorAll("[data-pipeline-stage]");
  const timeline = gsap.timeline({
    scrollTrigger: { trigger: list, start: "top 75%", end: "bottom 55%", scrub: 0.5 },
  });
  stages.forEach((stage, index) => {
    timeline.from(stage, { "--lit": 0, duration: 0.5 });
    const connector = stage.querySelector("[data-pipeline-connector]");
    if (connector && index < stages.length - 1) {
      timeline.from(connector, { "--draw": 0, duration: 0.6, ease: "none" });
    }
  });
}

export default function Pipeline() {
  const listRef = useRef(null);

  useLayoutEffect(() => {
    gsap.registerPlugin(ScrollTrigger);
    const media = gsap.matchMedia();
    media.add(MOTION, () => drawPipeline(listRef.current));
    return () => media.revert();
  }, []);

  return (
    <section id="how-it-works" className={styles.pipeline} aria-labelledby="pipeline-heading">
      <h2 id="pipeline-heading" className={styles.title}>
        How a lecture becomes searchable
      </h2>
      <p className={styles.intro}>
        These steps run once for each recording, before any student asks a question about it.
      </p>
      <ol ref={listRef} className={styles.stages}>
        {STAGES.map(({ Icon, title, text }, index) => (
          <li key={title} className={styles.stage} data-pipeline-stage>
            <span className={styles.iconBox}>
              <Icon />
            </span>
            {index < STAGES.length - 1 && (
              <span className={styles.connector} data-pipeline-connector aria-hidden="true" />
            )}
            <h3 className={styles.stageTitle}>{title}</h3>
            <p className={styles.stageText}>{text}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}
