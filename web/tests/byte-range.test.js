import assert from "node:assert/strict";
import { test } from "node:test";
import { parseRangeHeader } from "../lib/byte-range.js";

const fileSize = 1000;

test("whole file is sent when there is no Range header", () => {
  assert.deepEqual(parseRangeHeader(null, fileSize), { kind: "whole_file" });
  assert.deepEqual(parseRangeHeader(undefined, fileSize), { kind: "whole_file" });
});

test("exact bytes are returned when the range has a start and an end", () => {
  assert.deepEqual(parseRangeHeader("bytes=0-499", fileSize), {
    kind: "partial",
    start: 0,
    end: 499,
  });
});

test("range runs to the last byte when it has only a start", () => {
  assert.deepEqual(parseRangeHeader("bytes=500-", fileSize), {
    kind: "partial",
    start: 500,
    end: 999,
  });
});

test("last bytes are returned when the range has only a length", () => {
  assert.deepEqual(parseRangeHeader("bytes=-200", fileSize), {
    kind: "partial",
    start: 800,
    end: 999,
  });
});

test("end is clamped to the last byte when it is past the end of the file", () => {
  assert.deepEqual(parseRangeHeader("bytes=900-5000", fileSize), {
    kind: "partial",
    start: 900,
    end: 999,
  });
});

test("whole file is returned as a range when the length is longer than the file", () => {
  assert.deepEqual(parseRangeHeader("bytes=-5000", fileSize), {
    kind: "partial",
    start: 0,
    end: 999,
  });
});

test("single byte is returned when start and end are equal", () => {
  assert.deepEqual(parseRangeHeader("bytes=0-0", fileSize), { kind: "partial", start: 0, end: 0 });
});

test("range is understood when the unit is capitalised or padded with spaces", () => {
  assert.deepEqual(parseRangeHeader("  Bytes=10-19 ", fileSize), {
    kind: "partial",
    start: 10,
    end: 19,
  });
});

test("range cannot be satisfied when it starts at or after the end of the file", () => {
  assert.deepEqual(parseRangeHeader("bytes=1000-", fileSize), { kind: "unsatisfiable" });
  assert.deepEqual(parseRangeHeader("bytes=1000-1200", fileSize), { kind: "unsatisfiable" });
  assert.deepEqual(parseRangeHeader("bytes=99999999999999999999-", fileSize), {
    kind: "unsatisfiable",
  });
});

test("range cannot be satisfied when it asks for the last zero bytes", () => {
  assert.deepEqual(parseRangeHeader("bytes=-0", fileSize), { kind: "unsatisfiable" });
});

test("range cannot be satisfied when the file is empty", () => {
  assert.deepEqual(parseRangeHeader("bytes=0-", 0), { kind: "unsatisfiable" });
  assert.deepEqual(parseRangeHeader("bytes=-10", 0), { kind: "unsatisfiable" });
});

test("header is ignored and the whole file is sent when it is malformed or unsupported", () => {
  const ignoredHeaders = [
    "",
    "bytes=",
    "bytes=-",
    "bytes=abc",
    "bytes=500-100",
    "bytes=0-1,5-9",
    "bytes=1.5-2",
    "bytes 0-5",
    "items=0-5",
  ];
  for (const rangeHeader of ignoredHeaders) {
    assert.deepEqual(
      parseRangeHeader(rangeHeader, fileSize),
      { kind: "whole_file" },
      `expected "${rangeHeader}" to be ignored`,
    );
  }
});
