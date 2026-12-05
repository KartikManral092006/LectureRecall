import path from "node:path";

const PLACEHOLDER_PREFIX = "change-me";
const MINIMUM_SECRET_LENGTH = 32;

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
