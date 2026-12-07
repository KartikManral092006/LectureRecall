import assert from "node:assert/strict";
import { test } from "node:test";
import {
  BARS_PER_MOMENT,
  BAR_COUNT,
  CITED_MOMENT,
  FINAL_PROGRESS,
  TIMELINE_WIDTH,
  barState,
  barX,
  momentOfBar,
  playheadState,
  smoothStep,
  stageForProgress,
} from "../lib/timeline-bars.js";

function closeTo(actual, expected) {
  assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} is not ${expected}`);
}

test("barX spans the whole timeline from edge to edge when gaps are open or closed", () => {
  for (const gapShare of [0, 0.5, 1]) {
    closeTo(barX(0, gapShare), -TIMELINE_WIDTH / 2);
    closeTo(barX(BAR_COUNT - 1, gapShare), TIMELINE_WIDTH / 2);
  }
});

test("barX opens a wider gap between moments than inside a moment when gaps are open", () => {
  const inside = barX(1, 1) - barX(0, 1);
  const across = barX(BARS_PER_MOMENT, 1) - barX(BARS_PER_MOMENT - 1, 1);

  assert.ok(across > inside * 2);
});

test("bars are evenly spaced when the gaps are closed", () => {
  const inside = barX(1, 0) - barX(0, 0);
  const across = barX(BARS_PER_MOMENT, 0) - barX(BARS_PER_MOMENT - 1, 0);

  closeTo(across, inside);
});

test("momentOfBar groups bars in moments of equal size", () => {
  assert.equal(momentOfBar(0), 0);
  assert.equal(momentOfBar(BARS_PER_MOMENT - 1), 0);
  assert.equal(momentOfBar(BARS_PER_MOMENT), 1);
  assert.equal(momentOfBar(BAR_COUNT - 1), BAR_COUNT / BARS_PER_MOMENT - 1);
});

test("only the cited moment is highlighted when the answer stage is reached", () => {
  for (let barIndex = 0; barIndex < BAR_COUNT; barIndex += 1) {
    const state = barState(barIndex, FINAL_PROGRESS, 0);
    const isCited = momentOfBar(barIndex) === CITED_MOMENT;

    assert.equal(state.cited, isCited ? 1 : 0);
    assert.equal(state.dimmed, isCited ? 0 : 1);
  }
});

test("the cited moment stands taller than every other bar when the answer stage is reached", () => {
  const heights = Array.from({ length: BAR_COUNT }, (_, barIndex) => ({
    cited: momentOfBar(barIndex) === CITED_MOMENT,
    height: barState(barIndex, FINAL_PROGRESS, 0).height,
  }));
  const shortestCited = Math.min(...heights.filter((bar) => bar.cited).map((bar) => bar.height));
  const tallestOther = Math.max(...heights.filter((bar) => !bar.cited).map((bar) => bar.height));

  assert.ok(shortestCited > tallestOther);
});

test("bar heights stay positive at every stage and time", () => {
  for (const progress of [0, 0.5, 1, 1.5, 2]) {
    for (const time of [0, 1.3, 7.9]) {
      for (let barIndex = 0; barIndex < BAR_COUNT; barIndex += 1) {
        assert.ok(barState(barIndex, progress, time).height > 0);
      }
    }
  }
});

test("the playhead is hidden at the start and rests on the cited moment at the end", () => {
  const start = playheadState(0);
  const end = playheadState(FINAL_PROGRESS);

  assert.equal(start.opacity, 0);
  assert.equal(start.labelOpacity, 0);
  assert.equal(end.opacity, 1);
  assert.equal(end.labelOpacity, 1);
  closeTo(end.x, barX(CITED_MOMENT * BARS_PER_MOMENT, 1));
});

test("smoothStep is clamped to zero and one outside its edges", () => {
  assert.equal(smoothStep(1, 2, 0), 0);
  assert.equal(smoothStep(1, 2, 3), 1);
  assert.equal(smoothStep(1, 2, 1.5), 0.5);
});

test("stageForProgress names the stage the scene is closest to", () => {
  assert.equal(stageForProgress(0), 0);
  assert.equal(stageForProgress(1), 1);
  assert.equal(stageForProgress(1.9), 2);
});
