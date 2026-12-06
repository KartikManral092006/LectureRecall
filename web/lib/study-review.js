import { SIGN_IN_REQUIRED_MESSAGE, parseDatabaseId } from "./access.js";
import { readJsonBody } from "./json-body.js";

export const REVIEW_STATUSES = ["draft", "approved"];
export const MAX_HEADING_LENGTH = 200;
export const MAX_POINT_LENGTH = 1000;
export const MAX_QUESTION_LENGTH = 500;
export const MAX_OPTION_LENGTH = 300;
export const MAX_EXPLANATION_LENGTH = 500;
export const MIN_OPTIONS = 2;
export const MAX_OPTIONS = 6;
export const ITEM_NOT_AVAILABLE_MESSAGE =
  "This item does not exist, or you are not a teacher of its course.";
export const INVALID_BODY_MESSAGE = "Send the change as a JSON object.";
export const STATUS_AND_TEXT_MESSAGE = "Change either the status or the text, not both at once.";
export const INVALID_STATUS_MESSAGE = 'The status must be "draft" or "approved".';
export const INVALID_HEADING_MESSAGE = `The heading must be one line of 1 to ${MAX_HEADING_LENGTH} characters.`;
export const INVALID_POINT_MESSAGE = `The point must have 1 to ${MAX_POINT_LENGTH} characters.`;
export const INVALID_QUESTION_MESSAGE = `The question must have 1 to ${MAX_QUESTION_LENGTH} characters.`;
export const INVALID_OPTIONS_MESSAGE = `Give ${MIN_OPTIONS} to ${MAX_OPTIONS} different options of 1 to ${MAX_OPTION_LENGTH} characters each.`;
export const INVALID_CORRECT_OPTION_MESSAGE = "Mark exactly one of the options as correct.";
export const INVALID_EXPLANATION_MESSAGE = `The explanation must be one line of 1 to ${MAX_EXPLANATION_LENGTH} characters.`;

const NO_STORE = { "cache-control": "private, no-store" };

function cleanText(value, maxLength) {
  if (typeof value !== "string") {
    return null;
  }
  const text = value.trim();
  return text.length > 0 && text.length <= maxLength ? text : null;
}

function oneLineText(value, maxLength) {
  const text = cleanText(value, maxLength);
  return text !== null && !text.includes("\n") ? text : null;
}

