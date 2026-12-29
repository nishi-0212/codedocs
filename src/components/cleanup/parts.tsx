"use client";

import type { ReactNode } from "react";
import { CATEGORY_LABELS, inlineDiff, type DiffRow, type Project, type Risk, type Severity } from "@/lib/cleanup";
import type { Tone } from "@/lib/styles";
import { Chip } from "../ui";
import { Icon } from "../icons";

const SEVERITY_TONE: Record<Severity, Tone> = { high: "rose", medium: "peach", low: "sky" };
const RISK_TONE: Record<Risk, Tone> = { safe: "mint", low: "sky", medium: "peach", high: "rose" };

/** How far the accepted changes are backed by tests. */
export const VERDICTS: Record<Project["verification"]["level"], { title: string; tone: Tone }> = {
  verified: { title: "Verified by tests", tone: "mint" },
  unverified: { title: "Not verified by tests", tone: "peach" },
  pending: { title: "Tests not run yet", tone: "sky" },
  stale: { title: "Test results are out of date", tone: "peach" },
  failed: { title: "Some tests now fail", tone: "rose" },
};

export const SeverityChip = ({ value }: { value: Severity }) => (
  <Chip tone={SEVERITY_TONE[value]} dot>
    {value}
  </Chip>
);

export const RiskChip = ({ value }: { value: Risk }) => (
  <span title="Risk that this change alters behavior">
    <Chip tone={RISK_TONE[value]}>{value === "safe" ? "safe" : `${value} risk`}</Chip>
  </span>
);

export const CategoryChip = ({ value }: { value: string }) => <Chip>{CATEGORY_LABELS[value] ?? value}</Chip>;

export function Notice({ tone = "peach", title, children, action }: { tone?: Tone; title?: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div
      className={`tone-${tone} flex items-start gap-3 rounded-xl border px-3.5 py-3 text-[13px] leading-relaxed`}
      style={{ background: "var(--t-bg)", borderColor: "var(--t-bd)" }}
      role={tone === "rose" ? "alert" : undefined}
    >
      <Icon.Alert className="mt-0.5 h-4 w-4 flex-none" style={{ color: "var(--t)" }} />
      <div className="min-w-0 flex-1">
        {title && <div className="font-medium">{title}</div>}
        {children}
      </div>
      {action}
    </div>
  );
}

export const Bullets = ({ items }: { items: string[] }) => (
  <ul className="mt-1 list-disc space-y-1 pl-5">
    {items.map((t, i) => (
      <li key={i}>{t}</li>
    ))}
  </ul>
);

export function Card({ title, children, className = "" }: { title?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card p-4 ${className}`}>
      {title && <h3 className="mb-3 text-[13.5px] font-semibold tracking-[-0.01em]">{title}</h3>}
      {children}
    </section>
  );
}

function LineText({ text, parts }: { text: string; parts?: string[] }) {
  if (!parts?.[1]) return <>{text}</>;
  return (
    <>
      {parts[0]}
      <mark>{parts[1]}</mark>
      {parts[2]}
    </>
  );
}

export function SideBySide({ rows, rightLabel = "Proposed" }: { rows: DiffRow[]; rightLabel?: string }) {
  return (
    <div className="diff-wrap" tabIndex={0} role="region" aria-label={`Original and ${rightLabel.toLowerCase()} code`}>
      <table className="diff">
        <colgroup>
          <col className="w-[46px]" />
          <col />
          <col className="w-[46px]" />
          <col />
        </colgroup>
        <thead>
          <tr>
            <th colSpan={2}>Original</th>
            <th colSpan={2}>{rightLabel}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => {
            const same = r.type === "same";
            const parts = r.type === "replace" && r.l !== null && r.r !== null ? inlineDiff(r.l, r.r) : null;
            return (
              <tr key={i}>
                <td className="no">{r.l_no}</td>
                <td className={same ? "" : r.l === null ? "empty" : "del"}>{r.l !== null && <LineText text={r.l} parts={parts?.[0]} />}</td>
                <td className="no">{r.r_no}</td>
                <td className={same ? "" : r.r === null ? "empty" : "add"}>{r.r !== null && <LineText text={r.r} parts={parts?.[1]} />}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function UnifiedDiff({ diff }: { diff: string }) {
  return (
    <pre className="code-lines" tabIndex={0}>
      {diff
        .replace(/\n$/, "")
        .split("\n")
        .map((l, i) => {
          const cls = l.startsWith("@@") ? "hunk" : /^\+(?!\+\+)/.test(l) ? "add" : /^-(?!--)/.test(l) ? "del" : "";
          return (
            <span key={i} className={cls}>
              {l || " "}
            </span>
          );
        })}
    </pre>
  );
}

export function CodeLines({ text, start = 1, highlight }: { text: string; start?: number; highlight?: [number, number] }) {
  return (
    <pre className="code-lines" tabIndex={0}>
      {text
        .replace(/\n$/, "")
        .split("\n")
        .map((l, i) => {
          const n = start + i;
          return (
            <span key={n} className={highlight && n >= highlight[0] && n <= highlight[1] ? "hl" : ""}>
              <i className="no">{n}</i>
              {l}
            </span>
          );
        })}
    </pre>
  );
}
