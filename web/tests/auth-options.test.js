import assert from "node:assert/strict";
import { test } from "node:test";
import { buildAuthOptions } from "../lib/auth.js";

const settings = {
  secret: "s".repeat(44),
  baseUrl: "http://localhost:3000",
  googleClientId: "client-id",
  googleClientSecret: "client-secret",
};
const fakeDatabase = { query: async () => ({ rows: [] }) };

test("auth options use the configured secret when built from settings", () => {
  assert.equal(buildAuthOptions(settings, fakeDatabase).secret, settings.secret);
});

test("auth options offer Google as the only sign-in method when built from settings", () => {
  const options = buildAuthOptions(settings, fakeDatabase);

  assert.deepEqual(Object.keys(options.socialProviders), ["google"]);
  assert.equal(options.emailAndPassword, undefined);
});

test("auth options encrypt stored OAuth tokens and keep telemetry off when built from settings", () => {
  const options = buildAuthOptions(settings, fakeDatabase);

  assert.equal(options.account.encryptOAuthTokens, true);
  assert.equal(options.telemetry.enabled, false);
});

test("auth options store users, sessions and accounts in our tables when built from settings", () => {
  const options = buildAuthOptions(settings, fakeDatabase);

  assert.equal(options.user.modelName, "users");
  assert.equal(options.session.modelName, "sessions");
  assert.equal(options.account.modelName, "accounts");
  assert.equal(options.verification.modelName, "verifications");
  assert.equal(options.advanced.database.generateId, "serial");
});
