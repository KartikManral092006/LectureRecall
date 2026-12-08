import assert from "node:assert/strict";
import { test } from "node:test";
import { startProcessingJob, startProcessingWithoutFailing } from "../lib/processing-job.js";
import { readWorkerJobResourceId } from "../lib/settings.js";

const JOB_ID =
  "/subscriptions/0000/resourceGroups/lecturerecall/providers/Microsoft.App/jobs/lecturerecall-worker";
const IDENTITY = { IDENTITY_ENDPOINT: "http://identity.local/token", IDENTITY_HEADER: "header-1" };

function fakeFetch(responses) {
  const calls = [];
  async function fetchFunction(url, options = {}) {
    calls.push({ url, options });
    const { status, body } = responses.shift();
    return new Response(JSON.stringify(body), { status });
  }
  return { fetchFunction, calls };
}

test("startProcessingJob does nothing when no job is configured", async () => {
  const { fetchFunction, calls } = fakeFetch([]);

  const result = await startProcessingJob({ jobResourceId: null, fetchFunction });

  assert.deepEqual(result, { started: false });
  assert.deepEqual(calls, []);
});

test("startProcessingJob starts the job with a managed identity token when configured", async () => {
  const { fetchFunction, calls } = fakeFetch([
    { status: 200, body: { access_token: "token-1" } },
    { status: 202, body: {} },
  ]);

  const result = await startProcessingJob({
    jobResourceId: JOB_ID,
    environment: IDENTITY,
    fetchFunction,
  });

  assert.deepEqual(result, { started: true });
  assert.equal(
    calls[0].url,
    "http://identity.local/token?resource=https%3A%2F%2Fmanagement.azure.com%2F&api-version=2019-08-01",
  );
  assert.deepEqual(calls[0].options.headers, { "X-IDENTITY-HEADER": "header-1" });
  assert.equal(calls[1].url, `https://management.azure.com${JOB_ID}/start?api-version=2024-03-01`);
  assert.equal(calls[1].options.method, "POST");
  assert.equal(calls[1].options.headers.authorization, "Bearer token-1");
});

test("startProcessingJob throws when Azure refuses to start the job", async () => {
  const { fetchFunction } = fakeFetch([
    { status: 200, body: { access_token: "token-1" } },
    { status: 403, body: {} },
  ]);

  await assert.rejects(
    startProcessingJob({ jobResourceId: JOB_ID, environment: IDENTITY, fetchFunction }),
    /HTTP 403/,
  );
});

test("startProcessingJob throws when the app has no managed identity", async () => {
  const { fetchFunction } = fakeFetch([]);

  await assert.rejects(
    startProcessingJob({ jobResourceId: JOB_ID, environment: {}, fetchFunction }),
    /no managed identity/,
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

test("readWorkerJobResourceId returns null when unset and refuses an id when malformed", () => {
  assert.equal(readWorkerJobResourceId({}), null);
  assert.equal(readWorkerJobResourceId({ WORKER_JOB_RESOURCE_ID: JOB_ID }), JOB_ID);
  assert.throws(
    () => readWorkerJobResourceId({ WORKER_JOB_RESOURCE_ID: "lecturerecall-worker" }),
    /must be an Azure job id/,
  );
});
