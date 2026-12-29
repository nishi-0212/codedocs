"use client";

import { useEffect, useState } from "react";
import { CATEGORY_LABELS, engine, type Comparison, type FunctionNumbers } from "@/lib/cleanup";
import { Chip, Segmented } from "../ui";
import { Bullets, Card, Notice, RiskChip, VERDICTS } from "./parts";
import type { TabProps } from "./ProjectView";

type Mode = Comparison["mode"];

const Mono = ({ children }: { children: string }) => <span className="break-all font-mono text-[12px]">{children}</span>;

const RESULT = {
  better: { text: "Better", color: "var(--success)", sign: "✓" },
  worse: { text: "Worse", color: "var(--danger)", sign: "!" },
  same: { text: "No change", color: "var(--subtle)", sign: "" },
  neutral: { text: "", color: "var(--subtle)", sign: "" },
} as const;

const TH = ({ children, right }: { children: string; right?: boolean }) => (
  <th className={`pb-2 pr-4 text-[12px] font-medium text-subtle ${right ? "text-right" : "text-left"}`}>{children}</th>
);

function Metrics({ data }: { data: Comparison }) {
  return (
    <Card title="Before and after">
      <p className="mb-3 text-[12.5px] text-muted">Measured by analyzing the whole project again with the changes applied.</p>
      <div className="overflow-x-auto">
        <table className="w-full max-w-[720px] text-[13px]">
          <thead>
            <tr>
              <TH>Measure</TH>
              <TH right>Before</TH>
              <TH right>After</TH>
              <TH>Result</TH>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {data.metrics.map((m) => (
              <tr key={m.key}>
                <td className="py-1.5 pr-4 text-muted">{m.label}</td>
                <td className="py-1.5 pr-4 text-right tabular-nums">{m.before.toLocaleString()}</td>
                <td className="py-1.5 pr-4 text-right font-medium tabular-nums">{m.after.toLocaleString()}</td>
                <td className="whitespace-nowrap py-1.5 text-[12.5px]" style={{ color: RESULT[m.verdict].color }}>
                  {RESULT[m.verdict].sign} {RESULT[m.verdict].text}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function IssueChanges({ data }: { data: Comparison }) {
  const list = (items: Comparison["fixed"], total: number) => (
    <ul className="mt-2 space-y-1">
      {items.map((i, n) => (
        <li key={n}>
          {i.title} <span className="break-all font-mono text-[11.5px] text-subtle">{`${i.file}:${i.line}`}</span>
        </li>
      ))}
      {total > items.length && <li className="text-subtle">and {total - items.length} more</li>}
    </ul>
  );
  const changed = data.categories.filter((c) => c.before !== c.after);
  return (
    <Card title="Issues">
      <div className="space-y-3 text-[13px] leading-relaxed">
        {changed.length > 0 && (
          <ul className="space-y-1">
            {changed.map((c) => (
              <li key={c.category} className="flex justify-between gap-4">
                <span className="text-muted">{CATEGORY_LABELS[c.category] ?? c.category}</span>
                <span className="tabular-nums">
                  {c.before} → {c.after}
                </span>
              </li>
            ))}
          </ul>
        )}
        {data.new_total > 0 && (
          <Notice title={`${data.new_total} new issue${data.new_total === 1 ? "" : "s"} caused by the changes`}>{list(data.new, data.new_total)}</Notice>
        )}
        {data.fixed_total > 0 ? (
          <details open={data.fixed_total <= 8}>
            <summary className="cursor-pointer font-medium">{data.fixed_total} fixed</summary>
            {list(data.fixed, data.fixed_total)}
          </details>
        ) : (
          <p className="text-muted">No issues were fixed.</p>
        )}
      </div>
    </Card>
  );
}

function Functions({ data }: { data: Comparison }) {
  if (!data.functions.length) return null;
  const cell = (before: FunctionNumbers | null, after: FunctionNumbers | null, key: keyof FunctionNumbers) =>
    before && after ? (before[key] === after[key] ? after[key] : `${before[key]} → ${after[key]}`) : (after ?? before)?.[key];
  return (
    <Card title="Changed functions">
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr>
              <TH>Function</TH>
              <TH right>Complexity</TH>
              <TH right>Nesting</TH>
              <TH right>Lines</TH>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {data.functions.map((f, i) => (
              <tr key={i}>
                <td className="py-1.5 pr-4">
                  <Mono>{f.name}</Mono> {f.status !== "changed" && <Chip tone={f.status === "added" ? "sky" : "rose"}>{f.status === "added" ? "new" : "removed"}</Chip>}
                  <div className="break-all font-mono text-[11.5px] text-subtle">{f.file}</div>
                </td>
                {(["complexity", "nesting", "lines"] as const).map((k) => (
                  <td key={k} className="whitespace-nowrap py-1.5 pr-4 text-right align-top tabular-nums">
                    {cell(f.before, f.after, k)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function Safety({ data, project, onTests }: { data: Comparison; onTests: () => void } & Pick<TabProps, "project">) {
  const attention = data.checks.filter((c) => c.may_break || c.failed.length > 0);
  const verdict = VERDICTS[project.verification.level];
  const passed = data.checks.reduce((n, c) => n + c.passed, 0);
  const total = data.checks.reduce((n, c) => n + c.total, 0);
  return (
    <Card title="Does it still do the same thing?">
      <div className="space-y-4 text-[13px] leading-relaxed">
        {data.mode === "accepted" && (
          <Notice
            tone={verdict.tone}
            title={verdict.title}
            action={
              project.test_suites.length > 0 && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={onTests}>
                  Tests
                </button>
              )
            }
          >
            {project.verification.message}
          </Notice>
        )}
        <p className="text-muted">
          {passed} of {total} automatic checks passed. They cover syntax, function names, and values such as rates and codes. They can&apos;t prove that behavior is unchanged.
        </p>
        {attention.length > 0 && (
          <div>
            <div className="font-medium">Review these carefully</div>
            <ul className="mt-1 divide-y divide-border">
              {attention.map((c) => (
                <li key={c.id} className="py-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span>{c.title}</span>
                    <RiskChip value={c.risk} />
                    <span className="break-all font-mono text-[11.5px] text-subtle">{`${c.file}:${c.line}`}</span>
                  </div>
                  {c.failed.length > 0 && <Bullets items={c.failed} />}
                </li>
              ))}
            </ul>
          </div>
        )}
        {data.rules.length > 0 && (
          <div>
            <div className="font-medium">Business rules in the changed code</div>
            <p className="text-muted">Confirm that each one still works as described.</p>
            <ul className="mt-1 divide-y divide-border">
              {data.rules.map((r, i) => (
                <li key={i} className="py-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span>{r.title}</span>
                    <Chip tone={r.rewritten ? "peach" : undefined}>{r.rewritten ? "rewritten" : "code around it changed"}</Chip>
                  </div>
                  <p className="text-muted">{r.description}</p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  );
}

export default function CompareTab({ project, onReview, onTests }: TabProps & { onReview: () => void; onTests: () => void }) {
  const { accepted, pending } = project.dashboard.suggestions_by_status;
  const [picked, setPicked] = useState<Mode | null>(null);
  const mode: Mode = picked ?? (accepted ? "accepted" : "all");
  const [state, setState] = useState<{ key: string; data?: Comparison; error?: string } | null>(null);
  const [attempt, setAttempt] = useState(0);

  // the result depends on the decisions made, so load it again when they change
  const decisions = project.suggestions.map((s) => `${s.id}:${s.status}`).join();
  const key = `${project.id}|${mode}|${project.understanding ? 1 : 0}|${attempt}|${decisions}`;
  const count = mode === "accepted" ? accepted : accepted + pending;
  useEffect(() => {
    if (!count) return;
    const ctrl = new AbortController();
    engine<Comparison>(`/sessions/${project.id}/comparison?mode=${mode}`, { signal: ctrl.signal }).then(
      (data) => setState({ key, data }),
      (e: Error) => {
        if (e.name !== "AbortError") setState({ key, error: e.message });
      },
    );
    return () => ctrl.abort();
  }, [key, mode, project.id, count]);

  const current = state?.key === key ? state : null;
  const data = current?.data;
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Segmented<Mode>
          label="Which changes to measure"
          value={mode}
          onChange={setPicked}
          options={[
            { value: "accepted", label: `Accepted ${accepted}` },
            { value: "all", label: `Accepted and undecided ${accepted + pending}` },
          ]}
        />
        {mode === "all" && pending > 0 && <span className="text-[13px] text-muted">A preview of what you would get by accepting everything that is still open.</span>}
      </div>
      {!count ? (
        <Card title="Nothing to compare yet">
          <p className="text-[13px] text-muted">{pending ? "Accept some changes to see what they improve." : "Generate AI refactorings on the Overview tab first."}</p>
          {pending > 0 && (
            <button type="button" className="btn btn-primary mt-3" onClick={onReview}>
              Review {pending} change{pending === 1 ? "" : "s"}
            </button>
          )}
        </Card>
      ) : current?.error ? (
        <Notice
          tone="rose"
          title="Couldn't compare the versions"
          action={
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAttempt((n) => n + 1)}>
              Retry
            </button>
          }
        >
          {current.error}
        </Notice>
      ) : !data ? (
        <div className="space-y-3" role="status" aria-label="Comparing">
          {[60, 100, 90].map((w) => (
            <div key={w} className="skeleton h-5" style={{ width: `${w}%` }} />
          ))}
        </div>
      ) : (
        <>
          <Metrics data={data} />
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <Safety data={data} project={project} onTests={onTests} />
            <div className="space-y-4">
              <IssueChanges data={data} />
              <Functions data={data} />
            </div>
          </div>
        </>
      )}
    </>
  );
}
