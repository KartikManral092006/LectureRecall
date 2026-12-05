export function formatDuration(totalSeconds) {
  const wholeSeconds = Math.floor(totalSeconds);
  const hours = Math.floor(wholeSeconds / 3600);
  const minutes = Math.floor((wholeSeconds % 3600) / 60);
  const paddedSeconds = String(wholeSeconds % 60).padStart(2, "0");
  if (hours === 0) {
    return `${minutes}:${paddedSeconds}`;
  }
  return `${hours}:${String(minutes).padStart(2, "0")}:${paddedSeconds}`;
}
