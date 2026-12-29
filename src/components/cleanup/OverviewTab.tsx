"use client";

import { CATEGORY_LABELS, CLEANUP_LANGS, PROVIDER_NAMES } from "@/lib/cleanup";
import { useCleanup } from "../cleanup-context";
import { Card } from "./parts";
import type { TabProps } from "./ProjectView";

const OUTCOMES: Record<string, string> = {
  suggested: "suggestion created",
  no_change: "no safe improvement found",
  invalid: "proposal failed validation",
  error: "error",
};

function Metric({ value, label, detail }: { value: number; label: string; detail: string }) {
  return (
    <div className="card p-4">
      <div className="text-[24px] font-semibold tabular-nums tracking-[-0.03em]">{value.toLocaleString()}</div>
      <div className="text-[13px] font-medium">{label}</div>
      <div className="mt-0.5 text-[12px] leading-snug text-subtle">{detail}</div>
    </div>
  );
}

function Row({ label, value, mono }: { label: string; value: string | number; mono?: boolean }) {
  return (
    <li className="flex justify-between gap-4 py-1.5 text-[13px]">
      <span className={`min-w-0 break-all text-muted ${mono ? "font-mono text-[12px]" : ""}`}>{label}</span>
      <span className="flex-none tabular-nums">{value}</span>
    </li>
  );
}

export default function OverviewTab({
  project,
  refactor,
  onCategory,
  onReview,
}: TabProps & { onCategory: (category: string) => void; onReview: () => void }) {
  const { config } = useCleanup();
  const d = project.dashboard;
  const job = project.ai_job;
  const created = job.results?.filter((r) => r.outcome === "suggested").length ?? 0;
  const categories = Object.entries(d.by_category)
    .filter(([, n]) => n > 0)
    .sort((a, b) => b[1] - a[1]);
  const most = Math.max(1, ...categories.map(([, n]) => n));
  const skipped = [
    ...project.files.filter((f) => f.status !== "analyzed").map((f) => ({ path: f.path, reason: f.reason ?? f.status })),
    ...project.skipped,
  ];
  const excluded = Object.entries(project.excluded_dirs);

  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
        <Metric value={d.total_issues} label="Issues" detail={`${d.by_severity.high} high, ${d.by_severity.medium} medium, ${d.by_severity.low} low`} />
        <Metric value={d.suggestions_total} label="Suggested changes" detail={`${d.suggestions_rule} rule-based, ${d.suggestions_ai} from AI`} />
        <Metric value={d.files_modified} label="Files you've changed" detail={`${d.suggestions_by_status.accepted} accepted changes`} />
        <Metric value={d.duplicate_blocks} label="Duplicate blocks" detail={`${d.duplicate_copies} copies in total`} />
        <Metric value={d.complex_functions} label="Hard-to-read functions" detail="too complex, long or deeply nested" />
        <Metric value={d.unused_imports + d.unused_variables} label="Unused names" detail={`${d.unused_imports} imports, ${d.unused_variables} variables`} />
      </div>

      <Card title="Refactor with AI">
        <p className="max-w-[780px] text-[13px] leading-relaxed text-muted">
          {config && !config.ai_available
            ? "AI is off on this server. Rule-based fixes are still available, and every issue explains how to improve the code."
            : `${PROVIDER_NAMES[config?.ai_provider ?? ""] ?? "AI"} rewrites the functions with the most serious problems, keeping their names, parameters and behavior. Each proposal is checked and risk-rated, and nothing changes until you accept it.`}
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-3 text-[13px]">
          <button type="button" className="btn btn-primary" disabled={!config?.ai_available || job.status === "running"} onClick={() => void refactor(null)}>
            {job.status === "running" ? "Refactoring…" : `Refactor the top ${config?.ai_max_functions ?? ""} functions`}
          </button>
          <span role="status" className="text-muted">
            {job.status === "running" &&
              (project.understand_job.status === "running" ? "Reading the project first" : `${job.done} of ${job.total} done`)}
            {job.status === "done" && `Finished with ${created} new suggestion${created === 1 ? "" : "s"}.${job.message ? ` ${job.message}` : ""}`}
            {job.status === "error" && <span className="text-danger">{job.message}</span>}
          </span>
          {d.suggestions_by_status.pending > 0 && (
            <button type="button" className="btn btn-ghost" onClick={onReview}>
              Review {d.suggestions_by_status.pending} changes
            </button>
          )}
        </div>
        {!!job.results?.length && (
          <details className="mt-3 text-[12.5px]">
            <summary className="cursor-pointer text-muted">Result for each function</summary>
            <ul className="mt-2 space-y-1.5">
              {job.results.map((r, i) => (
                <li key={i}>
                  <span className="font-mono text-[12px]">
                    {r.file} · {r.function}
                  </span>
                  <span className="text-muted">
                    : {OUTCOMES[r.outcome] ?? r.outcome}
                    {r.outcome !== "suggested" && r.detail ? `. ${r.detail}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Issues by type">
          {categories.length === 0 && <p className="text-[13px] text-muted">No issues found.</p>}
          <div className="space-y-1">
            {categories.map(([c, n]) => (
              <button
                key={c}
                type="button"
                onClick={() => onCategory(c)}
                className="grid w-full grid-cols-[130px_1fr_32px] items-center gap-3 rounded-lg px-2 py-1.5 text-left text-[13px] transition-colors hover:bg-hover"
              >
                <span className="truncate text-muted">{CATEGORY_LABELS[c] ?? c}</span>
                <span className="h-2 rounded-full" style={{ width: `${Math.max(3, (n / most) * 100)}%`, background: "var(--lavender)" }} />
                <span className="text-right tabular-nums">{n}</span>
              </button>
            ))}
          </div>
        </Card>
        <div className="space-y-4">
          {d.top_files.length > 0 && (
            <Card title="Files with the most issues">
              <ul className="divide-y divide-border">
                {d.top_files.map((f) => (
                  <Row key={f.path} label={f.path} value={f.issues} mono />
                ))}
              </ul>
            </Card>
          )}
          <Card title="What was scanned">
            <ul className="divide-y divide-border">
              <Row label="Functions" value={d.functions} />
              {Object.entries(d.languages).map(([l, n]) => (
                <Row key={l} label={`${CLEANUP_LANGS[l]?.label ?? l} files`} value={n} />
              ))}
              {d.files_skipped > 0 && <Row label="Files skipped" value={d.files_skipped} />}
            </ul>
            {excluded.length > 0 && (
              <p className="mt-3 text-[12.5px] leading-relaxed text-muted">
                Not analyzed, but kept in the download: {excluded.map(([dir, n]) => `${dir} (${n} files)`).join(", ")}.
              </p>
            )}
            {skipped.length > 0 && (
              <details className="mt-3 text-[12.5px]">
                <summary className="cursor-pointer text-muted">Why files were skipped</summary>
                <ul className="mt-2 space-y-1">
                  {skipped.slice(0, 200).map((f, i) => (
                    <li key={i} className="break-all">
                      <span className="font-mono text-[12px]">{f.path}</span> <span className="text-subtle">{f.reason}</span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
