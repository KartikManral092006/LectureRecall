export const SHAPE_WIDTH = 8;
export const TRANSCRIPT_LINE_HEIGHTS = [0.9, 0.45, 0, -0.45, -0.9];
export const TIMELINE_TICK_COUNT = 9;
export const TICK_HEIGHT = 0.4;
export const CITED_TICK_INDEX = 6;

const HALF_WIDTH = SHAPE_WIDTH / 2;
const WAVE_COLUMNS = 140;
const WAVE_HEIGHT = 1.4;
const SHARE_OF_POINTS_ON_TICKS = 0.3;

export function seededRandom(seed) {
  let state = seed >>> 0;
  return function nextRandom() {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

export function waveEnvelope(x) {
  return 0.3 + 0.7 * Math.abs(Math.sin(x * 2.1) * Math.cos(x * 0.7 + 0.4));
}

export function timelineTickPositions() {
  const spacing = SHAPE_WIDTH / (TIMELINE_TICK_COUNT - 1);
  return Array.from({ length: TIMELINE_TICK_COUNT }, (_, index) => -HALF_WIDTH + index * spacing);
}

export function transcriptWords(lineIndex) {
  const nextRandom = seededRandom(97 + lineIndex * 31);
  const lineEnd = lineIndex === TRANSCRIPT_LINE_HEIGHTS.length - 1 ? HALF_WIDTH * 0.2 : HALF_WIDTH;
  const words = [];
  let start = -HALF_WIDTH;
  while (start < lineEnd) {
    const end = Math.min(start + 0.25 + nextRandom() * 0.75, lineEnd);
    words.push({ start, end });
    start = end + 0.12;
  }
  return words;
}

function wavePoint(nextRandom) {
  const column = Math.floor(nextRandom() * WAVE_COLUMNS);
  const x = -HALF_WIDTH + (column + 0.5) * (SHAPE_WIDTH / WAVE_COLUMNS);
  const y = (nextRandom() * 2 - 1) * waveEnvelope(x) * WAVE_HEIGHT;
  const z = (nextRandom() - 0.5) * 0.3;
  return [x, y, z];
}

function transcriptPoint(nextRandom, wordsByLine) {
  const lineIndex = Math.floor(nextRandom() * TRANSCRIPT_LINE_HEIGHTS.length);
  const words = wordsByLine[lineIndex];
  const word = words[Math.floor(nextRandom() * words.length)];
  const x = word.start + nextRandom() * (word.end - word.start);
  const y = TRANSCRIPT_LINE_HEIGHTS[lineIndex] + (nextRandom() - 0.5) * 0.05;
  return [x, y, 0];
}

function timelinePoint(nextRandom, ticks) {
  if (nextRandom() < SHARE_OF_POINTS_ON_TICKS) {
    const tick = ticks[Math.floor(nextRandom() * ticks.length)];
    return [tick, nextRandom() * TICK_HEIGHT, 0];
  }
  const x = -HALF_WIDTH + nextRandom() * SHAPE_WIDTH;
  return [x, (nextRandom() - 0.5) * 0.015, 0];
}

export function buildPointShapes(count, seed = 1) {
  const nextRandom = seededRandom(seed);
  const wordsByLine = TRANSCRIPT_LINE_HEIGHTS.map((_, lineIndex) => transcriptWords(lineIndex));
  const ticks = timelineTickPositions();
  const shapes = {
    count,
    wave: new Float32Array(count * 3),
    transcript: new Float32Array(count * 3),
    timeline: new Float32Array(count * 3),
    seeds: new Float32Array(count),
  };
  for (let index = 0; index < count; index += 1) {
    shapes.wave.set(wavePoint(nextRandom), index * 3);
    shapes.transcript.set(transcriptPoint(nextRandom, wordsByLine), index * 3);
    shapes.timeline.set(timelinePoint(nextRandom, ticks), index * 3);
    shapes.seeds[index] = nextRandom();
  }
  return shapes;
}

export function pointCountForWidth(viewportWidth) {
  return viewportWidth < 640 ? 1200 : 2600;
}
