// Server-side only: small helpers shared by the login endpoints.
import { databaseUrl } from "./db";
import { emailConfigured } from "./email";
import { authSecret } from "./session";

export function reply(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return Response.json(body, { status, headers: { "cache-control": "no-store", ...headers } });
}

/** Names of the settings that are missing, for the server log. */
function missingSettings(): string[] {
  return [
    !authSecret() && "AUTH_SECRET (at least 32 characters)",
    !databaseUrl() && process.env.NODE_ENV !== "development" && "DATABASE_URL",
    !emailConfigured() && "BREVO_API_KEY and BREVO_SENDER_EMAIL",
  ].filter((x): x is string => Boolean(x));
}

/** Refuses requests that other websites make, and says so when logins aren't set up. */
export function precheck(req: Request): Response | null {
  if (req.headers.get("sec-fetch-site") === "cross-site") return reply({ error: "Not allowed." }, 403);
  const missing = missingSettings();
  if (!missing.length) return null;
  console.error(`Logins are not set up. Missing: ${missing.join(", ")}`);
  return reply({ error: "Logging in isn't set up on this server yet." }, 503);
}
