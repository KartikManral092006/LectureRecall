import assert from "node:assert/strict";
import { test } from "node:test";
import { NOT_A_MEMBER_MESSAGE, SIGN_IN_REQUIRED_MESSAGE } from "../lib/access.js";
import {
  ANSWER_UNAVAILABLE_MESSAGE,
  EMPTY_ASK_MESSAGE,
  INVALID_QUESTION_JSON_MESSAGE,
  NOT_COVERED_MESSAGE,
  NO_ANSWER_MESSAGES,
  answerTextParts,
  callAiApiAnswer,
  citationLabel,
  respondToAnswer,
} from "../lib/answers.js";
import { LONG_QUESTION_MESSAGE } from "../lib/search.js";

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
  scores: { keyword: 3.2, vector: 0.81, fused: 0.0328, rerank: 4.1 },
};
const answeredByAiApi = {
  answer_id: 55,
  status: "answered",
  reason: null,
  answer_text: "A semaphore is a counter [1]. It has wait and signal [1][2].",
  citations: [
    {
      number: 1,
      chunk_id: 41,
      lecture_id: 12,
      lecture_number: 3,
      lecture_title: "Synchronization",
      start_seconds: 872.64,
    },
    {
      number: 2,
      chunk_id: 42,
      lecture_id: 12,
      lecture_number: 3,
      lecture_title: "Synchronization",
      start_seconds: 3725,
    },
  ],
  results: [aiApiHit],
  cached: false,
};

function answerRequest(body) {
  const text = typeof body === "string" ? body : JSON.stringify(body);
  return new Request("http://localhost:3000/api/courses/7/answer", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: text,
  });
}

async function respond({
  user = signedInUser,
  rawCourseId = "7",
  body = { question: "semaphore kya hai" },
  aiApiAnswer = answeredByAiApi,
  aiApiError = null,
} = {}) {
  const aiApiCalls = [];
  const loggedErrors = [];
  const response = await respondToAnswer({
    rawCourseId,
    request: answerRequest(body),
    getCurrentUser: async () => user,
    findMembership: async (userId, courseId) =>
      userId === 3 && courseId === 7 ? membership : null,
    answerAiApi: async (payload) => {
      aiApiCalls.push(payload);
      if (aiApiError) {
        throw aiApiError;
      }
      return aiApiAnswer;
    },
    logError: (...parts) => loggedErrors.push(parts),
  });
  return { response, aiApiCalls, loggedErrors };
}

test("answer route returns 401 without calling the AI API when signed out", async () => {
  const { response, aiApiCalls } = await respond({ user: null });

  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { error: SIGN_IN_REQUIRED_MESSAGE });
  assert.deepEqual(aiApiCalls, []);
});

test("answer route returns 403 without calling the AI API when the user is not a member", async () => {
  const { response, aiApiCalls } = await respond({ rawCourseId: "8" });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: NOT_A_MEMBER_MESSAGE });
  assert.deepEqual(aiApiCalls, []);
});

test("answer route sends the checked course id, session user id and trimmed question when a member asks", async () => {
  const { response, aiApiCalls } = await respond({
    body: { question: "  semaphore kya hai ", course_id: 99, user_id: 1 },
  });

  assert.equal(response.status, 200);
  assert.deepEqual(aiApiCalls, [{ course_id: 7, user_id: 3, question: "semaphore kya hai" }]);
  assert.equal(response.headers.get("cache-control"), "private, no-store");
});

test("answer route returns 400 when the body is not JSON, empty or too long", async () => {
  const cases = [
    ["question=semaphore", INVALID_QUESTION_JSON_MESSAGE],
    [{ question: "   " }, EMPTY_ASK_MESSAGE],
    [{}, EMPTY_ASK_MESSAGE],
    [{ question: "x".repeat(501) }, LONG_QUESTION_MESSAGE],
  ];
  for (const [body, message] of cases) {
    const { response, aiApiCalls } = await respond({ body });

    assert.equal(response.status, 400, JSON.stringify(body));
    assert.deepEqual(await response.json(), { error: message });
    assert.deepEqual(aiApiCalls, []);
  }
});

