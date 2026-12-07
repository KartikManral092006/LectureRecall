import assert from "node:assert/strict";
import { test } from "node:test";
import {
  SHAPE_WIDTH,
  TICK_HEIGHT,
  TIMELINE_TICK_COUNT,
  TRANSCRIPT_LINE_HEIGHTS,
  buildPointShapes,
  pointCountForWidth,
  timelineTickPositions,
  transcriptWords,
} from "../lib/waveform-shapes.js";

function pointsOf(positions) {
  const points = [];
  for (let index = 0; index < positions.length; index += 3) {
    points.push({ x: positions[index], y: positions[index + 1], z: positions[index + 2] });
  }
  return points;
}

test("buildPointShapes gives every shape one position per point when asked for a count", () => {
  const shapes = buildPointShapes(500);

  assert.equal(shapes.count, 500);
  assert.equal(shapes.wave.length, 1500);
  assert.equal(shapes.transcript.length, 1500);
  assert.equal(shapes.timeline.length, 1500);
  assert.equal(shapes.seeds.length, 500);
});

test("buildPointShapes returns the same shapes when given the same seed", () => {
  const first = buildPointShapes(200, 7);
  const second = buildPointShapes(200, 7);
  const other = buildPointShapes(200, 8);

  assert.deepEqual(first.wave, second.wave);
  assert.deepEqual(first.timeline, second.timeline);
  assert.notDeepEqual(first.wave, other.wave);
});

test("every point stays inside the shape width when the shapes are built", () => {
  const shapes = buildPointShapes(1000);

  for (const positions of [shapes.wave, shapes.transcript, shapes.timeline]) {
    for (const point of pointsOf(positions)) {
      assert.ok(Math.abs(point.x) <= SHAPE_WIDTH / 2 + 1e-6, `x ${point.x}`);
    }
  }
});

test("transcript points sit on one of the transcript lines when the shapes are built", () => {
  const shapes = buildPointShapes(1000);

  for (const point of pointsOf(shapes.transcript)) {
    const nearest = Math.min(
      ...TRANSCRIPT_LINE_HEIGHTS.map((height) => Math.abs(point.y - height)),
    );
    assert.ok(nearest <= 0.03, `y ${point.y}`);
  }
});

test("timeline points lie on the baseline or on a tick when the shapes are built", () => {
  const shapes = buildPointShapes(1000);
  const ticks = timelineTickPositions();

  for (const point of pointsOf(shapes.timeline)) {
    const onBaseline = Math.abs(point.y) <= 0.01;
    const onTick = ticks.includes(point.x) && point.y >= 0 && point.y <= TICK_HEIGHT;
    assert.ok(onBaseline || onTick, `point ${point.x}, ${point.y}`);
  }
});

test("timelineTickPositions spreads the ticks evenly from edge to edge", () => {
  const ticks = timelineTickPositions();

  assert.equal(ticks.length, TIMELINE_TICK_COUNT);
  assert.equal(ticks[0], -SHAPE_WIDTH / 2);
  assert.equal(ticks.at(-1), SHAPE_WIDTH / 2);
});

test("transcriptWords leaves gaps between words and keeps them in order", () => {
  for (let lineIndex = 0; lineIndex < TRANSCRIPT_LINE_HEIGHTS.length; lineIndex += 1) {
    const words = transcriptWords(lineIndex);
    for (let index = 1; index < words.length; index += 1) {
      assert.ok(words[index].start > words[index - 1].end);
    }
  }
});

test("pointCountForWidth uses fewer points when the screen is narrow", () => {
  assert.ok(pointCountForWidth(360) < pointCountForWidth(1280));
});
