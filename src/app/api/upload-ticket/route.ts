import { cookies } from "next/headers";
import { authSecret, readSession, SESSION_COOKIE } from "@/lib/auth/session";
import { clientId, engineToken, engineUrl, signUploadTicket } from "@/lib/engine";
import { rateLimit } from "@/lib/ratelimit";

export const dynamic = "force-dynamic";

const TTL_SECONDS = 10 * 60;

/**
 * Hands out a short-lived permission to upload a project directly to the engine.
 * Direct, because hosts like Vercel cap request bodies at about 4 MB.
 */
export async function POST() {
  const noStore = { "cache-control": "no-store" };
  const session = readSession(authSecret(), (await cookies()).get(SESSION_COOKIE)?.value);
  if (!session) return Response.json({ detail: "Log in to continue.", login: true }, { status: 401, headers: noStore });
  const engine = engineUrl();
  if (!engine) {
    return Response.json({ detail: "Code cleanup is not configured on this server." }, { status: 503, headers: noStore });
  }
  const rl = rateLimit(`ticket:${session.userId}`, 20);
  if (!rl.ok) {
    return Response.json(
      { detail: `Too many requests. Try again in ${rl.retryAfter}s.` },
      { status: 429, headers: { ...noStore, "retry-after": String(rl.retryAfter) } },
    );
  }
  const token = engineToken();
  const expires = Math.floor(Date.now() / 1000) + TTL_SECONDS;
  return Response.json(
    {
      url: `${process.env.ENGINE_PUBLIC_URL?.trim().replace(/\/+$/, "") || engine}/api/upload`,
      ticket: token ? signUploadTicket(token, expires, clientId(session.userId, token)) : null,
    },
    { headers: noStore },
  );
}