test("answer route answers 502 with a plain message and logs the cause when the AI API fails", async () => {
  const { response, loggedErrors } = await respond({ aiApiError: new Error("timed out") });

  assert.equal(response.status, 502);
  assert.deepEqual(await response.json(), { error: ANSWER_UNAVAILABLE_MESSAGE });
  assert.match(String(loggedErrors[0][1]), /timed out/);
});

test("answer route links each citation chip to its lecture second when the answer has citations", async () => {
  const { response } = await respond();

  const body = await response.json();
  assert.equal(body.answerId, 55);
  assert.equal(body.status, "answered");
  assert.equal(body.message, "");
  const chip = { label: "Lecture 3, 14:32", lectureTitle: "Synchronization", number: 1 };
  assert.deepEqual(body.parts, [
    { type: "text", text: "A semaphore is a counter " },
    { type: "citation", citation: { ...chip, href: "/lectures/12?t=872" } },
    { type: "text", text: ". It has wait and signal " },
    { type: "citation", citation: { ...chip, href: "/lectures/12?t=872" } },
    {
      type: "citation",
      citation: {
        number: 2,
        label: "Lecture 3, 1:02:05",
        lectureTitle: "Synchronization",
        href: "/lectures/12?t=3725",
      },
    },
    { type: "text", text: "." },
  ]);
  assert.equal(body.results[0].href, "/lectures/12?t=872");
});

test("answer route says clearly when a question is not covered and keeps the closest results", async () => {
  const { response } = await respond({
    aiApiAnswer: {
      answer_id: 56,
      status: "not_covered",
      reason: "below_refusal_threshold",
      answer_text: null,
      citations: [],
      results: [aiApiHit],
      cached: false,
    },
  });

  const body = await response.json();
  assert.equal(body.status, "not_covered");
  assert.equal(body.message, NOT_COVERED_MESSAGE);
  assert.deepEqual(body.parts, []);
  assert.equal(body.results.length, 1);
});

test("answer route explains why only search results are shown when there is no generated answer", async () => {
  for (const reason of Object.keys(NO_ANSWER_MESSAGES)) {
    const { response } = await respond({
      aiApiAnswer: {
        answer_id: 57,
        status: "search_only",
        reason,
        answer_text: null,
        citations: [],
        results: [aiApiHit],
        cached: false,
      },
    });

    const body = await response.json();
    assert.equal(body.message, NO_ANSWER_MESSAGES[reason], reason);
    assert.equal(body.results.length, 1);
  }
});

test("answerTextParts drops a marker when it has no citation", () => {
  const parts = answerTextParts("Semaphores count [4].", []);

  assert.deepEqual(parts, [
    { type: "text", text: "Semaphores count " },
    { type: "text", text: "." },
  ]);
});

test("citationLabel names the lecture and the moment when given a lecture number and seconds", () => {
  assert.equal(citationLabel(12, 872.9), "Lecture 12, 14:32");
});

test("callAiApiAnswer sends the internal token and the JSON body to /answer when called", async () => {
  const requests = [];
  const fetchFunction = async (url, options) => {
    requests.push({ url: String(url), options });
    return Response.json(answeredByAiApi);
  };

  const answer = await callAiApiAnswer({
    url: "http://127.0.0.1:8010",
    token: "t".repeat(64),
    payload: { course_id: 7, user_id: 3, question: "semaphore" },
    fetchFunction,
  });

  assert.equal(answer.answer_id, 55);
  assert.equal(requests[0].url, "http://127.0.0.1:8010/answer");
  assert.equal(requests[0].options.headers.authorization, `Bearer ${"t".repeat(64)}`);
  assert.deepEqual(JSON.parse(requests[0].options.body), {
    course_id: 7,
    user_id: 3,
    question: "semaphore",
  });
});
