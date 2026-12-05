import assert from "node:assert/strict";
import { mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { findPendingMigrations, orderMigrationFiles, runMigrations } from "../lib/migrations.js";

class FakeDatabaseClient {
  constructor() {
    this.appliedNames = [];
    this.uncommittedNames = [];
    this.executedSql = [];
    this.lockHeld = false;
  }

  async query(sql, parameters = []) {
    if (sql.startsWith("SELECT pg_advisory_lock")) {
      this.lockHeld = true;
    } else if (sql.startsWith("SELECT pg_advisory_unlock")) {
      this.lockHeld = false;
    } else if (sql === "SELECT name FROM schema_migrations") {
      return { rows: this.appliedNames.map((name) => ({ name })) };
    } else if (sql.startsWith("INSERT INTO schema_migrations")) {
      this.uncommittedNames.push(parameters[0]);
    } else if (sql === "COMMIT") {
      this.appliedNames.push(...this.uncommittedNames);
      this.uncommittedNames = [];
    } else if (sql === "ROLLBACK") {
      this.uncommittedNames = [];
    } else if (sql.includes("BROKEN")) {
      throw new Error("syntax error at BROKEN");
    } else {
      this.executedSql.push(sql.trim());
    }
    return { rows: [] };
  }
}

async function createMigrationsDirectory(filesByName) {
  const directory = await mkdtemp(path.join(tmpdir(), "migrations-"));
  for (const [fileName, sql] of Object.entries(filesByName)) {
    await writeFile(path.join(directory, fileName), sql);
  }
  return directory;
}

function ignoreLog() {}

test("orders migration files by number when numbers have different lengths", () => {
  const ordered = orderMigrationFiles(["010_ten.sql", "002_two.sql", "1_one.sql"]);

  assert.deepEqual(ordered, ["1_one.sql", "002_two.sql", "010_ten.sql"]);
});

test("ignores files that are not sql when ordering migrations", () => {
  const ordered = orderMigrationFiles([".gitkeep", "README.md", "001_first.sql"]);

  assert.deepEqual(ordered, ["001_first.sql"]);
});

test("refuses sql files that do not follow the naming rule", () => {
  assert.throws(
    () => orderMigrationFiles(["001_first.sql", "add-users.sql"]),
    /named like 001_description\.sql: add-users\.sql/,
  );
});

test("refuses two migration files with the same number", () => {
  assert.throws(
    () => orderMigrationFiles(["002_users.sql", "002_courses.sql"]),
    /share the number 2/,
  );
});

test("finds only migrations that were not applied yet, keeping their order", () => {
  const pending = findPendingMigrations(
    ["001_first.sql", "002_second.sql", "003_third.sql"],
    ["001_first.sql"],
  );

  assert.deepEqual(pending, ["002_second.sql", "003_third.sql"]);
});

test("applies pending migrations in order and records each one", async () => {
  const directory = await createMigrationsDirectory({
    "002_second.sql": "SELECT 2;",
    "001_first.sql": "SELECT 1;",
  });
  const client = new FakeDatabaseClient();

  const applied = await runMigrations({ client, migrationsDirectory: directory, log: ignoreLog });

  assert.deepEqual(applied, ["001_first.sql", "002_second.sql"]);
  assert.deepEqual(client.appliedNames, ["001_first.sql", "002_second.sql"]);
});

test("applies nothing when run a second time", async () => {
  const directory = await createMigrationsDirectory({ "001_first.sql": "SELECT 1;" });
  const client = new FakeDatabaseClient();
  await runMigrations({ client, migrationsDirectory: directory, log: ignoreLog });

  const appliedOnSecondRun = await runMigrations({
    client,
    migrationsDirectory: directory,
    log: ignoreLog,
  });

  assert.deepEqual(appliedOnSecondRun, []);
  assert.deepEqual(client.appliedNames, ["001_first.sql"]);
  assert.equal(client.executedSql.filter((sql) => sql === "SELECT 1;").length, 1);
});

test("does not record a failed migration and keeps the ones before it", async () => {
  const directory = await createMigrationsDirectory({
    "001_first.sql": "SELECT 1;",
    "002_broken.sql": "BROKEN SQL;",
  });
  const client = new FakeDatabaseClient();

  await assert.rejects(
    runMigrations({ client, migrationsDirectory: directory, log: ignoreLog }),
    /Migration 002_broken\.sql failed/,
  );
  assert.deepEqual(client.appliedNames, ["001_first.sql"]);
});

test("releases the migration lock when a migration fails", async () => {
  const directory = await createMigrationsDirectory({ "001_broken.sql": "BROKEN SQL;" });
  const client = new FakeDatabaseClient();

  await assert.rejects(runMigrations({ client, migrationsDirectory: directory, log: ignoreLog }));

  assert.equal(client.lockHeld, false);
});
