import path from "node:path";

const PLACEHOLDER_PREFIX = "change-me";
const MINIMUM_SECRET_LENGTH = 32;
const MINIMUM_TOKEN_LENGTH = 32;

export function readRequiredSetting(environment, name) {
  const value = (environment[name] ?? "").trim();
  if (!value || value.startsWith(PLACEHOLDER_PREFIX)) {
    throw new Error(`${name} is not set. Copy web/.env.example to web/.env.local and fill it in.`);
  }
  return value;
}

export function readDatabaseUrl(environment = process.env) {
  return readRequiredSetting(environment, "DATABASE_URL");
}

export function readStorageRoot(environment = process.env) {
  return path.resolve(readRequiredSetting(environment, "STORAGE_ROOT"));
}

export function readAiApiSettings(environment = process.env) {
  const token = readRequiredSetting(environment, "INTERNAL_API_TOKEN");
  if (token.length < MINIMUM_TOKEN_LENGTH) {
    throw new Error(
      `INTERNAL_API_TOKEN must be at least ${MINIMUM_TOKEN_LENGTH} characters ` +
        "and the same as in the root .env.",
    );
  }
  return { url: readRequiredSetting(environment, "AI_API_URL"), token };
}

export function readAuthSettings(environment = process.env) {
  const secret = readRequiredSetting(environment, "BETTER_AUTH_SECRET");
  if (secret.length < MINIMUM_SECRET_LENGTH) {
    throw new Error(
      `BETTER_AUTH_SECRET must be at least ${MINIMUM_SECRET_LENGTH} characters. ` +
        "Generate one with: openssl rand -base64 32",
    );
  }
  return {
    secret,
    baseUrl: readRequiredSetting(environment, "BETTER_AUTH_URL"),
    googleClientId: readRequiredSetting(environment, "GOOGLE_CLIENT_ID"),
    googleClientSecret: readRequiredSetting(environment, "GOOGLE_CLIENT_SECRET"),
  };
}

export function readPrivacyContactEmail(environment = process.env) {
  const value = (environment.PRIVACY_CONTACT_EMAIL ?? "").trim();
  if (!value || value.startsWith(PLACEHOLDER_PREFIX)) {
    return null;
  }
  return value;
}

export function readAdminEmails(environment = process.env) {
  const value = (environment.ADMIN_EMAILS ?? "").trim();
  if (!value || value.startsWith(PLACEHOLDER_PREFIX)) {
    return [];
  }
  return value
    .split(",")
    .map((email) => email.trim().toLowerCase())
    .filter((email) => email !== "");
}

function isQueueMessagesAddress(value) {
  let address;
  try {
    address = new URL(value);
  } catch {
    return false;
  }
  return (
    address.protocol === "https:" && address.pathname.endsWith("/messages") && address.search !== ""
  );
}

export function readProcessingQueueUrl(environment = process.env) {
  const value = (environment.PROCESSING_QUEUE_URL ?? "").trim();
  if (!value || value.startsWith(PLACEHOLDER_PREFIX)) {
    return null;
  }
  if (!isQueueMessagesAddress(value)) {
    throw new Error(
      "PROCESSING_QUEUE_URL must be a queue messages address with a SAS token, like " +
        "https://<account>.queue.core.windows.net/<queue>/messages?sv=...",
    );
  }
  return value;
}
