"use client";

import { useEffect, useState } from "react";

/** Sends the browser to the login page and back here afterwards. */
export function goToLogin(): void {
  if (window.location.pathname === "/login") return;
  window.location.assign(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`);
}

let current: Promise<string | null> | null = null;

/** The logged-in email address, asked for once per page load. */
export function useAccountEmail(): string | null {
  const [email, setEmail] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    current ??= fetch("/api/auth/me", { cache: "no-store" })
      .then((r) => r.json())
      .then((r: { email?: string | null }) => r.email ?? null)
      .catch(() => {
        current = null; // allow a retry
        return null;
      });
    void current.then((e) => live && setEmail(e));
    return () => {
      live = false;
    };
  }, []);
  return email;
}

export async function logOut(): Promise<void> {
  const res = await fetch("/api/auth/logout", { method: "POST" });
  if (!res.ok) throw new Error("Couldn't log out. Try again.");
  window.location.assign("/login");
}
