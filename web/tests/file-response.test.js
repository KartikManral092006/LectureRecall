import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { READ_PIECE_BYTES, streamFileRange } from "../lib/file-response.js";

async function makeFile(testContext, bytes) {
  const folder = await mkdtemp(path.join(os.tmpdir(), "lecturerecall-stream-"));
  testContext.after(() => rm(folder, { recursive: true, force: true }));
  const filePath = path.join(folder, "video.mp4");
  await writeFile(filePath, bytes);
  return filePath;
}

function numberedBytes(length) {
  return Buffer.from(Array.from({ length }, (_, index) => index % 251));
}

test("streamFileRange returns exactly the range when it spans several read pieces", async (t) => {
  const bytes = numberedBytes(READ_PIECE_BYTES * 2 + 1000);
  const filePath = await makeFile(t, bytes);
  const start = 10;
  const end = READ_PIECE_BYTES * 2 + 500;

  const received = Buffer.from(
    await new Response(streamFileRange(filePath, start, end)).arrayBuffer(),
  );

  assert.deepEqual(received, bytes.subarray(start, end + 1));
});

test("streamFileRange stops without an uncaught error when the reader cancels", async (t) => {
  const filePath = await makeFile(t, numberedBytes(READ_PIECE_BYTES * 4));
  const uncaught = [];
  const recordUncaught = (error) => uncaught.push(error);
  process.on("uncaughtException", recordUncaught);
  t.after(() => process.off("uncaughtException", recordUncaught));
  const reader = streamFileRange(filePath, 0, READ_PIECE_BYTES * 4 - 1).getReader();

  const first = await reader.read();
  await reader.cancel();
  await new Promise((resolve) => setTimeout(resolve, 50));

  assert.equal(first.value.length, READ_PIECE_BYTES);
  assert.deepEqual(uncaught, []);
});

test("streamFileRange settles quietly when it is cancelled during a read", async (t) => {
  const filePath = await makeFile(t, numberedBytes(READ_PIECE_BYTES * 4));
  const problems = [];
  const recordProblem = (error) => problems.push(error);
  process.on("uncaughtException", recordProblem);
  process.on("unhandledRejection", recordProblem);
  t.after(() => {
    process.off("uncaughtException", recordProblem);
    process.off("unhandledRejection", recordProblem);
  });

  for (let attempt = 0; attempt < 50; attempt += 1) {
    const reader = streamFileRange(filePath, 0, READ_PIECE_BYTES * 4 - 1).getReader();
    const pendingRead = reader.read();
    await reader.cancel();
    await pendingRead;
  }
  await new Promise((resolve) => setTimeout(resolve, 50));

  assert.deepEqual(problems, []);
});
