import assert from "node:assert/strict";
import path from "node:path";
import { test } from "node:test";
import {
  readAdminEmails,
  readAiApiSettings,
  readAuthSettings,
  readDatabaseUrl,
  readPrivacyContactEmail,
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

test("readAuthSettings refuses instead of using a default when the secret is missing", () => {
  const environment = { ...validEnvironment, BETTER_AUTH_SECRET: "" };

  assert.throws(() => readAuthSettings(environment), /BETTER_AUTH_SECRET is not set/);
});

test("readAuthSettings refuses the secret when it is short", () => {
  const environment = { ...validEnvironment, BETTER_AUTH_SECRET: "too-short" };

  assert.throws(() => readAuthSettings(environment), /at least 32 characters/);
});

test("readAuthSettings refuses the Google credentials when they are placeholders", () => {
  const environment = { ...validEnvironment, GOOGLE_CLIENT_ID: "change-me" };

  assert.throws(() => readAuthSettings(environment), /GOOGLE_CLIENT_ID is not set/);
});

test("readDatabaseUrl names the variable when it is missing", () => {
  assert.throws(() => readDatabaseUrl({}), /DATABASE_URL is not set/);
});

test("readStorageRoot returns an absolute path when the folder is relative", () => {
  assert.equal(readStorageRoot({ STORAGE_ROOT: "../storage" }), path.resolve("../storage"));
});

test("readStorageRoot names the variable when it is missing", () => {
  assert.throws(() => readStorageRoot({}), /STORAGE_ROOT is not set/);
});

test("readAiApiSettings returns the internal API address and token when both are set", () => {
  const environment = { AI_API_URL: "http://127.0.0.1:8010", INTERNAL_API_TOKEN: "t".repeat(64) };

  assert.deepEqual(readAiApiSettings(environment), {
    url: "http://127.0.0.1:8010",
    token: "t".repeat(64),
  });
});

test("readAiApiSettings refuses the token when it is a placeholder", () => {
  const environment = {
    AI_API_URL: "http://127.0.0.1:8010",
    INTERNAL_API_TOKEN: "change-me-same-value-as-in-root-env",
  };

  assert.throws(() => readAiApiSettings(environment), /INTERNAL_API_TOKEN is not set/);
});

test("readAiApiSettings refuses the token when it is short", () => {
  const environment = { AI_API_URL: "http://127.0.0.1:8010", INTERNAL_API_TOKEN: "short" };

  assert.throws(() => readAiApiSettings(environment), /at least 32 characters/);
});

test("readPrivacyContactEmail returns the address when it is set and null when it is not", () => {
  assert.equal(
    readPrivacyContactEmail({ PRIVACY_CONTACT_EMAIL: " owner@example.com " }),
    "owner@example.com",
  );
  assert.equal(readPrivacyContactEmail({}), null);
  assert.equal(readPrivacyContactEmail({ PRIVACY_CONTACT_EMAIL: "change-me" }), null);
});

test("readAdminEmails returns lowercase emails when several are listed", () => {
  const environment = { ADMIN_EMAILS: " Owner@Example.com, second@example.com ,," };

  assert.deepEqual(readAdminEmails(environment), ["owner@example.com", "second@example.com"]);
});

test("readAdminEmails returns no one when the setting is missing or a placeholder", () => {
  assert.deepEqual(readAdminEmails({}), []);
  assert.deepEqual(readAdminEmails({ ADMIN_EMAILS: "change-me" }), []);
});
