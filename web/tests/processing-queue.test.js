import assert from "node:assert/strict";
import { test } from "node:test";
import {
  requestLectureProcessing,
  startProcessingWithoutFailing,
} from "../lib/processing-queue.js";
import { readProcessingQueueUrl } from "../lib/settings.js";

const QUEUE_URL =
  "https://account.queue.core.windows.net/lecture-processing/messages?sv=1&sp=a&sig=secret";

function fakeFetch(statuses) {
  const calls = [];
  async function fetchFunction(url, options = {}) {
    calls.push({ url, options });
    return new Response("", { status: statuses.shift() });
  }
  return { fetchFunction, calls };
}

test("requestLectureProcessing does nothing when no queue is configured", async () => {
  const { fetchFunction, calls } = fakeFetch([]);

  const result = await requestLectureProcessing({ queueUrl: null, fetchFunction });

  assert.deepEqual(result, { started: false });
  assert.deepEqual(calls, []);
});

test("requestLectureProcessing adds one message that lives an hour when a queue is configured", async () => {
  const { fetchFunction, calls } = fakeFetch([201]);

  const result = await requestLectureProcessing({ queueUrl: QUEUE_URL, fetchFunction });

  assert.deepEqual(result, { started: true });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, `${QUEUE_URL}&messagettl=3600`);
  assert.equal(calls[0].options.method, "POST");
  assert.match(
    calls[0].options.body,
    /^<QueueMessage><MessageText>.+<\/MessageText><\/QueueMessage>$/,
  );
});

test("requestLectureProcessing throws when the queue refuses the message", async () => {
  const { fetchFunction } = fakeFetch([403]);

  await assert.rejects(
    requestLectureProcessing({ queueUrl: QUEUE_URL, fetchFunction }),
    /HTTP 403/,
  );
});

test("startProcessingWithoutFailing logs and reports not started when starting throws", async () => {
  const logged = [];

  const result = await startProcessingWithoutFailing(
    async () => {
      throw new Error("HTTP 403");
    },
    (message) => logged.push(message),
  );

  assert.deepEqual(result, { started: false });
  assert.deepEqual(logged, ["Lecture processing was not started: HTTP 403"]);
});

test("readProcessingQueueUrl returns null when unset and refuses an address without a token", () => {
  assert.equal(readProcessingQueueUrl({}), null);
  assert.equal(readProcessingQueueUrl({ PROCESSING_QUEUE_URL: QUEUE_URL }), QUEUE_URL);
  assert.throws(
    () =>
      readProcessingQueueUrl({
        PROCESSING_QUEUE_URL: "https://account.queue.core.windows.net/lecture-processing/messages",
      }),
    (error) =>
      /must be a queue messages address/.test(error.message) && !error.message.includes("account."),
  );
});
