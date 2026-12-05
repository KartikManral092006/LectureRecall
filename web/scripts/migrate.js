import path from "node:path";
import pg from "pg";
import { runMigrations } from "../lib/migrations.js";

const migrationsDirectory = path.resolve(import.meta.dirname, "../../database/migrations");

async function main() {
  const databaseUrl = process.env.DATABASE_URL;
  if (!databaseUrl) {
    throw new Error("DATABASE_URL is not set. Copy web/.env.example to web/.env.local.");
  }
  const client = new pg.Client({ connectionString: databaseUrl });
  await client.connect();
  try {
    const appliedFileNames = await runMigrations({
      client,
      migrationsDirectory,
      log: console.log,
    });
    console.log(
      appliedFileNames.length === 0
        ? "Database is up to date. No migrations applied."
        : `Applied ${appliedFileNames.length} migration(s).`,
    );
  } finally {
    await client.end();
  }
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
