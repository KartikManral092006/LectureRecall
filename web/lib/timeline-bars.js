export const BAR_COUNT = 72;
export const BARS_PER_MOMENT = 8;
export const MOMENT_COUNT = BAR_COUNT / BARS_PER_MOMENT;
export const CITED_MOMENT = 6;
export const TIMELINE_WIDTH = 8;
export const FINAL_PROGRESS = 2;

const MOMENT_GAP = 0.24;
const CITED_HEIGHT = 1.15;
const QUIET_SHARE = 0.7;

export function seededRandom(seed) {
  let state = seed >>> 0;
  return function nextRandom() {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

const BAR_RANDOMS = (() => {
  const nextRandom = seededRandom(11);
  return Array.from({ length: BAR_COUNT }, () => ({ loudness: nextRandom(), text: nextRandom() }));
})();

export function smoothStep(edgeStart, edgeEnd, value) {
  const position = Math.min(Math.max((value - edgeStart) / (edgeEnd - edgeStart), 0), 1);
  return position * position * (3 - 2 * position);
}

function mix(from, to, amount) {
  return from + (to - from) * amount;
}

export function momentOfBar(barIndex) {
  return Math.floor(barIndex / BARS_PER_MOMENT);
}

export function barX(barIndex, gapShare) {
  const gapWidth = MOMENT_GAP * gapShare;
  const spacing = (TIMELINE_WIDTH - (MOMENT_COUNT - 1) * gapWidth) / (BAR_COUNT - 1);
  return -TIMELINE_WIDTH / 2 + barIndex * spacing + momentOfBar(barIndex) * gapWidth;
}

function speechHeight(barIndex, timeInSeconds) {
  const along = barIndex / (BAR_COUNT - 1);
  const envelope = 0.35 + 0.65 * Math.abs(Math.sin(along * Math.PI * 2.3 + 0.4));
  const loudness = 0.55 + 0.45 * BAR_RANDOMS[barIndex].loudness;
  const breathing = 0.7 + 0.3 * Math.sin(timeInSeconds * 2.4 + barIndex * 0.55);
  return 0.18 + 1.6 * envelope * loudness * breathing;
}

function passageHeight(barIndex) {
  return 0.22 + 0.16 * BAR_RANDOMS[barIndex].text;
}

export function barState(barIndex, progress, timeInSeconds) {
  const toMoments = smoothStep(0, 1, progress);
  const toAnswer = smoothStep(1, 2, progress);
  const isCited = momentOfBar(barIndex) === CITED_MOMENT;
  const settled = mix(speechHeight(barIndex, timeInSeconds), passageHeight(barIndex), toMoments);
  const answerHeight = isCited ? CITED_HEIGHT : settled * QUIET_SHARE;
  return {
    x: barX(barIndex, toMoments),
    height: mix(settled, answerHeight, toAnswer),
    cited: isCited ? toAnswer : 0,
    dimmed: isCited ? 0 : toAnswer,
  };
}

export function playheadState(progress) {
  const arrival = smoothStep(1.15, 2, progress);
  const eased = 1 - (1 - arrival) ** 3;
  const target = barX(CITED_MOMENT * BARS_PER_MOMENT, 1);
  return {
    x: mix(-TIMELINE_WIDTH / 2, target, eased),
    opacity: smoothStep(1, 1.35, progress),
    labelOpacity: smoothStep(1.75, 2, progress),
  };
}

export function stageForProgress(progress) {
  if (progress < 0.5) {
    return 0;
  }
  return progress < 1.5 ? 1 : 2;
}
