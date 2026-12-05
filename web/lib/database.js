import pg from "pg";
import { readDatabaseUrl } from "./settings.js";

export function getDatabase() {
  globalThis.lectureRecallDatabase ??= new pg.Pool({ connectionString: readDatabaseUrl() });
  return globalThis.lectureRecallDatabase;
}
