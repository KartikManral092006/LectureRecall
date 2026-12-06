import assert from "node:assert/strict";
import { test } from "node:test";
import { SIGN_IN_REQUIRED_MESSAGE } from "../lib/access.js";
import {
  ITEM_NOT_AVAILABLE_MESSAGE,
  respondToReviewDelete,
  respondToReviewUpdate,
} from "../lib/study-review.js";
import {
  findNoteForTeacher,
  findQuizQuestionForTeacher,
  saveNoteEdit,
  saveQuizQuestionEdit,
} from "../lib/study-review-store.js";
import {
  INVALID_BODY_MESSAGE,
  INVALID_CORRECT_OPTION_MESSAGE,
  INVALID_EXPLANATION_MESSAGE,
  INVALID_HEADING_MESSAGE,
  INVALID_OPTIONS_MESSAGE,
  INVALID_POINT_MESSAGE,
  INVALID_QUESTION_MESSAGE,
  INVALID_STATUS_MESSAGE,
  STATUS_AND_TEXT_MESSAGE,
  parseNoteUpdate,
  parseQuizQuestionUpdate,
} from "../lib/study-review-updates.js";

const teacher = { id: 3, name: "Asha", email: "asha@example.com" };
const student = { id: 4, name: "Ravi", email: "ravi@example.com" };
const TEACHER_ITEMS = { "3:40": { id: 40 } };

function patchRequest(body) {
  const text = typeof body === "string" ? body : JSON.stringify(body);
  return new Request("http://localhost:3000/api/notes/40", {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: text,
  });
}

function fakeReview({ user, rawItemId = "40" }) {
  const calls = { lookups: [], statuses: [], edits: [], deletions: [] };
  const dependencies = {
    rawItemId,
    getCurrentUser: async () => user,
    findItem: async (userId, itemId) => {
      calls.lookups.push({ userId, itemId });
      return TEACHER_ITEMS[`${userId}:${itemId}`] ?? null;
    },
    saveStatus: async (itemId, status) => calls.statuses.push({ itemId, status }),
    saveEdit: async (itemId, userId, fields) => calls.edits.push({ itemId, userId, fields }),
    deleteItem: async (itemId) => calls.deletions.push(itemId),
  };
  return { calls, dependencies };
}

async function update({ user = teacher, rawItemId, body = { status: "approved" } } = {}) {
  const { calls, dependencies } = fakeReview({ user, rawItemId });
  const response = await respondToReviewUpdate({
    ...dependencies,
    request: patchRequest(body),
    parseUpdate: parseNoteUpdate,
  });
  return { response, calls };
}

async function remove({ user = teacher, rawItemId } = {}) {
  const { calls, dependencies } = fakeReview({ user, rawItemId });
  const response = await respondToReviewDelete(dependencies);
  return { response, calls };
}

function nothingChanged(calls) {
  return calls.statuses.length + calls.edits.length + calls.deletions.length === 0;
}

test("review update returns 401 without looking anything up when signed out", async () => {
  const { response, calls } = await update({ user: null });

  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { error: SIGN_IN_REQUIRED_MESSAGE });
  assert.deepEqual(calls.lookups, []);
  assert.ok(nothingChanged(calls));
});

test("review update returns 403 and changes nothing when a student approves an item", async () => {
  const { response, calls } = await update({ user: student });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: ITEM_NOT_AVAILABLE_MESSAGE });
  assert.deepEqual(calls.lookups, [{ userId: 4, itemId: 40 }]);
  assert.ok(nothingChanged(calls));
});

test("review update returns 403 without querying when the item id is malformed", async () => {
  const { response, calls } = await update({ rawItemId: "40 OR 1=1" });

  assert.equal(response.status, 403);
  assert.deepEqual(calls.lookups, []);
  assert.ok(nothingChanged(calls));
});

test("review update returns 403 when the item is in a course the teacher does not teach", async () => {
  const { response, calls } = await update({ rawItemId: "41" });

  assert.equal(response.status, 403);
  assert.ok(nothingChanged(calls));
});

test("review update approves an item when a teacher of its course asks", async () => {
  const { response, calls } = await update({ body: { status: "approved" } });

  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { id: 40, updated: "status" });
  assert.deepEqual(calls.statuses, [{ itemId: 40, status: "approved" }]);
  assert.deepEqual(calls.edits, []);
});

test("review update saves an edit with the teacher's user id when a teacher edits", async () => {
  const { response, calls } = await update({
    body: { heading: " Semaphores ", point: "A counter." },
  });

  assert.equal(response.status, 200);
  assert.deepEqual(calls.edits, [
    { itemId: 40, userId: 3, fields: { heading: "Semaphores", point: "A counter." } },
  ]);
  assert.deepEqual(calls.statuses, []);
});

test("review update returns 400 and changes nothing when the body is not a valid change", async () => {
  const bodies = [
    { status: "approved", point: "A counter." },
    { status: "published" },
    "not json",
    [{ status: "approved" }],
  ];
  for (const body of bodies) {
    const { response, calls } = await update({ body });

    assert.equal(response.status, 400, JSON.stringify(body));
    assert.ok(nothingChanged(calls));
  }
});

test("review delete returns 401 when signed out and 403 for a student", async () => {
  const signedOut = await remove({ user: null });
  const asStudent = await remove({ user: student });

  assert.equal(signedOut.response.status, 401);
  assert.equal(asStudent.response.status, 403);
  assert.deepEqual(signedOut.calls.deletions, []);
  assert.deepEqual(asStudent.calls.deletions, []);
});

