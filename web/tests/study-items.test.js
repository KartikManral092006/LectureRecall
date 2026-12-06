import assert from "node:assert/strict";
import { test } from "node:test";
import {
  APPROVED_ONLY,
  DRAFTS_AND_APPROVED,
  countApproved,
  countEdited,
  groupNotesByHeading,
  listNotes,
  listQuizQuestions,
  scoreQuiz,
} from "../lib/study-items.js";

function recordingDatabase(rows) {
  const queries = [];
  return {
    queries,
    async query(sql, parameters) {
      queries.push({ sql, parameters });
      return { rows };
    },
  };
}

const noteRow = {
  id: 5,
  position: 0,
  heading: "Semaphores",
  point: "A semaphore is a counter.",
  start_seconds: 40,
  status: "approved",
  edited_by: null,
};

test("listNotes asks only for approved notes when given APPROVED_ONLY", async () => {
  const database = recordingDatabase([noteRow]);

  const notes = await listNotes(database, 12, APPROVED_ONLY);

  assert.deepEqual(database.queries[0].parameters, [12, ["approved"]]);
  assert.match(database.queries[0].sql, /status = ANY\(\$2::text\[\]\)/);
  assert.deepEqual(notes, [
    {
      id: 5,
      position: 0,
      heading: "Semaphores",
      point: "A semaphore is a counter.",
      startSeconds: 40,
      status: "approved",
      edited: false,
    },
  ]);
});

test("listQuizQuestions returns drafts too when the review page asks for them", async () => {
  const database = recordingDatabase([
    {
      id: 9,
      position: 0,
      question: "What does SJF pick?",
      options: ["Shortest burst", "Longest burst"],
      correct_option: 0,
      explanation: "SJF picks the shortest burst.",
      start_seconds: 80,
      status: "draft",
      edited_by: 3,
    },
  ]);

  const questions = await listQuizQuestions(database, 12, DRAFTS_AND_APPROVED);

  assert.deepEqual(database.queries[0].parameters, [12, ["draft", "approved"]]);
  assert.equal(questions[0].correctOption, 0);
  assert.deepEqual(questions[0].options, ["Shortest burst", "Longest burst"]);
  assert.equal(questions[0].edited, true);
});

test("groupNotesByHeading keeps lecture order and starts a group when the heading changes", () => {
  const notes = [
    { id: 1, heading: "Processes" },
    { id: 2, heading: "Processes" },
    { id: 3, heading: "Threads" },
    { id: 4, heading: "Processes" },
  ];

  const groups = groupNotesByHeading(notes);

  assert.deepEqual(
    groups.map((group) => [group.heading, group.notes.map((note) => note.id)]),
    [
      ["Processes", [1, 2]],
      ["Threads", [3]],
      ["Processes", [4]],
    ],
  );
  assert.deepEqual(groupNotesByHeading([]), []);
});

test("scoreQuiz counts a question as not correct when it is unanswered", () => {
  const questions = [
    { id: 1, correctOption: 0 },
    { id: 2, correctOption: 2 },
    { id: 3, correctOption: 1 },
  ];

  assert.deepEqual(scoreQuiz(questions, { 1: 0, 2: 1 }), { correct: 1, total: 3 });
  assert.deepEqual(scoreQuiz(questions, { 1: 0, 2: 2, 3: 1 }), { correct: 3, total: 3 });
});

test("countEdited and countApproved count review results when given a mix of items", () => {
  const items = [
    { status: "approved", edited: true },
    { status: "draft", edited: false },
    { status: "approved", edited: false },
  ];

  assert.equal(countEdited(items), 1);
  assert.equal(countApproved(items), 2);
});
