// Server-side only: how the web app talks to the cleanup engine (see /engine).
import { createHmac } from "node:crypto";

/** Base URL of the engine, or null when it isn't configured. */
export function engineUrl(): string | null {
  const url = process.env.ENGINE_URL?.trim().replace(/\/+$/, "");
  if (url) return url;
  return process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000" : null;
}

export function engineToken(): string {
  return process.env.CLEANUP_ENGINE_TOKEN?.trim() ?? "";
}

export function clientIp(headers: Headers): string {
  return headers.get("x-forwarded-for")?.split(",")[0]?.trim() || headers.get("x-real-ip") || "local";
}

/** Stable pseudonymous id used for the engine's per-client rate limits. Raw IPs are not forwarded. */
export function clientId(headers: Headers, secret: string): string {
  return createHmac("sha256", secret || "local").update(clientIp(headers)).digest("hex").slice(0, 24);
}

/** Must match sign_ticket() in engine/cleanup_agent/security.py. */
export function signUploadTicket(secret: string, expires: number, client: string): string {
  const sig = createHmac("sha256", secret).update(`upload:${expires}:${client}`).digest("hex");
  return `${expires}.${client}.${sig}`;
}
