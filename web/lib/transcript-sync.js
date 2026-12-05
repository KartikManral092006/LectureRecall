export function findActiveSegmentIndex(segments, currentSeconds) {
  return segments.findLastIndex((segment) => segment.startSeconds <= currentSeconds);
}

export function scrollTopToReveal({ lineTop, lineHeight, visibleTop, visibleHeight }) {
  const lineBottom = lineTop + lineHeight;
  const isVisible = lineTop >= visibleTop && lineBottom <= visibleTop + visibleHeight;
  if (isVisible) {
    return null;
  }
  const spaceBelowLine = Math.max(0, visibleHeight - lineHeight);
  const spaceAboveLine = Math.min(visibleHeight / 3, spaceBelowLine);
  return Math.max(0, lineTop - spaceAboveLine);
}
