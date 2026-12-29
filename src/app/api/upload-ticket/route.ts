import { clientId, clientIp, engineToken, engineUrl, signUploadTicket } from "@/lib/engine";
import { rateLimit } from "@/lib/ratelimit";

export const dynamic = "force-dynamic";

const TTL_SECONDS = 10 * 60;

/**
 * Hands out a short-lived permission to upload a project directly to the engine.
 * Direct, because hosts like Vercel cap request bodies at about 4 MB.
 */
export async function POST(req: Request) {
  const noStore = { "cache-control": "no-store" };
  const engine = engineUrl();
  if (!engine) {
    return Response.json({ detail: "Code cleanup is not configured on this server." }, { status: 503, headers: noStore });
  }
  const rl = rateLimit(`ticket:${clientIp(req.headers)}`, 20);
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
      ticket: token ? signUploadTicket(token, expires, clientId(req.headers, token)) : null,
    },
    { headers: noStore },
  );
}
