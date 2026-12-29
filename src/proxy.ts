import { NextResponse, type NextRequest } from "next/server";
import { clientId, engineToken, engineUrl } from "./lib/engine";

const PREFIX = "/api/cleanup";

/** Forwards /api/cleanup/* to the cleanup engine and adds the shared secret. */
export function proxy(req: NextRequest) {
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
  headers.set("x-client-id", clientId(req.headers, token));
  if (token) headers.set("x-engine-token", token);

  const { pathname, search } = req.nextUrl;
  return NextResponse.rewrite(new URL(`${engine}/api${pathname.slice(PREFIX.length)}${search}`), { request: { headers } });
}

export const config = { matcher: "/api/cleanup/:path*" };
