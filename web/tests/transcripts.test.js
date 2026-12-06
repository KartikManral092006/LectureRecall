import assert from "node:assert/strict";
import { test } from "node:test";
import { findActiveSegmentIndex, scrollTopToReveal } from "../lib/transcript-sync.js";
import { listTranscriptSegments } from "../lib/transcripts.js";

const segments = [
  { index: 0, startSeconds: 0, endSeconds: 4.5, text: "Today we study semaphores." },
  { index: 1, startSeconds: 5, endSeconds: 9, text: "Ek semaphore ek counter hai." },
  { index: 2, startSeconds: 20, endSeconds: 26, text: "Now, deadlock." },
];

test("no line is active when playback is before the first line", () => {
  assert.equal(findActiveSegmentIndex(segments, -1), -1);
  assert.equal(findActiveSegmentIndex([], 10), -1);
});

test("the line being spoken is active when playback is inside it", () => {
  assert.equal(findActiveSegmentIndex(segments, 0), 0);
  assert.equal(findActiveSegmentIndex(segments, 6.2), 1);
  assert.equal(findActiveSegmentIndex(segments, 20), 2);
});

test("the last line stays active when playback is in a pause after it", () => {
  assert.equal(findActiveSegmentIndex(segments, 15), 1);
  assert.equal(findActiveSegmentIndex(segments, 500), 2);
});

test("no scrolling is needed when the active line is already visible", () => {
  assert.equal(
    scrollTopToReveal({ lineTop: 120, lineHeight: 30, visibleTop: 100, visibleHeight: 300 }),
    null,
  );
});

test("the panel scrolls the active line into its upper third when it is below the view", () => {
  assert.equal(
    scrollTopToReveal({ lineTop: 900, lineHeight: 30, visibleTop: 100, visibleHeight: 300 }),
    800,
  );
});

test("the panel moves the active line up so all of it shows when the line is tall", () => {
  assert.equal(
    scrollTopToReveal({ lineTop: 900, lineHeight: 250, visibleTop: 100, visibleHeight: 300 }),
    850,
  );
});

test("the panel aligns the line with its top edge when the line is taller than the panel", () => {
  assert.equal(
    scrollTopToReveal({ lineTop: 900, lineHeight: 500, visibleTop: 100, visibleHeight: 300 }),
    900,
  );
});

test("the panel scrolls back up when the active line is above the view", () => {
  assert.equal(
    scrollTopToReveal({ lineTop: 50, lineHeight: 30, visibleTop: 400, visibleHeight: 300 }),
    0,
  );
});

test("transcript segments are read in order when asked for one lecture and model", async () => {
  const queries = [];
  const database = {
    query: async (sql, parameters) => {
      queries.push({ sql, parameters });
      return {
        rows: [{ segment_index: 0, start_seconds: 0, end_seconds: 4.5, text: "Today." }],
      };
    },
  };

  const loaded = await listTranscriptSegments(database, 12, "small");

  assert.deepEqual(loaded, [{ index: 0, startSeconds: 0, endSeconds: 4.5, text: "Today." }]);
  assert.deepEqual(queries[0].parameters, [12, "small"]);
  assert.match(queries[0].sql, /ORDER BY segment_index/);
});
