"use client";

import { useRef, useState } from "react";
import { findActiveSegmentIndex } from "@/lib/transcript-sync.js";
import styles from "./LectureViewer.module.css";
import NotesPanel from "./NotesPanel.js";
import TranscriptPanel from "./TranscriptPanel.js";
import useStartAt, { playFrom } from "./useStartAt.js";

export default function LectureViewer({
  videoUrl,
  startSeconds,
  label,
  asrModel,
  segments,
  noteGroups,
}) {
  const videoRef = useRef(null);
  const [activeIndex, setActiveIndex] = useState(-1);

  useStartAt(videoRef, startSeconds);

  function updateActiveSegment() {
    setActiveIndex(findActiveSegmentIndex(segments, videoRef.current.currentTime));
  }

  function jumpToSegment(segment) {
    playFrom(videoRef.current, segment.startSeconds);
  }

  function jumpToNote(seconds) {
    videoRef.current.scrollIntoView({ block: "nearest" });
    playFrom(videoRef.current, seconds);
  }

  return (
    <div className={styles.viewer}>
      <div className={styles.main}>
        <video
          ref={videoRef}
          className={styles.video}
          src={videoUrl}
          controls
          preload="metadata"
          playsInline
          aria-label={label}
          onTimeUpdate={updateActiveSegment}
          onSeeked={updateActiveSegment}
        >
          Your browser cannot play this video.
        </video>
        <NotesPanel noteGroups={noteGroups} onSelectMoment={jumpToNote} />
      </div>
      <TranscriptPanel
        asrModel={asrModel}
        segments={segments}
        activeIndex={activeIndex}
        onSelectSegment={jumpToSegment}
      />
    </div>
  );
}
