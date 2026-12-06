import { SIGN_IN_REQUIRED_MESSAGE, parseDatabaseId } from "./access.js";
import { readJsonBody } from "./json-body.js";

export const FEEDBACK_RATINGS = [1, -1];
export const ANSWER_NOT_AVAILABLE_MESSAGE =
  "This answer does not exist, or it is not one of your answers.";
export const INVALID_RATING_MESSAGE = "Send the feedback as JSON with a rating of 1 or -1.";

export function parseFeedbackRequest(body) {
  if (!FEEDBACK_RATINGS.includes(body?.rating)) {
    return { ok: false, message: INVALID_RATING_MESSAGE };
  }
  return { ok: true, rating: body.rating };
}

export async function findAnswerForMember(database, userId, answerId) {
  const result = await database.query(
    `SELECT answers.id
       FROM answers
       JOIN course_members ON course_members.course_id = answers.course_id
      WHERE answers.id = $1 AND answers.user_id = $2 AND course_members.user_id = $2`,
    [answerId, userId],
  );
  if (result.rows.length === 0) {
    return null;
  }
  return { answerId: result.rows[0].id };
}

export async function saveAnswerFeedback(database, answerId, userId, rating) {
  await database.query(
    `INSERT INTO answer_feedback (answer_id, user_id, rating)
     VALUES ($1, $2, $3)
     ON CONFLICT (answer_id, user_id) DO UPDATE SET rating = EXCLUDED.rating, created_at = now()`,
    [answerId, userId, rating],
  );
}

export async function respondToFeedback({
  rawAnswerId,
  request,
  getCurrentUser,
  findAnswer,
  saveFeedback,
}) {
  const user = await getCurrentUser();
  if (!user) {
    return Response.json({ error: SIGN_IN_REQUIRED_MESSAGE }, { status: 401 });
  }
  const answerId = parseDatabaseId(rawAnswerId);
  const answer = answerId === null ? null : await findAnswer(user.id, answerId);
  if (answer === null) {
    return Response.json({ error: ANSWER_NOT_AVAILABLE_MESSAGE }, { status: 403 });
  }
  const parsed = parseFeedbackRequest(await readJsonBody(request));
  if (!parsed.ok) {
    return Response.json({ error: parsed.message }, { status: 400 });
  }
  await saveFeedback(answer.answerId, user.id, parsed.rating);
  return Response.json(
    { answerId: answer.answerId, rating: parsed.rating },
    { headers: { "cache-control": "private, no-store" } },
  );
}
