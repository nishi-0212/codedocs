import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { streamCompletion } from "../src/lib/llm.ts";

const realFetch = globalThis.fetch;
const calls: { host: string; body: Record<string, unknown> }[] = [];

beforeEach(() => {
  process.env.TOGETHER_API_KEY = "t";
  process.env.GROQ_API_KEY = "g";
  calls.length = 0;
});
afterEach(() => {
  globalThis.fetch = realFetch;
  delete process.env.TOGETHER_API_KEY;
  delete process.env.GROQ_API_KEY;
});

const sse = (...parts: object[]) => new Response(parts.map((p) => `data: ${JSON.stringify(p)}\n\n`).join("") + "data: [DONE]\n\n");
const text = (content: string) => ({ choices: [{ delta: { content } }] });
const fail = (status: number, message = "nope") => Response.json({ error: { message } }, { status });

function serve(together: () => Response, groq: () => Response) {
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    const { host } = new URL(url);
    calls.push({ host, body: JSON.parse(String(init.body)) });
    return host === "api.together.ai" ? together() : groq();
  }) as typeof fetch;
}

async function run() {
  let out = "";
  for await (const t of streamCompletion({ model: "best", system: "s", user: "u", maxTokens: 100 })) out += t;
  return out;
}

test("Together answers, without its reasoning", async () => {
  serve(() => sse({ choices: [{ delta: { reasoning_content: "hmm" } }] }, text("Hello")), () => assert.fail("not needed"));
  assert.equal(await run(), "Hello");
  assert.equal(calls[0].body.model, "zai-org/GLM-5.3");
});

test("Groq takes over when Together fails", async () => {
  for (const status of [401, 402, 404, 429, 503]) {
    calls.length = 0;
    serve(() => fail(status), () => sse(text("Backup")));
    assert.equal(await run(), "Backup");
    assert.deepEqual(calls.map((c) => c.host), ["api.together.ai", "api.groq.com"]);
  }
});

test("an answer that breaks off is not started again", async () => {
  serve(() => sse(text("Half"), { error: { message: "broken" } }), () => assert.fail("would repeat text"));
  await assert.rejects(run, /broken/);
});

test("both failing names both problems", async () => {
  serve(() => fail(402), () => fail(401));
  await assert.rejects(run, /Together account has no credit left.*Groq rejected the API key/);
});
