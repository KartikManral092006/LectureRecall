import { accessDeniedResponse, checkCourseAccess } from "./access.js";
import { callAiApiOrNull, postToAiApi } from "./ai-api.js";
import { readJsonBody } from "./json-body.js";
import { lecturePagePath } from "./lectures.js";
import { LONG_QUESTION_MESSAGE, searchResultFromAiApi } from "./search.js";
import { MAX_QUESTION_LENGTH } from "./search-options.js";
import { formatDuration } from "./time.js";

export const ANSWER_TIMEOUT_MS = 90_000;
export const INVALID_QUESTION_JSON_MESSAGE = "Send the question as JSON with a question field.";
export const EMPTY_ASK_MESSAGE = "Type a question to ask.";
export const ANSWER_UNAVAILABLE_MESSAGE =
  "Answers are not available right now. Please try again in a minute.";
export const NOT_COVERED_MESSAGE = "This is not covered in these lectures.";
export const NO_ANSWER_MESSAGES = {
  user_daily_limit:
    "You have asked as many questions as allowed in 24 hours, so no answer was generated.",
  global_daily_limit:
    "The class has used all generated answers for the last 24 hours, so no answer was generated.",
  llm_not_configured: "Generated answers are switched off, so no answer was generated.",
  llm_unavailable: "The answer service is not responding, so no answer was generated.",
  invalid_citations:
    "No answer could be written with a lecture citation for every sentence, so none is shown.",
};

const CITATION_MARKER_PATTERN = /\[(\d+)\]/g;

export function parseAnswerRequest(body) {
  const question = typeof body?.question === "string" ? body.question.trim() : "";
  if (!question) {
    return { ok: false, message: EMPTY_ASK_MESSAGE };
  }
  if (question.length > MAX_QUESTION_LENGTH) {
    return { ok: false, message: LONG_QUESTION_MESSAGE };
  }
  return { ok: true, question };
}

export function answerMessage(status, reason) {
  if (status === "answered") {
    return "";
  }
  if (status === "not_covered") {
    return NOT_COVERED_MESSAGE;
  }
  return NO_ANSWER_MESSAGES[reason] ?? NO_ANSWER_MESSAGES.llm_unavailable;
}

export function citationLabel(lectureNumber, startSeconds) {
  return `Lecture ${lectureNumber}, ${formatDuration(startSeconds)}`;
}

function citationFromAiApi(citation) {
  return {
    number: citation.number,
    label: citationLabel(citation.lecture_number, citation.start_seconds),
    lectureTitle: citation.lecture_title,
    href: lecturePagePath(citation.lecture_id, Math.floor(citation.start_seconds)),
  };
}

export function answerTextParts(text, citations) {
  const citationsByNumber = new Map(citations.map((citation) => [citation.number, citation]));
  const parts = [];
  let position = 0;
  for (const match of text.matchAll(CITATION_MARKER_PATTERN)) {
    if (match.index > position) {
      parts.push({ type: "text", text: text.slice(position, match.index) });
    }
    const citation = citationsByNumber.get(Number(match[1]));
    if (citation) {
      parts.push({ type: "citation", citation });
    }
    position = match.index + match[0].length;
  }
  if (position < text.length) {
    parts.push({ type: "text", text: text.slice(position) });
  }
  return parts;
}

export function answerFromAiApi(answer) {
  const citations = answer.citations.map(citationFromAiApi);
  return {
    answerId: answer.answer_id,
    status: answer.status,
    message: answerMessage(answer.status, answer.reason),
    parts: answer.answer_text ? answerTextParts(answer.answer_text, citations) : [],
    results: answer.results.map(searchResultFromAiApi),
    cached: answer.cached,
  };
}

export async function callAiApiAnswer({ url, token, payload, fetchFunction = fetch }) {
  return postToAiApi({
    url,
    token,
    path: "/answer",
    payload,
    timeoutMs: ANSWER_TIMEOUT_MS,
    fetchFunction,
  });
}

export async function respondToAnswer({
  rawCourseId,
  request,
  getCurrentUser,
  findMembership,
  answerAiApi,
  logError = console.error,
}) {
  const access = await checkCourseAccess(rawCourseId, { getCurrentUser, findMembership });
  if (!access.allowed) {
    return accessDeniedResponse(access);
  }
  const body = await readJsonBody(request);
  if (body === undefined) {
    return Response.json({ error: INVALID_QUESTION_JSON_MESSAGE }, { status: 400 });
  }
  const parsed = parseAnswerRequest(body);
  if (!parsed.ok) {
    return Response.json({ error: parsed.message }, { status: 400 });
  }
  const payload = {
    course_id: access.membership.courseId,
    user_id: access.user.id,
    question: parsed.question,
  };
  const answer = await callAiApiOrNull(answerAiApi, payload, logError, "Answering failed:");
  if (answer === null) {
    return Response.json({ error: ANSWER_UNAVAILABLE_MESSAGE }, { status: 502 });
  }
  return Response.json(answerFromAiApi(answer), {
    headers: { "cache-control": "private, no-store" },
  });
}
