import assert from "node:assert/strict";
import { test } from "node:test";
import { LECTURE_NOT_AVAILABLE_MESSAGE, SIGN_IN_REQUIRED_MESSAGE } from "../lib/access.js";
import {
  LECTURE_NOT_READY_MESSAGE,
  NOT_A_TEACHER_MESSAGE,
  SHARING_NOT_CONFIRMED_MESSAGE,
  describeGenerationJob,
  enqueueGenerationJobs,
  listGenerationJobs,
  respondToGenerate,
} from "../lib/generation.js";

const teacher = { id: 3, name: "Asha", email: "asha@example.com" };
const student = { id: 4, name: "Ravi", email: "ravi@example.com" };

function lectureFor(role, status = "indexed") {
  return {
    lecture: { id: 12, courseId: 7, number: 2, title: "Scheduling", status },
    membership: { courseId: 7, code: "CS-OS", title: "Operating Systems", role },
  };
}

function generateRequest(body) {
  return new Request("http://localhost:3000/api/lectures/12/generate", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function generate({
  user = teacher,
  lectures = { 3: lectureFor("teacher"), 4: lectureFor("student") },
  body = { confirmTranscriptSharing: true },
} = {}) {
  const enqueued = [];
  const processingStarts = [];
  const response = await respondToGenerate({
    rawLectureId: "12",
    request: generateRequest(body),
    getCurrentUser: async () => user,
    findLectureForMember: async (userId, lectureId) =>
      lectureId === 12 ? (lectures[userId] ?? null) : null,
    enqueueJobs: async (lectureId) => {
      enqueued.push(lectureId);
      return ["generate_notes", "generate_quiz"];
    },
    startProcessing: async () => {
      processingStarts.push(true);
      return { started: true };
    },
  });
  return { response, enqueued, processingStarts };
}

test("generate route returns 401 and queues nothing when signed out", async () => {
  const { response, enqueued } = await generate({ user: null });

  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { error: SIGN_IN_REQUIRED_MESSAGE });
  assert.deepEqual(enqueued, []);
});

test("generate route returns 403 and queues nothing when the user is not a member", async () => {
  const { response, enqueued } = await generate({ lectures: {} });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: LECTURE_NOT_AVAILABLE_MESSAGE });
  assert.deepEqual(enqueued, []);
});

test("generate route returns 403 and queues nothing when a student asks", async () => {
  const { response, enqueued } = await generate({ user: student });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: NOT_A_TEACHER_MESSAGE });
  assert.deepEqual(enqueued, []);
});

test("generate route returns 409 when the lecture is not searchable yet", async () => {
  const { response, enqueued } = await generate({
    lectures: { 3: lectureFor("teacher", "transcribed") },
  });

  assert.equal(response.status, 409);
  assert.deepEqual(await response.json(), { error: LECTURE_NOT_READY_MESSAGE });
  assert.deepEqual(enqueued, []);
});

test("generate route returns 400 when the teacher did not confirm transcript sharing", async () => {
  for (const body of [
    {},
    { confirmTranscriptSharing: "yes" },
    { confirmTranscriptSharing: false },
  ]) {
    const { response, enqueued } = await generate({ body });

    assert.equal(response.status, 400, JSON.stringify(body));
    assert.deepEqual(await response.json(), { error: SHARING_NOT_CONFIRMED_MESSAGE });
    assert.deepEqual(enqueued, []);
  }
});

test("generate route queues both jobs when a teacher confirms for a searchable lecture", async () => {
  const { response, enqueued } = await generate();

  assert.equal(response.status, 202);
  assert.equal(response.headers.get("cache-control"), "private, no-store");
  assert.deepEqual(await response.json(), { queuedKinds: ["generate_notes", "generate_quiz"] });
  assert.deepEqual(enqueued, [12]);
});

test("enqueueGenerationJobs adds one job per kind and skips a kind when one is already waiting", async () => {
  const queries = [];
  const database = {
    async query(sql, parameters) {
      queries.push({ sql, parameters });
      return { rows: parameters[0] === "generate_notes" ? [] : [{ kind: parameters[0] }] };
    },
  };

  const queuedKinds = await enqueueGenerationJobs(database, 12);

  assert.deepEqual(queuedKinds, ["generate_quiz"]);
  assert.deepEqual(
    queries.map((query) => query.parameters),
    [
      ["generate_notes", 12],
      ["generate_quiz", 12],
    ],
  );
  assert.match(queries[0].sql, /ON CONFLICT \(lecture_id, kind\) WHERE status IN/);
});

test("describeGenerationJob explains the job to the teacher when it is in each state", () => {
  const job = { status: "queued", attempts: 0, maxAttempts: 3 };

  assert.equal(describeGenerationJob(null), "Not generated yet");
  assert.equal(describeGenerationJob(job), "Waiting for the worker");
  assert.equal(
    describeGenerationJob({ ...job, status: "running", attempts: 1 }),
    "Generating (attempt 1 of 3)",
  );
  assert.equal(
    describeGenerationJob({ ...job, attempts: 1 }),
    "Waiting to retry (attempt 1 of 3 failed)",
  );
  assert.equal(
    describeGenerationJob({ ...job, status: "failed", attempts: 3 }),
    "Failed after 3 attempts",
  );
  assert.equal(describeGenerationJob({ ...job, status: "done", attempts: 1 }), "Done");
});

test("listGenerationJobs returns the newest job of each kind when a lecture has several", async () => {
  const queries = [];
  const database = {
    async query(sql, parameters) {
      queries.push({ sql, parameters });
      return {
        rows: [
          {
            kind: "generate_notes",
            status: "failed",
            attempts: 3,
            max_attempts: 3,
            last_error: "LLMUnavailableError: 429",
          },
        ],
      };
    },
  };

  const jobs = await listGenerationJobs(database, 12);

  assert.deepEqual(queries[0].parameters, [12, ["generate_notes", "generate_quiz"]]);
  assert.match(queries[0].sql, /DISTINCT ON \(kind\)/);
  assert.match(queries[0].sql, /ORDER BY kind, id DESC/);
  assert.deepEqual(jobs, [
    {
      kind: "generate_notes",
      status: "failed",
      attempts: 3,
      maxAttempts: 3,
      lastError: "LLMUnavailableError: 429",
    },
  ]);
});

test("generate route starts processing when it queued jobs", async () => {
  const { response, processingStarts } = await generate();

  assert.equal(response.status, 202);
  assert.equal(processingStarts.length, 1);
});

test("generate route starts no processing when the user is a student", async () => {
  const { processingStarts } = await generate({ user: student });

  assert.equal(processingStarts.length, 0);
});
