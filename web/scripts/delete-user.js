import { parseArgs } from "node:util";
import { runScript, withDatabaseClient } from "../lib/database-client.js";
import { deleteUserByEmail } from "../lib/user-deletion.js";

const USAGE =
  "Usage: npm run delete-user -- --email student@example.com [--delete-questions]\n" +
  "Deletes the account, its sign-in records, course memberships and ratings. Questions stay\n" +
  "without a link to the person unless --delete-questions is given.";

async function main() {
  const { values } = parseArgs({
    options: { email: { type: "string" }, "delete-questions": { type: "boolean" } },
  });
  if (!values.email) {
    throw new Error(USAGE);
  }
  const result = await withDatabaseClient((client) =>
    deleteUserByEmail(client, {
      email: values.email,
      deleteQuestions: values["delete-questions"] === true,
    }),
  );
  if (!result.found) {
    console.log(`No account uses ${result.email}. Nothing was deleted.`);
    return;
  }
  console.log(`Deleted the account of ${result.email}.`);
  console.log(
    values["delete-questions"]
      ? `Deleted ${result.deletedQuestions} of their questions and answers.`
      : "Their questions stay, no longer linked to them.",
  );
}

runScript(main);
