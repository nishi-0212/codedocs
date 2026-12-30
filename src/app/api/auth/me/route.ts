import { cookies } from "next/headers";
import { reply } from "@/lib/auth/http";
import { authSecret, readSession, SESSION_COOKIE } from "@/lib/auth/session";

export async function GET() {
  const session = readSession(authSecret(), (await cookies()).get(SESSION_COOKIE)?.value);
  return reply({ email: session?.email ?? null });
}
