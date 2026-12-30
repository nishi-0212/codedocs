import { cancelRequest, normalizeEmail, requestCode, RESEND_SECONDS } from "@/lib/auth/codes";
import { database } from "@/lib/auth/db";
import { sendLoginCode } from "@/lib/auth/email";
import { precheck, reply } from "@/lib/auth/http";
import { authSecret } from "@/lib/auth/session";
import { clientIp } from "@/lib/engine";

/** Emails a one-time login code. */
export async function POST(req: Request) {
  const refused = precheck(req);
  if (refused) return refused;
  const body = (await req.json().catch(() => null)) as { email?: unknown } | null;
  const email = normalizeEmail(body?.email);
  if (!email) return reply({ error: "Enter a valid email address." }, 400);
  try {
    const query = await database();
    const request = await requestCode(query, authSecret()!, email, clientIp(req.headers));
    if (!request.ok) {
      const wait = request.retryAfter > 60 ? "Try again in about an hour." : "Wait a minute before asking for another one.";
      return reply({ error: `Too many codes requested. ${wait}` }, 429, { "retry-after": String(request.retryAfter) });
    }
    try {
      await sendLoginCode(email, request.code);
    } catch (e) {
      console.error("Could not send a login code:", (e as Error).message);
      await cancelRequest(query, request.id);
      return reply({ error: "The email couldn't be sent. Try again in a moment." }, 502);
    }
    return reply({ email, resendAfter: RESEND_SECONDS });
  } catch (e) {
    console.error("Could not create a login code:", (e as Error).message);
    return reply({ error: "Something went wrong. Try again in a moment." }, 500);
  }
}
