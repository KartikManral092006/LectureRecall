import pg from "pg";
import { readDatabaseUrl } from "./settings.js";

export function getDatabase() {
  globalThis.lectureRecallDatabase ??= new pg.Pool({ connectionString: readDatabaseUrl() });
  return globalThis.lectureRecallDatabase;
}

export async function withDatabaseConnection(work) {
  const connection = await getDatabase().connect();
  try {
    return await work(connection);
  } finally {
    connection.release();
  }
}
