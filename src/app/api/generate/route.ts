import { cookies } from "next/headers";
import { authSecret, readSession, SESSION_COOKIE } from "../../../lib/auth/session";
import { splitIntoChunks } from "../../../lib/chunk";
import { configuredProviders, LlmError, streamCompletion } from "../../../lib/llm";
import { isModel, DEFAULT_MODEL } from "../../../lib/models";
import { buildSystemPrompt, buildUserPrompt } from "../../../lib/prompts";
import { ERROR_MARKER, listFiles } from "../../../lib/protocol";
import { rateLimit } from "../../../lib/ratelimit";
import { isDocStyle } from "../../../lib/styles";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 300;

const envInt = (name: string, fallback: number) => {
  const n = Number(process.env[name]);
  return Number.isFinite(n) && n > 0 ? Math.floor(n) : fallback;
};

function json(body: unknown, status: number, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", ...headers },
  });
}

export async function POST(req: Request) {
  // ---- login + rate limit
  const session = readSession(authSecret(), (await cookies()).get(SESSION_COOKIE)?.value);
  if (!session) return json({ error: "Log in to continue.", login: true }, 401);
  const rl = rateLimit(session.userId, envInt("RATE_LIMIT_PER_MIN", 12));
  if (!rl.ok) {
    return json({ error: `Too many requests. Try again in ${rl.retryAfter}s.` }, 429, {
      "retry-after": String(rl.retryAfter),
    });
  }

  // ---- parse + validate
  let body: Record<string, unknown>;
  try {
    body = await req.json();
  } catch {
    return json({ error: "Invalid JSON body." }, 400);
  }

  const code = typeof body.code === "string" ? body.code.replace(/\r\n/g, "\n") : "";
  if (!code.trim()) return json({ error: "Paste or upload some code first." }, 400);

  const maxInput = envInt("MAX_INPUT_CHARS", 100_000);
  if (code.length > maxInput) {
    return json(
      { error: `Input is too large (${code.length.toLocaleString()} characters). The limit is ${maxInput.toLocaleString()}.` },
      413,
    );
  }

  const style = isDocStyle(body.style) ? body.style : "full";
  const model = isModel(body.model) ? body.model : DEFAULT_MODEL;
  const language =
    typeof body.language === "string" && /^[\w+#.\- ]{1,40}$/.test(body.language) ? body.language : "auto";

  if (!configuredProviders().length) {
    return json({ error: "The server is missing TOGETHER_API_KEY. Add it to the server's environment and restart." }, 500);
  }

  // ---- plan
  // Small enough for the backup too: Groq's free tier allows 8K tokens per minute.
  const chunkBase = envInt("CHUNK_CHARS", 10_000);
  const chunkChars = style === "docstrings" ? Math.min(chunkBase, 7_000) : chunkBase;
  const maxTokens = envInt("MAX_OUTPUT_TOKENS", 4000);
  const chunks = splitIntoChunks(code, chunkChars);
  const files = listFiles(code);
  const system = buildSystemPrompt(style);

  // ---- stream
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const send = (s: string) => {
        try {
          controller.enqueue(encoder.encode(s));
        } catch {
          /* client went away */
        }
      };
      try {
        for (let i = 0; i < chunks.length; i++) {
          if (req.signal.aborted) break;
          if (i > 0) send("\n\n---\n\n");
          const user = buildUserPrompt({
            code: chunks[i],
            language,
            style,
            files,
            part: i + 1,
            total: chunks.length,
          });
          for await (const delta of streamCompletion({ model, system, user, maxTokens, signal: req.signal })) {
            send(delta);
          }
        }
      } catch (e) {
        if (!req.signal.aborted) {
          const msg =
            e instanceof LlmError ? e.message : "Something went wrong while generating the documentation.";
          send(ERROR_MARKER + msg);
        }
      } finally {
        try {
          controller.close();
        } catch {
          /* already closed */
        }
      }
    },
  });

  return new Response(stream, {
    headers: {
      "content-type": "text/plain; charset=utf-8",
      "cache-control": "no-store, no-transform",
      "x-accel-buffering": "no",
    },
  });
}
