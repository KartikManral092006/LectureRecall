"use client";

import { useEffect, useRef } from "react";
import { formatDuration } from "@/lib/time.js";
import { scrollTopToReveal } from "@/lib/transcript-sync.js";
import styles from "./TranscriptPanel.module.css";

function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function TranscriptLines({ segments, activeIndex, onSelectSegment, listRef }) {
  return (
    <ol ref={listRef} className={styles.list}>
      {segments.map((segment, position) => (
        <li key={segment.index}>
          <button
            type="button"
            className={styles.line}
            aria-current={position === activeIndex ? "time" : undefined}
            onClick={() => onSelectSegment(segment)}
          >
            <span className={styles.time}>{formatDuration(segment.startSeconds)}</span>
            <span>{segment.text}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}

function TranscriptMessage({ asrModel }) {
  const message = asrModel ? "No speech was found in this lecture." : "Transcript not ready yet";
  return <p className={styles.message}>{message}</p>;
}

export default function TranscriptPanel({ asrModel, segments, activeIndex, onSelectSegment }) {
  const listRef = useRef(null);

  useEffect(() => {
    const list = listRef.current;
    if (!list || activeIndex < 0) {
      return;
    }
    const line = list.children[activeIndex];
    const targetTop = scrollTopToReveal({
      lineTop: line.offsetTop,
      lineHeight: line.offsetHeight,
      visibleTop: list.scrollTop,
      visibleHeight: list.clientHeight,
    });
    if (targetTop !== null) {
      list.scrollTo({ top: targetTop, behavior: prefersReducedMotion() ? "auto" : "smooth" });
    }
  }, [activeIndex]);

  return (
    <div className={styles.area}>
      <section className={styles.panel} aria-labelledby="transcript-heading">
        <div className={styles.header}>
          <h2 id="transcript-heading" className={styles.heading}>
            Transcript
          </h2>
          {asrModel && <span className={styles.model}>{asrModel}</span>}
        </div>
        {segments.length > 0 ? (
          <TranscriptLines
            segments={segments}
            activeIndex={activeIndex}
            onSelectSegment={onSelectSegment}
            listRef={listRef}
          />
        ) : (
          <TranscriptMessage asrModel={asrModel} />
        )}
      </section>
    </div>
  );
}
