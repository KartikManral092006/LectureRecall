import { accessDeniedResponse, canReviewNotesAndQuizzes, checkLectureAccess } from "./access.js";
import { readJsonBody } from "./json-body.js";

export const GENERATION_JOB_KINDS = ["generate_notes", "generate_quiz"];
export const NOT_A_TEACHER_MESSAGE =
  "Only a teacher of this course can generate and review notes and quizzes.";
export const LECTURE_NOT_READY_MESSAGE =
  "Notes and a quiz can be generated once the lecture is searchable.";
export const SHARING_NOT_CONFIRMED_MESSAGE =
  "Confirm that the lecturer agreed to sending this transcript to the AI provider.";

export const GENERATION_JOB_LABELS = { generate_notes: "Notes", generate_quiz: "Quiz" };

export function describeGenerationJob(job) {
  if (job === null) {
    return "Not generated yet";
  }
  if (job.status === "done") {
    return "Done";
  }
  if (job.status === "failed") {
    return `Failed after ${job.attempts} attempts`;
  }
  if (job.status === "running") {
    return `Generating (attempt ${job.attempts} of ${job.maxAttempts})`;
  }
  if (job.attempts > 0) {
    return `Waiting to retry (attempt ${job.attempts} of ${job.maxAttempts} failed)`;
  }
  return "Waiting for the worker";
}

export async function enqueueGenerationJobs(database, lectureId) {
  const queuedKinds = [];
  for (const kind of GENERATION_JOB_KINDS) {
    const result = await database.query(
      `INSERT INTO jobs (kind, lecture_id) VALUES ($1, $2)
       ON CONFLICT (lecture_id, kind) WHERE status IN ('queued', 'running') DO NOTHING
       RETURNING kind`,
      [kind, lectureId],
    );
    queuedKinds.push(...result.rows.map((row) => row.kind));
  }
  return queuedKinds;
}

export async function listGenerationJobs(database, lectureId) {
  const result = await database.query(
    `SELECT DISTINCT ON (kind) kind, status, attempts, max_attempts, last_error
       FROM jobs
      WHERE lecture_id = $1 AND kind = ANY($2::text[])
      ORDER BY kind, id DESC`,
    [lectureId, GENERATION_JOB_KINDS],
  );
  return result.rows.map((row) => ({
    kind: row.kind,
    status: row.status,
    attempts: row.attempts,
    maxAttempts: row.max_attempts,
    lastError: row.last_error,
  }));
}

function generationRefusal(access, body) {
  if (!canReviewNotesAndQuizzes(access.membership)) {
    return Response.json({ error: NOT_A_TEACHER_MESSAGE }, { status: 403 });
  }
  if (access.lecture.status !== "indexed") {
    return Response.json({ error: LECTURE_NOT_READY_MESSAGE }, { status: 409 });
  }
  if (body?.confirmTranscriptSharing !== true) {
    return Response.json({ error: SHARING_NOT_CONFIRMED_MESSAGE }, { status: 400 });
  }
  return null;
}

export async function respondToGenerate({
  rawLectureId,
  request,
  getCurrentUser,
  findLectureForMember,
  enqueueJobs,
  startProcessing = async () => ({ started: false }),
}) {
  const access = await checkLectureAccess(rawLectureId, { getCurrentUser, findLectureForMember });
  if (!access.allowed) {
    return accessDeniedResponse(access);
  }
  const refusal = generationRefusal(access, await readJsonBody(request));
  if (refusal !== null) {
    return refusal;
  }
  const queuedKinds = await enqueueJobs(access.lecture.id);
  if (queuedKinds.length > 0) {
    await startProcessing();
  }
  return Response.json(
    { queuedKinds },
    { status: 202, headers: { "cache-control": "private, no-store" } },
  );
}