function isPlainObject(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function refused(message) {
  return { ok: false, message };
}

function parseStatusChange(body) {
  if (Object.keys(body).length !== 1) {
    return refused(STATUS_AND_TEXT_MESSAGE);
  }
  if (!REVIEW_STATUSES.includes(body.status)) {
    return refused(INVALID_STATUS_MESSAGE);
  }
  return { ok: true, kind: "status", status: body.status };
}

export function parseNoteUpdate(body) {
  if (!isPlainObject(body)) {
    return refused(INVALID_BODY_MESSAGE);
  }
  if (Object.hasOwn(body, "status")) {
    return parseStatusChange(body);
  }
  const heading = oneLineText(body.heading, MAX_HEADING_LENGTH);
  if (heading === null) {
    return refused(INVALID_HEADING_MESSAGE);
  }
  const point = cleanText(body.point, MAX_POINT_LENGTH);
  if (point === null) {
    return refused(INVALID_POINT_MESSAGE);
  }
  return { ok: true, kind: "edit", fields: { heading, point } };
}

function normalizedOption(text) {
  return text.toLowerCase().replace(/\s+/g, " ");
}

export function parseQuizOptions(value) {
  if (!Array.isArray(value) || value.length < MIN_OPTIONS || value.length > MAX_OPTIONS) {
    return null;
  }
  const options = value.map((option) => oneLineText(option, MAX_OPTION_LENGTH));
  if (options.includes(null)) {
    return null;
  }
  const distinctOptions = new Set(options.map(normalizedOption));
  return distinctOptions.size === options.length ? options : null;
}

export function parseQuizQuestionUpdate(body) {
  if (!isPlainObject(body)) {
    return refused(INVALID_BODY_MESSAGE);
  }
  if (Object.hasOwn(body, "status")) {
    return parseStatusChange(body);
  }
  const question = cleanText(body.question, MAX_QUESTION_LENGTH);
  if (question === null) {
    return refused(INVALID_QUESTION_MESSAGE);
  }
  const options = parseQuizOptions(body.options);
  if (options === null) {
    return refused(INVALID_OPTIONS_MESSAGE);
  }
  const correctOption = body.correctOption;
  if (!Number.isInteger(correctOption) || correctOption < 0 || correctOption >= options.length) {
    return refused(INVALID_CORRECT_OPTION_MESSAGE);
  }
  const explanation = oneLineText(body.explanation, MAX_EXPLANATION_LENGTH);
  if (explanation === null) {
    return refused(INVALID_EXPLANATION_MESSAGE);
  }
  return { ok: true, kind: "edit", fields: { question, options, correctOption, explanation } };
}

function itemFromResult(result) {
  return result.rows.length === 0 ? null : { id: result.rows[0].id };
}

export async function findNoteForTeacher(database, userId, noteId) {
  const result = await database.query(
    `SELECT note_items.id
       FROM note_items
       JOIN lectures ON lectures.id = note_items.lecture_id
       JOIN course_members ON course_members.course_id = lectures.course_id
      WHERE note_items.id = $2 AND course_members.user_id = $1
        AND course_members.role = 'teacher'`,
    [userId, noteId],
  );
  return itemFromResult(result);
}

export async function findQuizQuestionForTeacher(database, userId, questionId) {
  const result = await database.query(
    `SELECT quiz_questions.id
       FROM quiz_questions
       JOIN lectures ON lectures.id = quiz_questions.lecture_id
       JOIN course_members ON course_members.course_id = lectures.course_id
      WHERE quiz_questions.id = $2 AND course_members.user_id = $1
        AND course_members.role = 'teacher'`,
    [userId, questionId],
  );
  return itemFromResult(result);
}

export async function saveNoteStatus(database, noteId, status) {
  await database.query("UPDATE note_items SET status = $2, updated_at = now() WHERE id = $1", [
    noteId,
    status,
  ]);
}

export async function saveQuizQuestionStatus(database, questionId, status) {
  await database.query("UPDATE quiz_questions SET status = $2, updated_at = now() WHERE id = $1", [
    questionId,
    status,
  ]);
}

export async function saveNoteEdit(database, noteId, userId, fields) {
  await database.query(
    `UPDATE note_items
        SET heading = $2, point = $3, updated_at = now(),
            edited_by = CASE WHEN heading IS DISTINCT FROM $2 OR point IS DISTINCT FROM $3
                             THEN $4 ELSE edited_by END
      WHERE id = $1`,
    [noteId, fields.heading, fields.point, userId],
  );
}

export async function saveQuizQuestionEdit(database, questionId, userId, fields) {
  await database.query(
    `UPDATE quiz_questions
        SET question = $2, options = $3::text[], correct_option = $4, explanation = $5,
            updated_at = now(),
            edited_by = CASE WHEN question IS DISTINCT FROM $2
                               OR options IS DISTINCT FROM $3::text[]
                               OR correct_option IS DISTINCT FROM $4
                               OR explanation IS DISTINCT FROM $5
                             THEN $6 ELSE edited_by END
      WHERE id = $1`,
    [questionId, fields.question, fields.options, fields.correctOption, fields.explanation, userId],
  );
}

export async function deleteNote(database, noteId) {
  await database.query("DELETE FROM note_items WHERE id = $1", [noteId]);
}

export async function deleteQuizQuestion(database, questionId) {
  await database.query("DELETE FROM quiz_questions WHERE id = $1", [questionId]);
}

async function findItemForSignedInTeacher({ rawItemId, getCurrentUser, findItem }) {
  const user = await getCurrentUser();
  if (!user) {
    return { refusal: Response.json({ error: SIGN_IN_REQUIRED_MESSAGE }, { status: 401 }) };
  }
  const itemId = parseDatabaseId(rawItemId);
  const item = itemId === null ? null : await findItem(user.id, itemId);
  if (item === null) {
    return { refusal: Response.json({ error: ITEM_NOT_AVAILABLE_MESSAGE }, { status: 403 }) };
  }
  return { user, item };
}

export async function respondToReviewUpdate({
  rawItemId,
  request,
  getCurrentUser,
  findItem,
  parseUpdate,
  saveStatus,
  saveEdit,
}) {
  const { refusal, user, item } = await findItemForSignedInTeacher({
    rawItemId,
    getCurrentUser,
    findItem,
  });
  if (refusal) {
    return refusal;
  }
  const update = parseUpdate(await readJsonBody(request));
  if (!update.ok) {
    return Response.json({ error: update.message }, { status: 400 });
  }
  if (update.kind === "status") {
    await saveStatus(item.id, update.status);
  } else {
    await saveEdit(item.id, user.id, update.fields);
  }
  return Response.json({ id: item.id, updated: update.kind }, { headers: NO_STORE });
}

export async function respondToReviewDelete({ rawItemId, getCurrentUser, findItem, deleteItem }) {
  const { refusal, item } = await findItemForSignedInTeacher({
    rawItemId,
    getCurrentUser,
    findItem,
  });
  if (refusal) {
    return refusal;
  }
  await deleteItem(item.id);
  return Response.json({ id: item.id, deleted: true }, { headers: NO_STORE });
}
