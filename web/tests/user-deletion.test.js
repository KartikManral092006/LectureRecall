import assert from "node:assert/strict";
import { test } from "node:test";
import { deleteUserByEmail } from "../lib/user-deletion.js";

function recordingDatabase({ userRows, failOn = null }) {
  const statements = [];
  return {
    statements,
    async query(sql, parameters) {
      statements.push({ sql, parameters });
      if (failOn !== null && sql.startsWith(failOn)) {
        throw new Error("database went away");
      }
      if (sql.startsWith("SELECT id FROM users")) {
        return { rows: userRows };
      }
      if (sql.startsWith("DELETE FROM answers")) {
        return { rows: [], rowCount: 4 };
      }
      return { rows: [], rowCount: 1 };
    },
  };
}

function sqlOf(database) {
  return database.statements.map((statement) => statement.sql.split(" WHERE")[0]);
}

test("deleteUserByEmail deletes only the user row when questions are kept", async () => {
  const database = recordingDatabase({ userRows: [{ id: 9 }] });

  const result = await deleteUserByEmail(database, {
    email: " Student@Example.com ",
    deleteQuestions: false,
  });

  assert.deepEqual(result, { email: "student@example.com", found: true, deletedQuestions: 0 });
  assert.deepEqual(sqlOf(database), [
    "BEGIN",
    "SELECT id FROM users",
    "DELETE FROM users",
    "COMMIT",
  ]);
  assert.deepEqual(database.statements[1].parameters, ["student@example.com"]);
  assert.deepEqual(database.statements[2].parameters, [9]);
});

test("deleteUserByEmail deletes the questions first when asked to", async () => {
  const database = recordingDatabase({ userRows: [{ id: 9 }] });

  const result = await deleteUserByEmail(database, {
    email: "student@example.com",
    deleteQuestions: true,
  });

  assert.equal(result.deletedQuestions, 4);
  assert.deepEqual(sqlOf(database), [
    "BEGIN",
    "SELECT id FROM users",
    "DELETE FROM answers",
    "DELETE FROM users",
    "COMMIT",
  ]);
});

test("deleteUserByEmail changes nothing when no account uses the email", async () => {
  const database = recordingDatabase({ userRows: [] });

  const result = await deleteUserByEmail(database, {
    email: "nobody@example.com",
    deleteQuestions: true,
  });

  assert.deepEqual(result, { email: "nobody@example.com", found: false, deletedQuestions: 0 });
  assert.deepEqual(sqlOf(database), ["BEGIN", "SELECT id FROM users", "ROLLBACK"]);
});

test("deleteUserByEmail rolls back when a delete fails", async () => {
  const database = recordingDatabase({ userRows: [{ id: 9 }], failOn: "DELETE FROM users" });

  await assert.rejects(
    deleteUserByEmail(database, { email: "student@example.com", deleteQuestions: false }),
    /database went away/,
  );
  assert.equal(sqlOf(database).at(-1), "ROLLBACK");
});

test("deleteUserByEmail refuses the request when the email is not valid", async () => {
  const database = recordingDatabase({ userRows: [] });

  await assert.rejects(
    deleteUserByEmail(database, { email: "not-an-email", deleteQuestions: false }),
    /not a valid email address/,
  );
  assert.deepEqual(database.statements, []);
});
