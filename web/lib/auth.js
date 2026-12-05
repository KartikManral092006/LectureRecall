import { betterAuth } from "better-auth";
import { getDatabase } from "./database.js";
import { readAuthSettings } from "./settings.js";

const SESSION_LIFETIME_SECONDS = 60 * 60 * 24 * 7;
const SESSION_REFRESH_AFTER_SECONDS = 60 * 60 * 24;

const TIMESTAMP_FIELDS = { createdAt: "created_at", updatedAt: "updated_at" };

export function buildAuthOptions(settings, database) {
  return {
    appName: "LectureRecall",
    baseURL: settings.baseUrl,
    secret: settings.secret,
    database,
    telemetry: { enabled: false },
    advanced: {
      cookiePrefix: "lecturerecall",
      database: { generateId: "serial" },
    },
    socialProviders: {
      google: {
        clientId: settings.googleClientId,
        clientSecret: settings.googleClientSecret,
        prompt: "select_account",
        overrideUserInfoOnSignIn: true,
      },
    },
    user: {
      modelName: "users",
      fields: { emailVerified: "email_verified", image: "image_url", ...TIMESTAMP_FIELDS },
    },
    session: {
      modelName: "sessions",
      expiresIn: SESSION_LIFETIME_SECONDS,
      updateAge: SESSION_REFRESH_AFTER_SECONDS,
      fields: {
        userId: "user_id",
        expiresAt: "expires_at",
        ipAddress: "ip_address",
        userAgent: "user_agent",
        ...TIMESTAMP_FIELDS,
      },
    },
    account: {
      modelName: "accounts",
      encryptOAuthTokens: true,
      accountLinking: { updateUserInfoOnLink: true },
      fields: {
        userId: "user_id",
        accountId: "account_id",
        providerId: "provider_id",
        accessToken: "access_token",
        refreshToken: "refresh_token",
        idToken: "id_token",
        accessTokenExpiresAt: "access_token_expires_at",
        refreshTokenExpiresAt: "refresh_token_expires_at",
        ...TIMESTAMP_FIELDS,
      },
    },
    verification: {
      modelName: "verifications",
      fields: { expiresAt: "expires_at", ...TIMESTAMP_FIELDS },
    },
  };
}

export function getAuth() {
  globalThis.lectureRecallAuth ??= betterAuth(buildAuthOptions(readAuthSettings(), getDatabase()));
  return globalThis.lectureRecallAuth;
}
