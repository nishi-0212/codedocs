"use client";

import { engine, type Project, type TestRun } from "@/lib/cleanup";
import type { Tone } from "@/lib/styles";
import { useCleanup } from "../cleanup-context";
import { Icon } from "../icons";
import { Bullets, Card, Notice } from "./parts";
import type { TabProps } from "./ProjectView";

const VERDICTS: Record<Project["verification"]["level"], { title: string; tone: Tone }> = {
  verified: { title: "Verified by tests", tone: "mint" },
  unverified: { title: "Not verified by tests", tone: "peach" },
  pending: { title: "Tests not run yet", tone: "sky" },
  stale: { title: "Test results are out of date", tone: "peach" },
  failed: { title: "Some tests now fail", tone: "rose" },
};

const summary = (r: TestRun) =>
  r.timed_out ? "timed out" : `${r.counts.passed} passed, ${r.counts.failed} failed, ${r.counts.error} errors, ${r.counts.skipped} skipped`;

export default function VerifyTab({ project, act }: TabProps) {
  const { config } = useCleanup();
  const d = project.dashboard;
  const verdict = VERDICTS[project.verification.level];
  const accepted = d.suggestions_by_status.accepted;
  const risky = project.suggestions.filter((s) => s.status === "accepted" && s.may_break);
  const job = project.test_job;
  const runnable = project.test_suites.some((s) => s.runnable);
  const download = (kind: string) => `/api/cleanup/sessions/${project.id}/download/${kind}`;

  return (
    <>
      <Card title="Download">
        <p className="text-[13px] leading-relaxed text-muted">
          {accepted
            ? `${accepted} accepted change${accepted === 1 ? "" : "s"} in ${d.files_modified} file${d.files_modified === 1 ? "" : "s"}. The ZIP has your whole project with only those changes applied.`
            : "You haven't accepted any changes yet, so the download would match your original project."}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <a className="btn btn-primary" href={download("zip")} download>
            <Icon.Download className="h-3.5 w-3.5" />
            Cleaned project (.zip)
          </a>
          <a className="btn btn-ghost" href={download("patch")} download title="Apply it to your own copy with: git apply">
            Patch
          </a>
          <a className="btn btn-ghost" href={download("report")} download>
            Report (.md)
          </a>
        </div>
      </Card>

      <Notice tone={verdict.tone} title={verdict.title}>
        {project.verification.message}
      </Notice>
      {risky.length > 0 && (
        <Notice title="Accepted changes that could change behavior">
          <Bullets items={risky.map((s) => `${s.file}: ${s.title} (${s.risk} risk)`)} />
        </Notice>
      )}

      <Card title="Tests">
        {project.test_suites.length === 0 ? (
          <p className="text-[13px] text-muted">No tests were found in this project.</p>
        ) : (
          <ul className="divide-y divide-border text-[13px]">
            {project.test_suites.map((s) => (
              <li key={s.id} className="flex flex-wrap items-baseline gap-x-3 py-2">
                <span className="font-mono text-[12px]">{s.id}</span>
                <span className="text-muted">
                  {s.runner}, {s.files} file{s.files === 1 ? "" : "s"}
                </span>
                {!s.runnable && <span className="text-subtle">{s.note ?? "Can't be run here."}</span>}
              </li>
            ))}
          </ul>
        )}
        {config?.test_execution && runnable && (
          <button
            type="button"
            className="btn btn-ghost mt-3"
            disabled={job.status === "running"}
            onClick={() =>
              void act(async () => {
                await engine(`/sessions/${project.id}/tests/run`, { method: "POST" });
                return "Tests started on the original and the cleaned copy";
              })
            }
          >
            {job.status === "running" ? "Running tests…" : "Run tests before and after"}
          </button>
        )}
        {job.status === "error" && <p className="mt-3 text-[13px] text-danger">{job.message}</p>}
        {job.status === "done" &&
          job.suites?.map((r) => (
            <div key={r.suite} className="mt-4 text-[13px] leading-relaxed">
              <div className="font-medium">
                <span className="font-mono text-[12px]">{r.suite}</span>: {r.comparison.verdict.replace(/_/g, " ")}
              </div>
              <div className="text-muted">Before: {summary(r.before)}</div>
              <div className="text-muted">After: {summary(r.after)}</div>
              {r.comparison.regressions.length > 0 && (
                <div className="mt-2">
                  <Notice tone="rose" title="Passed before, fail now">
                    <Bullets items={r.comparison.regressions} />
                  </Notice>
                </div>
              )}
              {(["after", "before"] as const).map((k) => (
                <details key={k} className="mt-2">
                  <summary className="cursor-pointer text-muted">Output ({k})</summary>
                  <pre className="code-lines mt-2 px-3">{r[k].output || "(empty)"}</pre>
                </details>
              ))}
            </div>
          ))}
      </Card>
    </>
  );
}
