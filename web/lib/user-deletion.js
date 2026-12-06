import { normalizeEmail } from "./courses.js";

async function deleteUserRows(database, userId, deleteQuestions) {
  let deletedQuestions = 0;
  if (deleteQuestions) {
    const deleted = await database.query("DELETE FROM answers WHERE user_id = $1", [userId]);
    deletedQuestions = deleted.rowCount;
  }
  await database.query("DELETE FROM users WHERE id = $1", [userId]);
  return deletedQuestions;
}

export async function deleteUserByEmail(database, { email, deleteQuestions }) {
  const normalizedEmail = normalizeEmail(email);
  await database.query("BEGIN");
  try {
    const found = await database.query("SELECT id FROM users WHERE email = $1 FOR UPDATE", [
      normalizedEmail,
    ]);
    if (found.rows.length === 0) {
      await database.query("ROLLBACK");
      return { email: normalizedEmail, found: false, deletedQuestions: 0 };
    }
    const deletedQuestions = await deleteUserRows(database, found.rows[0].id, deleteQuestions);
    await database.query("COMMIT");
    return { email: normalizedEmail, found: true, deletedQuestions };
  } catch (error) {
    await database.query("ROLLBACK");
    throw error;
  }
}
