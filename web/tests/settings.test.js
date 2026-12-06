import assert from "node:assert/strict";
import path from "node:path";
import { test } from "node:test";
import {
  readAiApiSettings,
  readAuthSettings,
  readDatabaseUrl,
  readStorageRoot,
} from "../lib/settings.js";

const validEnvironment = {
  BETTER_AUTH_SECRET: "s".repeat(44),
  BETTER_AUTH_URL: "http://localhost:3000",
  GOOGLE_CLIENT_ID: "client-id.apps.googleusercontent.com",
  GOOGLE_CLIENT_SECRET: "client-secret",
};

test("readAuthSettings returns every value when all are set", () => {
  assert.deepEqual(readAuthSettings(validEnvironment), {
    secret: "s".repeat(44),
    baseUrl: "http://localhost:3000",
    googleClientId: "client-id.apps.googleusercontent.com",
    googleClientSecret: "client-secret",
  });
});

test("readAuthSettings refuses a missing secret instead of using a default", () => {
  const environment = { ...validEnvironment, BETTER_AUTH_SECRET: "" };

  assert.throws(() => readAuthSettings(environment), /BETTER_AUTH_SECRET is not set/);
});

test("readAuthSettings refuses a short secret", () => {
  const environment = { ...validEnvironment, BETTER_AUTH_SECRET: "too-short" };

  assert.throws(() => readAuthSettings(environment), /at least 32 characters/);
});

test("readAuthSettings refuses placeholder Google credentials", () => {
  const environment = { ...validEnvironment, GOOGLE_CLIENT_ID: "change-me" };

  assert.throws(() => readAuthSettings(environment), /GOOGLE_CLIENT_ID is not set/);
});

test("readDatabaseUrl names the missing variable", () => {
  assert.throws(() => readDatabaseUrl({}), /DATABASE_URL is not set/);
});

test("readStorageRoot turns a relative folder into an absolute path", () => {
  assert.equal(readStorageRoot({ STORAGE_ROOT: "../storage" }), path.resolve("../storage"));
});

test("readStorageRoot names the missing variable", () => {
  assert.throws(() => readStorageRoot({}), /STORAGE_ROOT is not set/);
});

test("readAiApiSettings returns the internal API address and token", () => {
  const environment = { AI_API_URL: "http://127.0.0.1:8010", INTERNAL_API_TOKEN: "t".repeat(64) };

  assert.deepEqual(readAiApiSettings(environment), {
    url: "http://127.0.0.1:8010",
    token: "t".repeat(64),
  });
});

test("readAiApiSettings refuses a placeholder token", () => {
  const environment = {
    AI_API_URL: "http://127.0.0.1:8010",
    INTERNAL_API_TOKEN: "change-me-same-value-as-in-root-env",
  };

  assert.throws(() => readAiApiSettings(environment), /INTERNAL_API_TOKEN is not set/);
});

test("readAiApiSettings refuses a short token", () => {
  const environment = { AI_API_URL: "http://127.0.0.1:8010", INTERNAL_API_TOKEN: "short" };

  assert.throws(() => readAiApiSettings(environment), /at least 32 characters/);
});
