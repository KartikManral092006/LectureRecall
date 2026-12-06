import assert from "node:assert/strict";
import { test } from "node:test";
import { SIGN_IN_REQUIRED_MESSAGE } from "../lib/access.js";
import {
  ANSWER_NOT_AVAILABLE_MESSAGE,
  INVALID_RATING_MESSAGE,
  findAnswerForMember,
  respondToFeedback,
  saveAnswerFeedback,
} from "../lib/answer-feedback.js";

const signedInUser = { id: 3, name: "Asha", email: "asha@example.com" };

function feedbackRequest(body) {
  const text = typeof body === "string" ? body : JSON.stringify(body);
  return new Request("http://localhost:3000/api/answers/55/feedback", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: text,
  });
}

async function respond({ user = signedInUser, rawAnswerId = "55", body = { rating: 1 } } = {}) {
  const lookups = [];
  const saved = [];
  const response = await respondToFeedback({
    rawAnswerId,
    request: feedbackRequest(body),
    getCurrentUser: async () => user,
    findAnswer: async (userId, answerId) => {
      lookups.push({ userId, answerId });
      return userId === 3 && answerId === 55 ? { answerId: 55 } : null;
    },
    saveFeedback: async (answerId, userId, rating) => saved.push({ answerId, userId, rating }),
  });
  return { response, lookups, saved };
}

test("feedback route returns 401 without looking anything up when signed out", async () => {
  const { response, lookups, saved } = await respond({ user: null });

  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { error: SIGN_IN_REQUIRED_MESSAGE });
  assert.deepEqual(lookups, []);
  assert.deepEqual(saved, []);
});

test("feedback route returns 403 when the answer is not one of the user's answers", async () => {
  const { response, saved } = await respond({ rawAnswerId: "56" });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: ANSWER_NOT_AVAILABLE_MESSAGE });
  assert.deepEqual(saved, []);
});

test("feedback route returns 403 without querying when the answer id is malformed", async () => {
  const { response, lookups } = await respond({ rawAnswerId: "55; DROP TABLE answers" });

  assert.equal(response.status, 403);
  assert.deepEqual(lookups, []);
});

test("feedback route returns 400 when the rating is not 1 or -1", async () => {
  for (const body of [{ rating: 0 }, { rating: "1" }, { rating: 5 }, {}, "not json"]) {
    const { response, saved } = await respond({ body });

    assert.equal(response.status, 400, JSON.stringify(body));
    assert.deepEqual(await response.json(), { error: INVALID_RATING_MESSAGE });
    assert.deepEqual(saved, []);
  }
});

test("feedback route saves a thumbs down for the signed-in user when they rate their answer", async () => {
  const { response, saved } = await respond({ body: { rating: -1 } });

  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { answerId: 55, rating: -1 });
  assert.deepEqual(saved, [{ answerId: 55, userId: 3, rating: -1 }]);
});

test("findAnswerForMember finds the answer only when it is the user's own in one of their courses", async () => {
  const queries = [];
  const database = {
    async query(sql, parameters) {
      queries.push({ sql, parameters });
      return { rows: [{ id: 55 }] };
    },
  };

  const answer = await findAnswerForMember(database, 3, 55);

  assert.deepEqual(answer, { answerId: 55 });
  assert.deepEqual(queries[0].parameters, [55, 3]);
  assert.match(queries[0].sql, /answers\.user_id = \$2/);
  assert.match(queries[0].sql, /course_members\.user_id = \$2/);
});

test("findAnswerForMember returns null when no row matches", async () => {
  const database = { query: async () => ({ rows: [] }) };

  assert.equal(await findAnswerForMember(database, 3, 99), null);
});

test("saveAnswerFeedback replaces the earlier rating when the same user rates again", async () => {
  const queries = [];
  const database = {
    async query(sql, parameters) {
      queries.push({ sql, parameters });
      return { rows: [] };
    },
  };

  await saveAnswerFeedback(database, 55, 3, 1);

  assert.deepEqual(queries[0].parameters, [55, 3, 1]);
  assert.match(queries[0].sql, /ON CONFLICT \(answer_id, user_id\) DO UPDATE SET rating/);
});
