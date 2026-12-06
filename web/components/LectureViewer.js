"use client";

import { useEffect, useRef, useState } from "react";
import { findActiveSegmentIndex } from "@/lib/transcript-sync.js";
import styles from "./LectureViewer.module.css";
import NotesPanel from "./NotesPanel.js";
import TranscriptPanel from "./TranscriptPanel.js";

function ignoreBlockedAutoplay() {}

function playFrom(video, seconds) {
  video.currentTime = seconds;
  video.play().catch(ignoreBlockedAutoplay);
}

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

  useEffect(() => {
    const video = videoRef.current;
    if (startSeconds <= 0) {
      return undefined;
    }
    function jumpToStart() {
      playFrom(video, startSeconds);
    }
    if (video.readyState >= HTMLMediaElement.HAVE_METADATA) {
      jumpToStart();
      return undefined;
    }
    video.addEventListener("loadedmetadata", jumpToStart, { once: true });
    return () => video.removeEventListener("loadedmetadata", jumpToStart);
  }, [startSeconds]);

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
