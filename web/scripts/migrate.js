import path from "node:path";
import { runScript, withDatabaseClient } from "../lib/database-client.js";
import { runMigrations } from "../lib/migrations.js";

const migrationsDirectory = path.resolve(import.meta.dirname, "../../database/migrations");

async function main() {
  const appliedFileNames = await withDatabaseClient((client) =>
    runMigrations({ client, migrationsDirectory, environment: process.env, log: console.log }),
  );
  console.log(
    appliedFileNames.length === 0
      ? "Database is up to date. No migrations applied."
      : `Applied ${appliedFileNames.length} migration(s).`,
  );
}

runScript(main);
