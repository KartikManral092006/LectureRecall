import { readdir, readFile } from "node:fs/promises";
import path from "node:path";

const MIGRATION_FILE_PATTERN = /^(\d+)_[a-z0-9_]+\.sql$/;
const MIGRATIONS_ADVISORY_LOCK_KEY = 520_040_001;
const PLACEHOLDER_PATTERN = /\{\{\s*([A-Z_]+)\s*\}\}/g;
const MAXIMUM_EMBEDDING_DIMENSIONS = 2000;

const CREATE_MIGRATIONS_TABLE = `
  CREATE TABLE IF NOT EXISTS schema_migrations (
    name text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
  )
`;

function migrationNumber(fileName) {
  return Number(fileName.match(MIGRATION_FILE_PATTERN)[1]);
}

function findDuplicateNumbers(fileNames) {
  const seenNumbers = new Set();
  const duplicateNumbers = new Set();
  for (const fileName of fileNames) {
    const number = migrationNumber(fileName);
    if (seenNumbers.has(number)) {
      duplicateNumbers.add(number);
    }
    seenNumbers.add(number);
  }
  return [...duplicateNumbers];
}

export function orderMigrationFiles(fileNames) {
  const sqlFileNames = fileNames.filter((fileName) => fileName.endsWith(".sql"));
  const badlyNamed = sqlFileNames.filter((fileName) => !MIGRATION_FILE_PATTERN.test(fileName));
  if (badlyNamed.length > 0) {
    throw new Error(
      `Migration files must be named like 001_description.sql: ${badlyNamed.join(", ")}`,
    );
  }
  const duplicateNumbers = findDuplicateNumbers(sqlFileNames);
  if (duplicateNumbers.length > 0) {
    throw new Error(`Two migration files share the number ${duplicateNumbers.join(", ")}`);
  }
  return [...sqlFileNames].sort(
    (first, second) => migrationNumber(first) - migrationNumber(second),
  );
}

export function findPendingMigrations(orderedFileNames, appliedNames) {
  const applied = new Set(appliedNames);
  return orderedFileNames.filter((fileName) => !applied.has(fileName));
}

async function readAppliedMigrationNames(client) {
  const result = await client.query("SELECT name FROM schema_migrations");
  return result.rows.map((row) => row.name);
}

async function applyMigration(client, fileName, sql) {
  await client.query("BEGIN");
  try {
    await client.query(sql);
    await client.query("INSERT INTO schema_migrations (name) VALUES ($1)", [fileName]);
    await client.query("COMMIT");
  } catch (error) {
    await client.query("ROLLBACK");
    throw new Error(`Migration ${fileName} failed: ${error.message}`, { cause: error });
  }
}

function readEmbeddingDimensions(environment) {
  const rawValue = (environment.EMBEDDING_DIMENSIONS ?? "").trim();
  const dimensions = Number(rawValue);
  if (!/^\d+$/.test(rawValue) || dimensions < 1 || dimensions > MAXIMUM_EMBEDDING_DIMENSIONS) {
    throw new Error(
      `EMBEDDING_DIMENSIONS must be a whole number from 1 to ${MAXIMUM_EMBEDDING_DIMENSIONS}, ` +
        `got "${rawValue}".`,
    );
  }
  return String(dimensions);
}

const PLACEHOLDER_READERS = { EMBEDDING_DIMENSIONS: readEmbeddingDimensions };

export function fillPlaceholders(sql, environment) {
  return sql.replace(PLACEHOLDER_PATTERN, (placeholder, name) => {
    if (!Object.hasOwn(PLACEHOLDER_READERS, name)) {
      throw new Error(`Unknown placeholder ${placeholder} in a migration.`);
    }
    return PLACEHOLDER_READERS[name](environment);
  });
}

async function readPendingMigrations(migrationsDirectory, pendingFileNames, environment) {
  const pendingMigrations = [];
  for (const fileName of pendingFileNames) {
    const rawSql = await readFile(path.join(migrationsDirectory, fileName), "utf8");
    pendingMigrations.push({ fileName, sql: fillPlaceholders(rawSql, environment) });
  }
  return pendingMigrations;
}

async function applyPendingMigrations(client, migrationsDirectory, environment, log) {
  await client.query(CREATE_MIGRATIONS_TABLE);
  const orderedFileNames = orderMigrationFiles(await readdir(migrationsDirectory));
  const appliedNames = await readAppliedMigrationNames(client);
  const pendingFileNames = findPendingMigrations(orderedFileNames, appliedNames);
  const pendingMigrations = await readPendingMigrations(
    migrationsDirectory,
    pendingFileNames,
    environment,
  );
  for (const { fileName, sql } of pendingMigrations) {
    await applyMigration(client, fileName, sql);
    log(`applied ${fileName}`);
  }
  return pendingFileNames;
}

export async function runMigrations({ client, migrationsDirectory, environment, log }) {
  await client.query("SELECT pg_advisory_lock($1)", [MIGRATIONS_ADVISORY_LOCK_KEY]);
  try {
    return await applyPendingMigrations(client, migrationsDirectory, environment, log);
  } finally {
    await client.query("SELECT pg_advisory_unlock($1)", [MIGRATIONS_ADVISORY_LOCK_KEY]);
  }
}
