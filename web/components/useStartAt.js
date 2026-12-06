"use client";

import { useEffect } from "react";

function ignoreBlockedAutoplay() {}

export function playFrom(video, seconds) {
  video.currentTime = seconds;
  video.play().catch(ignoreBlockedAutoplay);
}

export default function useStartAt(videoRef, startSeconds) {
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
  }, [videoRef, startSeconds]);
}
