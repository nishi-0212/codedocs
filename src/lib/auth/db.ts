// Server-side only: the accounts database (Postgres, for example Neon).
import { neon } from "@neondatabase/serverless";
import { SCHEMA, type Query } from "./codes";

const store = globalThis as { __accountsDb?: Promise<Query> };

export function databaseUrl(): string {
  return (process.env.DATABASE_URL || process.env.POSTGRES_URL || "").trim();
}

async function connect(): Promise<Query> {
  const url = databaseUrl();
  let query: Query;
  if (url) {
    const sql = neon(url);
    query = async (text, params = []) => (await sql.query(text, params)) as Record<string, unknown>[];
  } else if (process.env.NODE_ENV === "development") {
    // No setup needed on your own computer: a small Postgres that lives in a folder.
    const { mkdirSync } = await import("node:fs");
    const { PGlite } = await import("@electric-sql/pglite");
    mkdirSync(".data", { recursive: true });
    const db = new PGlite(".data/accounts");
    query = async (text, params = []) => (await db.query<Record<string, unknown>>(text, params)).rows;
  } else {
    throw new Error("DATABASE_URL is missing");
  }
  for (const statement of SCHEMA) {
    // Two servers starting together can both try to create a table; the second attempt then finds it.
    await query(statement).catch(() => query(statement));
  }
  return query;
}

export function database(): Promise<Query> {
  store.__accountsDb ??= connect().catch((e) => {
    store.__accountsDb = undefined; // allow a retry
    throw e;
  });
  return store.__accountsDb;
}