test("review delete deletes the item when a teacher of its course asks", async () => {
  const { response, calls } = await remove();

  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { id: 40, deleted: true });
  assert.deepEqual(calls.deletions, [40]);
});

function recordingDatabase(rows = []) {
  const queries = [];
  return {
    queries,
    async query(sql, parameters) {
      queries.push({ sql, parameters });
      return { rows };
    },
  };
}

test("teacher lookups find an item only when the user is a teacher of its course", async () => {
  for (const findItem of [findNoteForTeacher, findQuizQuestionForTeacher]) {
    const database = recordingDatabase([{ id: 40 }]);

    const item = await findItem(database, 3, 40);

    assert.deepEqual(item, { id: 40 });
    assert.deepEqual(database.queries[0].parameters, [3, 40]);
    assert.match(database.queries[0].sql, /course_members\.user_id = \$1/);
    assert.match(database.queries[0].sql, /course_members\.role = 'teacher'/);
  }
});

test("teacher lookups return null when no row matches", async () => {
  assert.equal(await findNoteForTeacher(recordingDatabase(), 4, 40), null);
  assert.equal(await findQuizQuestionForTeacher(recordingDatabase(), 4, 40), null);
});

test("saving an edit sends SQL that sets edited_by only when a field changed", async () => {
  const noteDatabase = recordingDatabase();
  const quizDatabase = recordingDatabase();
  const quizFields = { question: "Q?", options: ["A", "B"], correctOption: 1, explanation: "B." };

  await saveNoteEdit(noteDatabase, 40, 3, { heading: "H", point: "P" });
  await saveQuizQuestionEdit(quizDatabase, 41, 3, quizFields);

  assert.deepEqual(noteDatabase.queries[0].parameters, [40, "H", "P", 3]);
  assert.match(noteDatabase.queries[0].sql, /edited_by = CASE WHEN heading IS DISTINCT FROM \$2/);
  assert.deepEqual(quizDatabase.queries[0].parameters, [41, "Q?", ["A", "B"], 1, "B.", 3]);
  assert.match(quizDatabase.queries[0].sql, /OR options IS DISTINCT FROM \$3::text\[\]/);
});

test("parseNoteUpdate accepts the change when it is a status change or an edit", () => {
  assert.deepEqual(parseNoteUpdate({ status: "draft" }), {
    ok: true,
    kind: "status",
    status: "draft",
  });
  assert.deepEqual(parseNoteUpdate({ heading: "Deadlock", point: "Four conditions.\nAll hold." }), {
    ok: true,
    kind: "edit",
    fields: { heading: "Deadlock", point: "Four conditions.\nAll hold." },
  });
});

test("parseNoteUpdate refuses a change when its fields are missing or malformed", () => {
  const cases = [
    [null, INVALID_BODY_MESSAGE],
    [{ status: "approved", heading: "H" }, STATUS_AND_TEXT_MESSAGE],
    [{ status: "deleted" }, INVALID_STATUS_MESSAGE],
    [{ heading: "Two\nlines", point: "P" }, INVALID_HEADING_MESSAGE],
    [{ heading: "H", point: "   " }, INVALID_POINT_MESSAGE],
    [{ heading: "H", point: "x".repeat(1001) }, INVALID_POINT_MESSAGE],
  ];
  for (const [body, message] of cases) {
    assert.deepEqual(parseNoteUpdate(body), { ok: false, message }, JSON.stringify(body));
  }
});

const validQuizEdit = {
  question: "What does round robin use?",
  options: ["A time quantum", "Priorities"],
  correctOption: 0,
  explanation: "Each process gets one quantum in turn.",
};

test("parseQuizQuestionUpdate accepts an edit when exactly one option is correct", () => {
  assert.deepEqual(parseQuizQuestionUpdate({ ...validQuizEdit, options: [" A ", "B", "C"] }), {
    ok: true,
    kind: "edit",
    fields: { ...validQuizEdit, options: ["A", "B", "C"] },
  });
});

test("parseQuizQuestionUpdate refuses the options when they are duplicate, too few or too many", () => {
  const optionLists = [
    ["A time quantum", "a  time QUANTUM"],
    ["Only one"],
    ["1", "2", "3", "4", "5", "6", "7"],
    ["A", ""],
    "A, B",
  ];
  for (const options of optionLists) {
    assert.deepEqual(
      parseQuizQuestionUpdate({ ...validQuizEdit, options }),
      { ok: false, message: INVALID_OPTIONS_MESSAGE },
      JSON.stringify(options),
    );
  }
});

test("parseQuizQuestionUpdate refuses the correct option when it is not one of the options", () => {
  for (const correctOption of [2, -1, 0.5, "0", null]) {
    assert.deepEqual(
      parseQuizQuestionUpdate({ ...validQuizEdit, correctOption }),
      { ok: false, message: INVALID_CORRECT_OPTION_MESSAGE },
      String(correctOption),
    );
  }
});

test("parseQuizQuestionUpdate refuses the edit when the question is missing or the explanation spans lines", () => {
  assert.deepEqual(parseQuizQuestionUpdate({ ...validQuizEdit, question: "" }), {
    ok: false,
    message: INVALID_QUESTION_MESSAGE,
  });
  assert.deepEqual(parseQuizQuestionUpdate({ ...validQuizEdit, explanation: "One.\nTwo." }), {
    ok: false,
    message: INVALID_EXPLANATION_MESSAGE,
  });
});
