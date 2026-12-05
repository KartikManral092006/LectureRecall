import { parseArgs } from "node:util";
import { addCourseMember } from "../lib/courses.js";
import { runScript, withDatabaseClient } from "../lib/database-client.js";

const USAGE =
  "Usage: npm run add-member -- --course CS-OS-2026 --email student@example.com --role student";

async function main() {
  const { values } = parseArgs({
    options: { course: { type: "string" }, email: { type: "string" }, role: { type: "string" } },
  });
  if (!values.course || !values.email || !values.role) {
    throw new Error(USAGE);
  }
  const result = await withDatabaseClient((client) =>
    addCourseMember(client, { courseCode: values.course, email: values.email, role: values.role }),
  );
  console.log(`${result.email} is now a ${result.role} in ${result.course.code}.`);
  if (result.userCreated) {
    console.log("They have not signed in yet. They can sign in with Google using this email.");
  }
}

runScript(main);
