import assert from "node:assert/strict";
import { test } from "node:test";
import { formatDuration } from "../lib/time.js";

test("formatDuration shows minutes and seconds when shorter than an hour", () => {
  assert.equal(formatDuration(0), "0:00");
  assert.equal(formatDuration(59.9), "0:59");
  assert.equal(formatDuration(2710), "45:10");
});

test("formatDuration shows hours when an hour or longer", () => {
  assert.equal(formatDuration(3600), "1:00:00");
  assert.equal(formatDuration(3725.4), "1:02:05");
  assert.equal(formatDuration(36000), "10:00:00");
});
