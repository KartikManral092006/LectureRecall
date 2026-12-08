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

const JOB_RESOURCE_ID_PATTERN =
  /^\/subscriptions\/[^/]+\/resourceGroups\/[^/]+\/providers\/Microsoft\.App\/jobs\/[^/]+$/;

export function readWorkerJobResourceId(environment = process.env) {
  const value = (environment.WORKER_JOB_RESOURCE_ID ?? "").trim();
  if (!value || value.startsWith(PLACEHOLDER_PREFIX)) {
    return null;
  }
  if (!JOB_RESOURCE_ID_PATTERN.test(value)) {
    throw new Error(
      "WORKER_JOB_RESOURCE_ID must be an Azure job id like " +
        "/subscriptions/<id>/resourceGroups/<group>/providers/Microsoft.App/jobs/<name>.",
    );
  }
  return value;
}
