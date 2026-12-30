import { cookies } from "next/headers";
import { normalizeEmail, verifyCode } from "@/lib/auth/codes";
import { database } from "@/lib/auth/db";
import { precheck, reply } from "@/lib/auth/http";
import { authSecret, createSession, SESSION_COOKIE, SESSION_DAYS } from "@/lib/auth/session";

/** Exchanges a login code for a session cookie. */
export async function POST(req: Request) {
  const refused = precheck(req);
  if (refused) return refused;
  const body = (await req.json().catch(() => null)) as { email?: unknown; code?: unknown } | null;
  const email = normalizeEmail(body?.email);
  const code = typeof body?.code === "string" ? body.code.replace(/\s/g, "") : "";
  if (!email || !/^\d{6}$/.test(code)) return reply({ error: "Enter the 6-digit code from the email." }, 400);
  try {
    const user = await verifyCode(await database(), authSecret()!, email, code);
    if (!user) return reply({ error: "That code is wrong or has expired. Check it, or ask for a new one." }, 401);
    (await cookies()).set(SESSION_COOKIE, createSession(authSecret()!, user), {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "lax",
      path: "/",
      maxAge: SESSION_DAYS * 86_400,
    });
    return reply({ email: user.email });
  } catch (e) {
    console.error("Could not check a login code:", (e as Error).message);
    return reply({ error: "Something went wrong. Try again in a moment." }, 500);
  }
}
