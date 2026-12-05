import { parseArgs } from "node:util";
import { createCourse } from "../lib/courses.js";
import { runScript, withDatabaseClient } from "../lib/database-client.js";

const USAGE = 'Usage: npm run create-course -- --code CS-OS-2026 --title "Operating Systems"';
const UNIQUE_VIOLATION = "23505";

async function main() {
  const { values } = parseArgs({
    options: { code: { type: "string" }, title: { type: "string" } },
  });
  if (!values.code || !values.title) {
    throw new Error(USAGE);
  }
  try {
    const course = await withDatabaseClient((client) => createCourse(client, values));
    console.log(`Created course ${course.code} (id ${course.id}): ${course.title}`);
  } catch (error) {
    if (error.code === UNIQUE_VIOLATION) {
      throw new Error(`A course with code ${values.code.toUpperCase()} already exists.`);
    }
    throw error;
  }
}

runScript(main);
