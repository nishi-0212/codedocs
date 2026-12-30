/** Where to go after logging in. Only paths on this site are accepted. */
export function safeNext(next: string | null | undefined): string {
  const fallback = "/workspace";
  if (!next?.startsWith("/")) return fallback;
  try {
    const url = new URL(next, "http://site.invalid");
    if (url.origin !== "http://site.invalid" || /^\/(login|api)(\/|$)/.test(url.pathname) || url.pathname.startsWith("//")) return fallback;
    return url.pathname + url.search + url.hash;
  } catch {
    return fallback;
  }
}
