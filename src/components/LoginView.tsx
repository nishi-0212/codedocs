"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { safeNext } from "@/lib/auth/next-path";
import { Ambient } from "./AppShell";
import { Icon } from "./icons";

async function post(path: string, body: unknown): Promise<{ email: string; resendAfter?: number }> {
  let res: Response;
  try {
    res = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new Error("Could not reach the server. Check your connection.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error ?? `Request failed (${res.status})`);
  return data;
}

const FIELD =
  "h-11 w-full rounded-xl border border-border bg-transparent px-3.5 text-[15px] text-fg outline-none transition-colors placeholder:text-subtle focus:border-lavender disabled:opacity-60";

/** Sign-up and login in one: enter an email address, then the code that was sent to it. */
export default function LoginView() {
  const next = safeNext(useSearchParams().get("next"));
  const [email, setEmail] = useState("");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [wait, setWait] = useState(0);
  const codeRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!wait) return;
    const t = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);

  useEffect(() => {
    if (sentTo) codeRef.current?.focus();
  }, [sentTo]);

  const send = useCallback(async (to: string) => {
    setBusy(true);
    setError(null);
    try {
      const r = await post("/api/auth/code", { email: to });
      setSentTo(r.email);
      setCode("");
      setWait(r.resendAfter ?? 60);
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }, []);

  const verify = useCallback(
    async (value: string) => {
      setBusy(true);
      setError(null);
      try {
        await post("/api/auth/verify", { email: sentTo, code: value });
        window.location.assign(next); // a full page load, so nothing from before the login is reused
      } catch (e) {
        setError((e as Error).message);
        setCode("");
        setBusy(false);
        setTimeout(() => codeRef.current?.focus());
      }
    },
    [sentTo, next],
  );

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    if (!sentTo) void send(email);
    else if (code.length === 6) void verify(code);
    else setError("Enter the 6-digit code from the email.");
  };

  return (
    <div className="relative grid min-h-dvh place-items-center overflow-hidden bg-bg px-5 py-10 text-fg">
      <Ambient soft />
      <main className="relative z-10 w-full max-w-[380px]">
        <Link href="/" className="mb-6 flex items-center justify-center gap-2">
          <Icon.Logo className="h-6 w-6" />
          <span className="text-[16px] font-semibold tracking-[-0.01em]">CodeDocs</span>
        </Link>
        <form className="card p-6" onSubmit={submit} noValidate>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em]">{sentTo ? "Check your email" : "Log in or sign up"}</h1>
          <p className="mt-1.5 text-[13.5px] leading-relaxed text-muted">
            {sentTo ? (
              <>
                We sent a 6-digit code to <span className="break-all font-medium text-fg">{sentTo}</span>. If it isn&apos;t there, look in spam.
              </>
            ) : (
              "We'll email you a code, so there's no password to remember. New here? This creates your account."
            )}
          </p>

          {sentTo ? (
            <input
              key="code"
              ref={codeRef}
              className={`${FIELD} mt-5 text-center font-mono !text-[22px] tracking-[0.35em]`}
              aria-label="6-digit code"
              inputMode="numeric"
              autoComplete="one-time-code"
              placeholder="000000"
              value={code}
              disabled={busy}
              onChange={(e) => {
                const digits = e.target.value.replace(/\D/g, "").slice(0, 6);
                setCode(digits);
                if (digits.length === 6) void verify(digits);
              }}
            />
          ) : (
            <input
              key="email"
              className={`${FIELD} mt-5`}
              type="email"
              aria-label="Email address"
              autoComplete="email"
              placeholder="you@company.com"
              autoFocus
              value={email}
              disabled={busy}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}

          {error && (
            <p role="alert" className="mt-3 text-[13px] leading-relaxed text-danger">
              {error}
            </p>
          )}

          <button type="submit" className="btn btn-primary mt-4 !h-11 w-full !text-[14px]" disabled={busy || (!sentTo && !email.trim())}>
            {busy ? (sentTo ? "Checking…" : "Sending…") : sentTo ? "Log in" : "Email me a code"}
          </button>

          {sentTo && (
            <div className="mt-3 flex items-center justify-between">
              <button
                type="button"
                className="btn btn-quiet btn-sm"
                disabled={busy}
                onClick={() => {
                  setSentTo(null);
                  setError(null);
                }}
              >
                Change email
              </button>
              <button type="button" className="btn btn-quiet btn-sm" disabled={busy || wait > 0} onClick={() => void send(sentTo)}>
                {wait > 0 ? `New code in ${wait}s` : "Send a new code"}
              </button>
            </div>
          )}
        </form>
        <p className="mt-4 text-center text-[12px] text-subtle">Your email is used only for your account and login codes.</p>
      </main>
    </div>
  );
}
