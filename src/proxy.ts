import { NextResponse, type NextRequest } from "next/server";
import { safeNext } from "./lib/auth/next-path";
import { authSecret, readSession, SESSION_COOKIE } from "./lib/auth/session";
import { clientId, engineToken, engineUrl } from "./lib/engine";

const PREFIX = "/api/cleanup";

/** Keeps the app behind the login, and forwards /api/cleanup/* to the cleanup engine with the shared secret. */
export function proxy(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  const session = readSession(authSecret(), req.cookies.get(SESSION_COOKIE)?.value);

  if (pathname === "/login") {
    return session ? NextResponse.redirect(new URL(safeNext(req.nextUrl.searchParams.get("next")), req.url)) : NextResponse.next();
  }
  if (!session) {
    if (pathname.startsWith("/api/")) {
      const message = "Log in to continue.";
      return NextResponse.json({ detail: message, error: message, login: true }, { status: 401 });
    }
    const login = new URL("/login", req.url);
    login.searchParams.set("next", pathname + search);
    return NextResponse.redirect(login);
  }
  if (!pathname.startsWith(`${PREFIX}/`)) return NextResponse.next();

  const engine = engineUrl();
  if (!engine) {
    return NextResponse.json(
      { detail: "Code cleanup is not configured on this server (ENGINE_URL is missing)." },
      { status: 503 },
    );
  }
  const token = engineToken();
  const headers = new Headers(req.headers);
  for (const h of ["cookie", "authorization", "x-engine-token", "x-upload-ticket"]) headers.delete(h);
  headers.set("x-client-id", clientId(session.userId, token));
  if (token) headers.set("x-engine-token", token);
  return NextResponse.rewrite(new URL(`${engine}/api${pathname.slice(PREFIX.length)}${search}`), { request: { headers } });
}

export const config = {
  matcher: [
    "/login", "/workspace/:path*", "/cleanup/:path*", "/library/:path*", "/doc/:path*",
    "/api/cleanup/:path*", "/api/generate", "/api/upload-ticket",
  ],
};
