export const REVIEW_STATUSES = ["draft", "approved"];
export const MAX_HEADING_LENGTH = 200;
export const MAX_POINT_LENGTH = 1000;
export const MAX_QUIZ_QUESTION_LENGTH = 500;
export const MAX_OPTION_LENGTH = 300;
export const MAX_EXPLANATION_LENGTH = 500;
export const MIN_OPTIONS = 2;
export const MAX_OPTIONS = 6;
export const INVALID_BODY_MESSAGE = "Send the change as a JSON object.";
export const STATUS_AND_TEXT_MESSAGE = "Change either the status or the text, not both at once.";
export const INVALID_STATUS_MESSAGE = 'The status must be "draft" or "approved".';
export const INVALID_HEADING_MESSAGE = `The heading must be one line of 1 to ${MAX_HEADING_LENGTH} characters.`;
export const INVALID_POINT_MESSAGE = `The point must have 1 to ${MAX_POINT_LENGTH} characters.`;
export const INVALID_QUESTION_MESSAGE = `The question must have 1 to ${MAX_QUIZ_QUESTION_LENGTH} characters.`;
export const INVALID_OPTIONS_MESSAGE = `Give ${MIN_OPTIONS} to ${MAX_OPTIONS} different options of 1 to ${MAX_OPTION_LENGTH} characters each.`;
export const INVALID_CORRECT_OPTION_MESSAGE = "Mark exactly one of the options as correct.";
export const INVALID_EXPLANATION_MESSAGE = `The explanation must be one line of 1 to ${MAX_EXPLANATION_LENGTH} characters.`;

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
  const question = cleanText(body.question, MAX_QUIZ_QUESTION_LENGTH);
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
