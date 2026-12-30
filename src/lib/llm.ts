// Minimal streaming client for OpenAI-compatible chat APIs: Together first, Groq as the backup.
// No SDK needed: one fetch call and an SSE parser.
import { providerModel, type Provider } from "./models.ts";

const PROVIDERS = {
  together: { label: "Together", keyEnv: "TOGETHER_API_KEY", urlEnv: "TOGETHER_BASE_URL", url: "https://api.together.ai/v1" },
  groq: { label: "Groq", keyEnv: "GROQ_API_KEY", urlEnv: "GROQ_BASE_URL", url: "https://api.groq.com/openai/v1" },
} as const;

/** Providers with a key, in the order they are tried. */
export function configuredProviders(): Provider[] {
  return (["together", "groq"] as const).filter((p) => process.env[PROVIDERS[p].keyEnv]?.trim());
}

export class LlmError extends Error {
  status: number;
  constructor(message: string, status = 500) {
    super(message);
    this.name = "LlmError";
    this.status = status;
  }
}

export interface StreamOptions {
  /** A quality level from models.ts. */
  model: string;
  system: string;
  user: string;
  maxTokens: number;
  signal?: AbortSignal;
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new DOMException("Aborted", "AbortError"));
    const t = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(t);
      reject(new DOMException("Aborted", "AbortError"));
    };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

async function toError(res: Response, provider: Provider, model: string): Promise<LlmError> {
  const { label, keyEnv } = PROVIDERS[provider];
  let detail = "";
  try {
    const text = await res.text();
    try {
      detail = JSON.parse(text)?.error?.message ?? text;
    } catch {
      detail = text;
    }
  } catch {
    /* ignore */
  }
  detail = String(detail).slice(0, 300);

  const modelGone = () =>
    new LlmError(
      `Model "${model}" is not available on ${label} (it may have been retired). Pick the other quality level, or update src/lib/models.ts.`,
      502,
    );

  switch (res.status) {
    case 401:
      return new LlmError(`${label} rejected the API key. Check ${keyEnv} in your environment.`, 502);
    case 402:
      return new LlmError(`The ${label} account has no credit left.`, 502);
    case 404:
      return modelGone();
    case 400:
      if (/decommission|no longer supported|deprecated|does not exist/i.test(detail)) return modelGone();
      return new LlmError(`${label} rejected the request: ${detail || "bad request"}`, 502);
    case 413:
      return new LlmError("This input is too large for the selected model. Try a smaller file or set a smaller CHUNK_CHARS.", 413);
    case 429:
      return new LlmError(
        `${label} rate limit reached. Wait a few seconds and try again.`,
        429,
      );
    default:
      return new LlmError(`${label} returned ${res.status}${detail ? `: ${detail}` : ""}`, 502);
  }
}

/** Streams an answer. If a provider fails before it has written anything, the next one is asked. */
export async function* streamCompletion(opts: StreamOptions): AsyncGenerator<string> {
  const providers = configuredProviders();
  let problem: LlmError | null = null;
  for (const [i, provider] of providers.entries()) {
    let started = false;
    try {
      for await (const text of streamFrom(provider, opts, i === providers.length - 1)) {
        started = true;
        yield text;
      }
      if (started) return;
      throw new LlmError(`${PROVIDERS[provider].label} returned an empty answer.`, 502);
    } catch (e) {
      if (started || !(e instanceof LlmError)) throw e;
      console.warn(`${PROVIDERS[provider].label} failed: ${e.message}`);
      problem = problem ? new LlmError(`${problem.message} The backup failed too: ${e.message}`, e.status) : e;
    }
  }
  throw problem ?? new LlmError("No AI provider is configured on this server.", 500);
}

async function* streamFrom(provider: Provider, opts: StreamOptions, last: boolean): AsyncGenerator<string> {
  const { label, keyEnv, urlEnv, url } = PROVIDERS[provider];
  const key = process.env[keyEnv]?.trim();
  const base = (process.env[urlEnv] || url).replace(/\/+$/, "");
  const model = providerModel(opts.model, provider);

  const payload: Record<string, unknown> = {
    model,
    stream: true,
    temperature: 0.2,
    // Together counts the model's reasoning towards the limit, so leave room for it.
    max_tokens: provider === "together" ? opts.maxTokens + 8000 : opts.maxTokens,
    messages: [
      { role: "system", content: opts.system },
      { role: "user", content: opts.user },
    ],
  };
  // Keep the reasoning short so the first words arrive quickly. It isn't part of `content`, so it is never shown.
  payload.reasoning_effort = "low";
  if (provider === "groq") payload.include_reasoning = false;

  let res: Response;
  for (let attempt = 0; ; attempt++) {
    try {
      res = await fetch(`${base}/chat/completions`, {
        method: "POST",
        headers: { "content-type": "application/json", authorization: `Bearer ${key}` },
        body: JSON.stringify(payload),
        signal: opts.signal,
      });
    } catch (e) {
      if ((e as Error)?.name === "AbortError") throw e;
      throw new LlmError(`Could not reach ${label}.`, 502);
    }
    if (res.status === 400 && payload.reasoning_effort) {
      const text = await res.clone().text().catch(() => "");
      if (/reasoning/i.test(text)) {
        delete payload.reasoning_effort; // not every model has this setting
        continue;
      }
    }
    if (res.status === 429) {
      const ra = parseFloat(res.headers.get("retry-after") ?? "");
      const waitSec = Number.isFinite(ra) && ra > 0 ? ra : 6 * (attempt + 1);
      // Only wait out short limits. Long waits would hit the host's request time limit
      // and show up as an opaque 504, so fail fast with a clear message instead.
      if (last && attempt < 2 && waitSec <= 12) {
        await res.body?.cancel().catch(() => {});
        await sleep(waitSec * 1000, opts.signal);
        continue;
      }
      await res.body?.cancel().catch(() => {});
      throw new LlmError(
        `${label}'s rate limit was reached. Wait about ${Math.ceil(waitSec)} seconds and try again.`,
        429,
      );
    }
    break;
  }

  if (!res.ok) throw await toError(res, provider, model);
  if (!res.body) throw new LlmError(`${label} returned an empty response.`, 502);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });

      let nl: number;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (!line.startsWith("data:")) continue;
        const data = line.slice(5).trim();
        if (data === "[DONE]") return;

        let json: { choices?: { delta?: { content?: string } }[]; error?: { message?: string } };
        try {
          json = JSON.parse(data);
        } catch {
          continue;
        }
        if (json.error) throw new LlmError(json.error.message ?? `${label} stream error`, 502);
        const text = json.choices?.[0]?.delta?.content;
        if (text) yield text;
      }
    }
  } finally {
    reader.releaseLock?.();
  }
}
