import assert from "node:assert/strict";
import { after, beforeEach, test } from "node:test";
import { PGlite } from "@electric-sql/pglite";
import { cancelRequest, normalizeEmail, requestCode, SCHEMA, verifyCode, type Query } from "../src/lib/auth/codes.ts";
import { safeNext } from "../src/lib/auth/next-path.ts";
import { createSession, readSession } from "../src/lib/auth/session.ts";

const SECRET = "s".repeat(40);
const db = new PGlite();
const query: Query = async (text, params = []) => (await db.query<Record<string, unknown>>(text, params)).rows;
for (const statement of SCHEMA) await query(statement);
after(() => db.close());
beforeEach(async () => {
  for (const table of ["users", "login_codes", "login_requests"]) await query(`DELETE FROM ${table}`);
});

async function code(email: string, ip = "1.1.1.1") {
  const r = await requestCode(query, SECRET, email, ip);
  assert.ok(r.ok);
  return r.code;
}
const wrong = (c: string) => String((Number(c) + 1) % 1_000_000).padStart(6, "0");
/** Lets the resend pause pass. */
const later = () => query("UPDATE login_requests SET created_at = created_at - interval '2 minutes'");

test("a code logs in once and keeps the same account", async () => {
  const first = await code("a@example.com");
  assert.match(first, /^\d{6}$/);
  const user = await verifyCode(query, SECRET, "a@example.com", first);
  assert.equal(user?.email, "a@example.com");
  assert.equal(await verifyCode(query, SECRET, "a@example.com", first), null);
  await later();
  assert.equal((await verifyCode(query, SECRET, "a@example.com", await code("a@example.com")))?.id, user?.id);
});

test("codes are not stored readably and belong to one address", async () => {
  const c = await code("a@example.com");
  assert.ok(!JSON.stringify(await query("SELECT * FROM login_codes")).includes(`"${c}"`));
  assert.equal(await verifyCode(query, SECRET, "b@example.com", c), null);
});

test("five wrong guesses block a code, also when sent at the same time", async () => {
  const c = await code("a@example.com");
  await Promise.all(Array.from({ length: 8 }, () => verifyCode(query, SECRET, "a@example.com", wrong(c))));
  assert.equal(await verifyCode(query, SECRET, "a@example.com", c), null);
});

test("expired codes and replaced codes don't work", async () => {
  const c = await code("a@example.com");
  await query("UPDATE login_codes SET expires_at = now() - interval '1 second'");
  assert.equal(await verifyCode(query, SECRET, "a@example.com", c), null);
  await later();
  const old = await code("a@example.com");
  await later();
  const fresh = await code("a@example.com");
  if (old !== fresh) assert.equal(await verifyCode(query, SECRET, "a@example.com", old), null);
  assert.ok(await verifyCode(query, SECRET, "a@example.com", fresh));
});

test("emails are limited per address and per network", async () => {
  await code("a@example.com");
  assert.deepEqual(await requestCode(query, SECRET, "a@example.com", "2.2.2.2"), { ok: false, retryAfter: 60 });
  for (let i = 0; i < 4; i++) {
    await later();
    await code("a@example.com");
  }
  await later();
  assert.deepEqual(await requestCode(query, SECRET, "a@example.com", "2.2.2.2"), { ok: false, retryAfter: 3600 });
  for (let i = 0; i < 30; i++) await code(`u${i}@example.com`, "3.3.3.3");
  assert.equal((await requestCode(query, SECRET, "late@example.com", "3.3.3.3")).ok, false);
});

test("a request whose email failed can be repeated at once", async () => {
  const r = await requestCode(query, SECRET, "a@example.com", "1.1.1.1");
  assert.ok(r.ok);
  await cancelRequest(query, r.id);
  assert.ok((await requestCode(query, SECRET, "a@example.com", "1.1.1.1")).ok);
});

test("email addresses are checked and normalized", () => {
  assert.equal(normalizeEmail("  Nina@Example.COM "), "nina@example.com");
  for (const bad of ["", "nina", "a@b", "a b@c.de", "a@b.de,c@d.de", "<a@b.de>", "a@b.de\nx", null, 5]) assert.equal(normalizeEmail(bad), null);
});

test("session cookies can't be changed, reused after expiry or read with another secret", () => {
  const now = Date.now();
  const cookie = createSession(SECRET, { id: "u1", email: "a@example.com" }, now);
  assert.equal(readSession(SECRET, cookie, now)?.userId, "u1");
  assert.equal(readSession(SECRET, cookie, now + 31 * 86_400_000), null);
  assert.equal(readSession("x".repeat(40), cookie, now), null);
  assert.equal(readSession(null, cookie, now), null);
  const forged = Buffer.from(JSON.stringify({ userId: "u2", email: "b@example.com", expires: 9e9 })).toString("base64url");
  assert.equal(readSession(SECRET, `${forged}.${cookie.split(".")[1]}`, now), null);
  for (const junk of [undefined, "", ".", "a.b", `${cookie}.x`]) assert.equal(readSession(SECRET, junk, now), null);
});

test("the login page only sends people to pages of this site", () => {
  assert.equal(safeNext("/cleanup?p=abc"), "/cleanup?p=abc");
  for (const bad of [null, "", "https://evil.example", "//evil.example", "/\\evil.example", "/x/..//evil.example", "/login?next=/login", "/api/auth/logout", "javascript:alert(1)"]) {
    assert.equal(safeNext(bad), "/workspace", String(bad));
  }
});
