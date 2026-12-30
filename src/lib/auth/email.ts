// Server-side only: sends login codes with Brevo.
import { CODE_MINUTES } from "./codes";

export function emailConfigured(): boolean {
  return Boolean(process.env.BREVO_API_KEY?.trim() && process.env.BREVO_SENDER_EMAIL?.trim()) || process.env.NODE_ENV === "development";
}

export async function sendLoginCode(to: string, code: string): Promise<void> {
  const key = process.env.BREVO_API_KEY?.trim();
  const sender = process.env.BREVO_SENDER_EMAIL?.trim();
  if (!key || !sender) {
    if (process.env.NODE_ENV !== "development") throw new Error("BREVO_API_KEY or BREVO_SENDER_EMAIL is missing");
    console.log(`\n  Login code for ${to}: ${code}  (Brevo is not set up, so no email was sent)\n`);
    return;
  }
  const note = `It works once and expires in ${CODE_MINUTES} minutes. If you didn't ask for it, you can ignore this email.`;
  const res = await fetch("https://api.brevo.com/v3/smtp/email", {
    method: "POST",
    headers: { "api-key": key, "content-type": "application/json", accept: "application/json" },
    body: JSON.stringify({
      sender: { email: sender, name: process.env.BREVO_SENDER_NAME?.trim() || "CodeDocs" },
      to: [{ email: to }],
      subject: `${code} is your CodeDocs login code`,
      textContent: `Your CodeDocs login code is ${code}\n\n${note}`,
      htmlContent:
        `<div style="font-family:Arial,sans-serif;max-width:440px;margin:0 auto;padding:24px;color:#1b1c20">` +
        `<p style="font-size:16px;margin:0 0 16px">Your CodeDocs login code:</p>` +
        `<p style="font-size:32px;font-weight:bold;letter-spacing:6px;margin:0 0 16px">${code}</p>` +
        `<p style="font-size:14px;line-height:1.5;color:#5b5e66;margin:0">${note}</p></div>`,
    }),
    signal: AbortSignal.timeout(15_000),
  });
  if (!res.ok) throw new Error(`Brevo answered ${res.status}: ${(await res.text()).slice(0, 300)}`);
}
