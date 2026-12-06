import { accessDeniedResponse, checkCourseAccess } from "./access.js";
import { lecturePagePath } from "./lectures.js";
import { MAX_QUESTION_LENGTH, SEARCH_MODES } from "./search-options.js";

export const RESULT_COUNT = 10;
export const PREVIEW_LENGTH = 220;
export const AI_API_TIMEOUT_MS = 30_000;
export const INVALID_JSON_MESSAGE = "Send the search as JSON with a question and a mode.";
export const EMPTY_QUESTION_MESSAGE = "Type a question or some words to search for.";
export const LONG_QUESTION_MESSAGE = `Questions can be at most ${MAX_QUESTION_LENGTH} characters.`;
export const UNKNOWN_MODE_MESSAGE = `Search mode must be one of: ${SEARCH_MODES.join(", ")}.`;
export const SEARCH_UNAVAILABLE_MESSAGE =
  "Search is not available right now. Please try again in a minute.";

export function parseSearchRequest(body) {
  const question = typeof body?.question === "string" ? body.question.trim() : "";
  if (!question) {
    return { ok: false, message: EMPTY_QUESTION_MESSAGE };
  }
  if (question.length > MAX_QUESTION_LENGTH) {
    return { ok: false, message: LONG_QUESTION_MESSAGE };
  }
  if (!SEARCH_MODES.includes(body.mode)) {
    return { ok: false, message: UNKNOWN_MODE_MESSAGE };
  }
  return { ok: true, question, mode: body.mode };
}

export function previewText(text, maxLength = PREVIEW_LENGTH) {
  const singleLine = text.replace(/\s+/g, " ").trim();
  if (singleLine.length <= maxLength) {
    return singleLine;
  }
  const cut = singleLine.slice(0, maxLength);
  const lastSpace = cut.lastIndexOf(" ");
  const wholeWords = lastSpace > 0 ? cut.slice(0, lastSpace) : cut;
  return `${wholeWords}…`;
}

export function searchResultFromAiApi(result) {
  return {
    chunkId: result.chunk_id,
    lectureId: result.lecture_id,
    lectureNumber: result.lecture_number,
    lectureTitle: result.lecture_title,
    startSeconds: result.start_seconds,
    endSeconds: result.end_seconds,
    preview: previewText(result.text),
    href: lecturePagePath(result.lecture_id, Math.floor(result.start_seconds)),
    scores: result.scores,
  };
}

export async function callAiApiSearch({ url, token, payload, fetchFunction = fetch }) {
  const response = await fetchFunction(new URL("/search", url), {
    method: "POST",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(AI_API_TIMEOUT_MS),
  });
  if (!response.ok) {
    throw new Error(`The AI API answered with status ${response.status}.`);
  }
  return response.json();
}

async function readJsonBody(request) {
  try {
    return await request.json();
  } catch {
    return undefined;
  }
}

async function searchOrNull(searchAiApi, payload, logError) {
  try {
    return await searchAiApi(payload);
  } catch (error) {
    logError("Search through the AI API failed:", error);
    return null;
  }
}

export async function respondToSearch({
  rawCourseId,
  request,
  getCurrentUser,
  findMembership,
  searchAiApi,
  logError = console.error,
}) {
  const access = await checkCourseAccess(rawCourseId, { getCurrentUser, findMembership });
  if (!access.allowed) {
    return accessDeniedResponse(access);
  }
  const body = await readJsonBody(request);
  if (body === undefined) {
    return Response.json({ error: INVALID_JSON_MESSAGE }, { status: 400 });
  }
  const parsed = parseSearchRequest(body);
  if (!parsed.ok) {
    return Response.json({ error: parsed.message }, { status: 400 });
  }
  const payload = {
    course_id: access.membership.courseId,
    question: parsed.question,
    mode: parsed.mode,
    k: RESULT_COUNT,
  };
  const answer = await searchOrNull(searchAiApi, payload, logError);
  if (answer === null) {
    return Response.json({ error: SEARCH_UNAVAILABLE_MESSAGE }, { status: 502 });
  }
  return Response.json(
    { mode: parsed.mode, results: answer.results.map(searchResultFromAiApi) },
    { headers: { "cache-control": "private, no-store" } },
  );
}
