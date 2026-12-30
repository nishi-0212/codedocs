// Run with: npm test (Node's built-in runner; needs Node 22.18+)
import assert from "node:assert/strict";
import { test } from "node:test";
import { inlineDiff } from "../src/lib/cleanup.ts";
import { fitSnippets, type RecentSnippet } from "../src/lib/cleanup-recents.ts";
import { clientId, engineUrl, signUploadTicket } from "../src/lib/engine.ts";
import { rateLimit } from "../src/lib/ratelimit.ts";

test("upload tickets match the engine's signature format", () => {
  // Same vector as engine/tests/test_api_security.py
  assert.equal(
    signUploadTicket("secret", 1700000000, "0123abcd"),
    "1700000000.0123abcd.4cb51b41b198b9fc32f76a3d3b826ddacb9ea0fec3ff04b99974e5f7a64108b2",
  );
});

test("client ids are stable, differ per address and hide the address", () => {
  const id = (ip: string) => clientId(new Headers({ "x-forwarded-for": `${ip}, 10.0.0.1` }), "secret");
  assert.equal(id("1.2.3.4"), id("1.2.3.4"));
  assert.notEqual(id("1.2.3.4"), id("1.2.3.5"));
  assert.match(id("1.2.3.4"), /^[0-9a-f]{24}$/);
});

test("the engine address is required outside development", () => {
  const { ENGINE_URL } = process.env;
  delete process.env.ENGINE_URL;
  assert.equal(engineUrl(), null);
  process.env.ENGINE_URL = "https://engine.example/ ";
  assert.equal(engineUrl(), "https://engine.example");
  if (ENGINE_URL === undefined) delete process.env.ENGINE_URL;
  else process.env.ENGINE_URL = ENGINE_URL;
});

test("inline diff isolates the edit and ignores unrelated lines", () => {
  assert.deepEqual(inlineDiff("total = a + b", "total = a - b"), [
    ["total = a ", "+", " b"],
    ["total = a ", "-", " b"],
  ]);
  assert.equal(inlineDiff("    return x", "    log(y)"), null);
});

test("rate limit blocks after the budget is used", () => {
  const results = Array.from({ length: 4 }, () => rateLimit("test-key", 3).ok);
  assert.deepEqual(results, [true, true, true, false]);
});

test("saved cleanups keep the newest ones that fit in browser storage", () => {
  const make = (n: number) => Array.from({ length: n }, (_, i) => ({ id: String(i), title: "x".repeat(100) }) as RecentSnippet);
  assert.equal(fitSnippets(make(50)).length, 20);
  assert.deepEqual(fitSnippets(make(5), 300).map((s) => s.id), ["0", "1"]);
});
