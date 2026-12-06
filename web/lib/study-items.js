export const APPROVED_ONLY = ["approved"];
export const DRAFTS_AND_APPROVED = ["draft", "approved"];

function noteFromRow(row) {
  return {
    id: row.id,
    position: row.position,
    heading: row.heading,
    point: row.point,
    startSeconds: row.start_seconds,
    status: row.status,
    edited: row.edited_by !== null,
  };
}

function quizQuestionFromRow(row) {
  return {
    id: row.id,
    position: row.position,
    question: row.question,
    options: row.options,
    correctOption: row.correct_option,
    explanation: row.explanation,
    startSeconds: row.start_seconds,
    status: row.status,
    edited: row.edited_by !== null,
  };
}

export async function listNotes(database, lectureId, statuses) {
  const result = await database.query(
    `SELECT id, position, heading, point, start_seconds, status, edited_by
       FROM note_items
      WHERE lecture_id = $1 AND status = ANY($2::text[])
      ORDER BY position`,
    [lectureId, statuses],
  );
  return result.rows.map(noteFromRow);
}

export async function listQuizQuestions(database, lectureId, statuses) {
  const result = await database.query(
    `SELECT id, position, question, options, correct_option, explanation, start_seconds,
            status, edited_by
       FROM quiz_questions
      WHERE lecture_id = $1 AND status = ANY($2::text[])
      ORDER BY position`,
    [lectureId, statuses],
  );
  return result.rows.map(quizQuestionFromRow);
}

export function groupNotesByHeading(notes) {
  const groups = [];
  for (const note of notes) {
    const lastGroup = groups.at(-1);
    if (lastGroup && lastGroup.heading === note.heading) {
      lastGroup.notes.push(note);
    } else {
      groups.push({ heading: note.heading, notes: [note] });
    }
  }
  return groups;
}

export function scoreQuiz(questions, chosenOptions) {
  const correct = questions.filter(
    (question) => chosenOptions[question.id] === question.correctOption,
  ).length;
  return { correct, total: questions.length };
}

export function countEdited(items) {
  return items.filter((item) => item.edited).length;
}

export function countApproved(items) {
  return items.filter((item) => item.status === "approved").length;
}
