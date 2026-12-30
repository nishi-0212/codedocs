// Server-side only: the signed cookie that keeps someone logged in.
import { createHmac, timingSafeEqual } from "node:crypto";

export const SESSION_COOKIE = "cd_session";
export const SESSION_DAYS = 30;

export interface Session {
  userId: string;
  email: string;
  /** Unix time in seconds. */
  expires: number;
}

/** The signing secret, or null when the server isn't set up for logins. */
export function authSecret(): string | null {
  const secret = process.env.AUTH_SECRET?.trim() ?? "";
  if (secret.length >= 32) return secret;
  return process.env.NODE_ENV === "development" ? "local-development-only-not-a-secret" : null;
}

const sign = (secret: string, payload: string) => createHmac("sha256", secret).update(`session:${payload}`).digest("base64url");

export function createSession(secret: string, user: { id: string; email: string }, now = Date.now()): string {
  const session: Session = { userId: user.id, email: user.email, expires: Math.floor(now / 1000) + SESSION_DAYS * 86_400 };
  const payload = Buffer.from(JSON.stringify(session)).toString("base64url");
  return `${payload}.${sign(secret, payload)}`;
}

/** The session, or null if the cookie is missing, changed or expired. */
export function readSession(secret: string | null, cookie: string | undefined, now = Date.now()): Session | null {
  const [payload, signature, extra] = cookie?.split(".") ?? [];
  if (!secret || !payload || !signature || extra !== undefined) return null;
  const expected = Buffer.from(sign(secret, payload));
  const given = Buffer.from(signature);
  if (expected.length !== given.length || !timingSafeEqual(expected, given)) return null;
  try {
    const session = JSON.parse(Buffer.from(payload, "base64url").toString()) as Session;
    return session.userId && session.expires > now / 1000 ? session : null;
  } catch {
    return null;
  }
}
