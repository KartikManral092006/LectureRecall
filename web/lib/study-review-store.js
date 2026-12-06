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
