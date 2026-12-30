// Server-side only: one-time login codes and accounts. The database is passed in, so this can be tested alone.
import { createHmac, randomInt, randomUUID, timingSafeEqual } from "node:crypto";

export type Query = (text: string, params?: unknown[]) => Promise<Record<string, unknown>[]>;

export const CODE_MINUTES = 10;
export const RESEND_SECONDS = 60;
const MAX_ATTEMPTS = 5;
// Emails per hour. These protect inboxes and the email quota; they don't limit use of the app.
const MAX_PER_EMAIL = 5;
const MAX_PER_IP = 30;

export const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS users (
     id text PRIMARY KEY,
     email text NOT NULL UNIQUE,
     created_at timestamptz NOT NULL DEFAULT now(),
     last_login_at timestamptz NOT NULL DEFAULT now())`,
  `CREATE TABLE IF NOT EXISTS login_codes (
     email text PRIMARY KEY,
     code_hash text NOT NULL,
     expires_at timestamptz NOT NULL,
     attempts integer NOT NULL DEFAULT 0)`,
  `CREATE TABLE IF NOT EXISTS login_requests (
     id text PRIMARY KEY,
     email text NOT NULL,
     ip_hash text NOT NULL,
     created_at timestamptz NOT NULL DEFAULT now())`,
];

export function normalizeEmail(value: unknown): string | null {
  const email = typeof value === "string" ? value.trim().toLowerCase() : "";
  return email.length <= 254 && /^[^\s@<>(),;:"\\[\]]+@[^\s@<>(),;:"\\[\]]+\.[^\s@<>(),;:"\\[\].]{2,}$/.test(email) ? email : null;
}

const hash = (secret: string, value: string) => createHmac("sha256", secret).update(value).digest("hex");

export type CodeRequest = { ok: true; id: string; code: string } | { ok: false; retryAfter: number };

/** Creates a code for this address. It replaces an earlier one. */
export async function requestCode(query: Query, secret: string, email: string, ip: string): Promise<CodeRequest> {
  await query("DELETE FROM login_requests WHERE created_at < now() - interval '1 day'");
  await query("DELETE FROM login_codes WHERE expires_at < now()");

  // Recorded before counting, so that parallel requests can't slip past the limit.
  const id = randomUUID();
  const ipHash = hash(secret, `ip:${ip}`);
  await query("INSERT INTO login_requests (id, email, ip_hash) VALUES ($1, $2, $3)", [id, email, ipHash]);
  const [recent] = await query(
    `SELECT count(*) FILTER (WHERE email = $1)::int AS by_email,
            count(*) FILTER (WHERE ip_hash = $2)::int AS by_ip,
            count(*) FILTER (WHERE email = $1 AND created_at > now() - make_interval(secs => ${RESEND_SECONDS}))::int AS just_now
     FROM login_requests WHERE (email = $1 OR ip_hash = $2) AND created_at > now() - interval '1 hour'`,
    [email, ipHash],
  );
  const wait = Number(recent.by_email) > MAX_PER_EMAIL || Number(recent.by_ip) > MAX_PER_IP ? 3600 : Number(recent.just_now) > 1 ? RESEND_SECONDS : 0;
  if (wait) {
    await cancelRequest(query, id);
    return { ok: false, retryAfter: wait };
  }

  const code = String(randomInt(1_000_000)).padStart(6, "0");
  await query(
    `INSERT INTO login_codes (email, code_hash, expires_at) VALUES ($1, $2, now() + make_interval(mins => ${CODE_MINUTES}))
     ON CONFLICT (email) DO UPDATE SET code_hash = excluded.code_hash, expires_at = excluded.expires_at, attempts = 0`,
    [email, hash(secret, `code:${email}:${code}`)],
  );
  return { ok: true, id, code };
}

/** Forgets a request, for example because its email could not be sent, so that it can be repeated at once. */
export async function cancelRequest(query: Query, id: string): Promise<void> {
  await query("DELETE FROM login_requests WHERE id = $1", [id]);
}

/** Checks a code and returns the account, which is created on the first login. A code works once. */
export async function verifyCode(query: Query, secret: string, email: string, code: string): Promise<{ id: string; email: string } | null> {
  // Counted in the same statement that reads the code, so parallel guesses can't exceed the limit.
  const [row] = await query(
    `UPDATE login_codes SET attempts = attempts + 1
     WHERE email = $1 AND expires_at > now() AND attempts < ${MAX_ATTEMPTS} RETURNING code_hash`,
    [email],
  );
  if (!row) return null;
  const expected = Buffer.from(String(row.code_hash));
  const given = Buffer.from(hash(secret, `code:${email}:${code}`));
  if (expected.length !== given.length || !timingSafeEqual(expected, given)) return null;
  const used = await query("DELETE FROM login_codes WHERE email = $1 AND code_hash = $2 RETURNING email", [email, row.code_hash]);
  if (!used.length) return null;
  const [user] = await query(
    `INSERT INTO users (id, email) VALUES ($1, $2)
     ON CONFLICT (email) DO UPDATE SET last_login_at = now() RETURNING id, email`,
    [randomUUID(), email],
  );
  return { id: String(user.id), email: String(user.email) };
}
