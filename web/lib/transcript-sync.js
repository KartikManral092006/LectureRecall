export function findActiveSegmentIndex(segments, currentSeconds) {
  return segments.findLastIndex((segment) => segment.startSeconds <= currentSeconds);
}

export function scrollTopToReveal({ lineTop, lineHeight, visibleTop, visibleHeight }) {
  const lineBottom = lineTop + lineHeight;
  const isVisible = lineTop >= visibleTop && lineBottom <= visibleTop + visibleHeight;
  if (isVisible) {
    return null;
  }
  const roomBesideLine = Math.max(0, visibleHeight - lineHeight);
  const gapAboveLine = Math.min(visibleHeight / 3, roomBesideLine);
  return Math.max(0, lineTop - gapAboveLine);
}
