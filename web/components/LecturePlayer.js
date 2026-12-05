"use client";

import { useEffect, useRef } from "react";
import styles from "./LecturePlayer.module.css";

function ignoreBlockedAutoplay() {}

export default function LecturePlayer({ videoUrl, startSeconds, label }) {
  const videoRef = useRef(null);

  useEffect(() => {
    const video = videoRef.current;
    if (startSeconds <= 0) {
      return undefined;
    }
    function jumpToStart() {
      video.currentTime = startSeconds;
      video.play().catch(ignoreBlockedAutoplay);
    }
    if (video.readyState >= HTMLMediaElement.HAVE_METADATA) {
      jumpToStart();
      return undefined;
    }
    video.addEventListener("loadedmetadata", jumpToStart, { once: true });
    return () => video.removeEventListener("loadedmetadata", jumpToStart);
  }, [startSeconds]);

  return (
    <video
      ref={videoRef}
      className={styles.video}
      src={videoUrl}
      controls
      preload="metadata"
      playsInline
      aria-label={label}
    >
      Your browser cannot play this video.
    </video>
  );
}
