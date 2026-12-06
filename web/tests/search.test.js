import assert from "node:assert/strict";
import { test } from "node:test";
import { NOT_A_MEMBER_MESSAGE, SIGN_IN_REQUIRED_MESSAGE } from "../lib/access.js";
import {
  EMPTY_QUESTION_MESSAGE,
  INVALID_JSON_MESSAGE,
  LONG_QUESTION_MESSAGE,
  RESULT_COUNT,
  SEARCH_UNAVAILABLE_MESSAGE,
  UNKNOWN_MODE_MESSAGE,
  callAiApiSearch,
  previewText,
  respondToSearch,
} from "../lib/search.js";

const signedInUser = { id: 3, name: "Asha", email: "asha@example.com" };
const membership = { courseId: 7, code: "CS-OS", title: "Operating Systems", role: "student" };
const aiApiHit = {
  chunk_id: 41,
  lecture_id: 12,
  lecture_number: 3,
  lecture_title: "Synchronization",
  start_seconds: 872.64,
  end_seconds: 915.2,
  text: "A semaphore is a counter that processes wait on and signal.",
  scores: { keyword: 3.2, vector: 0.81, fused: 0.0328, rerank: 0.97 },
};

function searchRequest(body) {
  const text = typeof body === "string" ? body : JSON.stringify(body);
  return new Request("http://localhost:3000/api/courses/7/search", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: text,
  });
}

async function respond({
  user = signedInUser,
  rawCourseId = "7",
  body = { question: "semaphore kya hai", mode: "hybrid_rerank" },
  aiApiAnswer = { results: [aiApiHit] },
  aiApiError = null,
} = {}) {
  const aiApiCalls = [];
  const loggedErrors = [];
  const membershipLookups = [];
  const response = await respondToSearch({
    rawCourseId,
    request: searchRequest(body),
    getCurrentUser: async () => user,
    findMembership: async (userId, courseId) => {
      membershipLookups.push({ userId, courseId });
      return userId === 3 && courseId === 7 ? membership : null;
    },
    searchAiApi: async (payload) => {
      aiApiCalls.push(payload);
      if (aiApiError) {
        throw aiApiError;
      }
      return aiApiAnswer;
    },
    logError: (...parts) => loggedErrors.push(parts),
  });
  return { response, aiApiCalls, loggedErrors, membershipLookups };
}

test("search route returns 401 without calling the AI API when signed out", async () => {
  const { response, aiApiCalls, membershipLookups } = await respond({ user: null });

  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { error: SIGN_IN_REQUIRED_MESSAGE });
  assert.deepEqual(aiApiCalls, []);
  assert.deepEqual(membershipLookups, []);
});

test("search route returns 403 without calling the AI API when the user is not a member", async () => {
  const { response, aiApiCalls } = await respond({ rawCourseId: "8" });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: NOT_A_MEMBER_MESSAGE });
  assert.deepEqual(aiApiCalls, []);
});

test("search route returns 403 without querying when the course id is malformed", async () => {
  const { response, aiApiCalls, membershipLookups } = await respond({ rawCourseId: "7 OR 1=1" });

  assert.equal(response.status, 403);
  assert.deepEqual(membershipLookups, []);
  assert.deepEqual(aiApiCalls, []);
});

test("search route checks membership before reading the body when a search arrives", async () => {
  const { response } = await respond({ user: null, body: "not json" });

  assert.equal(response.status, 401);
});

test("search route sends the checked course id, trimmed question and mode when a member searches", async () => {
  const { response, aiApiCalls } = await respond({
    body: { question: "  semaphore kya hai ", mode: "keyword", course_id: 99 },
  });

  assert.equal(response.status, 200);
  assert.deepEqual(aiApiCalls, [
    { course_id: 7, question: "semaphore kya hai", mode: "keyword", k: RESULT_COUNT },
  ]);
});

test("search route returns each hit with its lecture, link and preview when the AI API answers", async () => {
  const { response } = await respond();

  const body = await response.json();
  assert.equal(body.mode, "hybrid_rerank");
  assert.deepEqual(body.results, [
    {
      chunkId: 41,
      lectureId: 12,
      lectureNumber: 3,
      lectureTitle: "Synchronization",
      startSeconds: 872.64,
      endSeconds: 915.2,
      preview: aiApiHit.text,
      href: "/lectures/12?t=872",
      scores: aiApiHit.scores,
    },
  ]);
  assert.equal(response.headers.get("cache-control"), "private, no-store");
});

test("search route returns 400 when the body is not JSON", async () => {
  const { response, aiApiCalls } = await respond({ body: "question=semaphore" });

  assert.equal(response.status, 400);
  assert.deepEqual(await response.json(), { error: INVALID_JSON_MESSAGE });
  assert.deepEqual(aiApiCalls, []);
});

test("search route returns 400 when the search is empty, too long or has an unknown mode", async () => {
  const cases = [
    [{ question: "   ", mode: "keyword" }, EMPTY_QUESTION_MESSAGE],
    [{ mode: "keyword" }, EMPTY_QUESTION_MESSAGE],
    [{ question: "x".repeat(501), mode: "keyword" }, LONG_QUESTION_MESSAGE],
    [{ question: "semaphore", mode: "semantic" }, UNKNOWN_MODE_MESSAGE],
    [null, EMPTY_QUESTION_MESSAGE],
  ];
  for (const [body, message] of cases) {
    const { response, aiApiCalls } = await respond({ body });

    assert.equal(response.status, 400, JSON.stringify(body));
    assert.deepEqual(await response.json(), { error: message });
    assert.deepEqual(aiApiCalls, []);
  }
});

test("search route answers 502 with a plain message and logs the cause when the AI API fails", async () => {
  const { response, loggedErrors } = await respond({
    aiApiError: new Error("connect ECONNREFUSED"),
  });

  assert.equal(response.status, 502);
  assert.deepEqual(await response.json(), { error: SEARCH_UNAVAILABLE_MESSAGE });
  assert.equal(loggedErrors.length, 1);
  assert.match(String(loggedErrors[0][1]), /ECONNREFUSED/);
});

test("previewText keeps the text whole on one line when it is short", () => {
  assert.equal(previewText("A  semaphore\nis a counter."), "A semaphore is a counter.");
});

test("previewText cuts at a word boundary and adds an ellipsis when the text is long", () => {
  const preview = previewText("one two three four five", 12);

  assert.equal(preview, "one two…");
});

test("callAiApiSearch sends the internal token and the JSON body to /search when called", async () => {
  const requests = [];
  const fetchFunction = async (url, options) => {
    requests.push({ url: String(url), options });
    return Response.json({ results: [] });
  };

  const answer = await callAiApiSearch({
    url: "http://127.0.0.1:8010",
    token: "t".repeat(64),
    payload: { course_id: 7, question: "semaphore", mode: "vector", k: 10 },
    fetchFunction,
  });

  assert.deepEqual(answer, { results: [] });
  assert.equal(requests[0].url, "http://127.0.0.1:8010/search");
  assert.equal(requests[0].options.method, "POST");
  assert.equal(requests[0].options.headers.authorization, `Bearer ${"t".repeat(64)}`);
  assert.deepEqual(JSON.parse(requests[0].options.body), {
    course_id: 7,
    question: "semaphore",
    mode: "vector",
    k: 10,
  });
});

test("callAiApiSearch throws when the AI API answers with an error status", async () => {
  const fetchFunction = async () => Response.json({ detail: "Missing token" }, { status: 401 });

  await assert.rejects(
    callAiApiSearch({ url: "http://127.0.0.1:8010", token: "t", payload: {}, fetchFunction }),
    /status 401/,
  );
});
