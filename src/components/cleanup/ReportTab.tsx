"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { engine } from "@/lib/cleanup";
import { useCleanup } from "../cleanup-context";
import DocView from "../DocView";
import { Card, Notice } from "./parts";
import type { Tab, TabProps } from "./ProjectView";

interface Gap {
  text: string;
  button: string;
  busy?: boolean;
  onClick: () => void;
}

/** Parts of the report that are still empty, with the action that fills them. */
function useGaps({ project, act, open }: TabProps & { open: (tab: Tab) => void }): Gap[] {
  const { config } = useCleanup();
  const { accepted, pending } = project.dashboard.suggestions_by_status;
  const write = (path: string) => () =>
    void act(async () => {
      await engine(`/sessions/${project.id}/${path}`, { method: "POST" });
    });
  const gaps: Gap[] = [];
  if (config?.ai_available && project.structure && !project.understanding) {
    gaps.push({
      text: "The AI explanation of what the project does, its architecture and business rules",
      button: "Explain project",
      busy: project.understand_job.status === "running",
      onClick: write("understand"),
    });
  }
  if (config?.ai_available && project.insights && !project.advice) {
    gaps.push({
      text: "Design observations, library suggestions and ideas for future features",
      button: "Get AI advice",
      busy: project.advice_job.status === "running",
      onClick: write("advise"),
    });
  }
  if (!accepted) {
    gaps.push({
      text: "What was cleaned up and what it improved: no changes have been accepted yet",
      button: pending ? "Review changes" : "Go to Overview",
      onClick: () => open(pending ? "review" : "overview"),
    });
  } else if (["pending", "stale"].includes(project.verification.level)) {
    gaps.push({ text: "Up-to-date test results for the original and the cleaned project", button: "Go to tests", onClick: () => open("verify") });
  }
  return gaps;
}

function Contents({ markdown, root }: { markdown: string; root: React.RefObject<HTMLDivElement | null> }) {
  const [titles, setTitles] = useState<string[]>([]);
  useEffect(() => {
    setTitles([...(root.current?.querySelectorAll("h2") ?? [])].map((h) => h.textContent ?? ""));
  }, [markdown, root]);
  const jump = (n: number) => root.current?.querySelectorAll("h2")[n]?.scrollIntoView({ behavior: "smooth", block: "start" });
  return (
    <aside className="hidden w-[230px] flex-none xl:block">
      <nav aria-label="Report contents" className="sticky top-6 pt-6">
        <div className="mb-2 text-[11px] font-medium uppercase tracking-[0.06em] text-subtle">Contents</div>
        <ul className="border-l border-border">
          {titles.map((t, n) => (
            <li key={n}>
              <button type="button" onClick={() => jump(n)} className="block w-full py-1 pl-3 text-left text-[12.5px] leading-snug text-subtle transition-colors hover:text-fg">
                {t.replace(/:.*/, "")}
              </button>
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );
}

export default function ReportTab(props: TabProps & { open: (tab: Tab) => void }) {
  const { project } = props;
  const gaps = useGaps(props);
  const docRef = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<{ key: string; markdown?: string; error?: string } | null>(null);
  const [attempt, setAttempt] = useState(0);

  // everything the report is built from; it is loaded again when one of these changes
  const key = [
    project.id,
    attempt,
    project.understand_job.finished,
    project.advice_job.finished,
    project.test_job.status,
    project.test_job.finished,
    ...project.suggestions.map((s) => `${s.id}:${s.status}`),
  ].join("|");
  useEffect(() => {
    const ctrl = new AbortController();
    engine<{ markdown: string }>(`/sessions/${project.id}/report`, { signal: ctrl.signal }).then(
      ({ markdown }) => setState({ key, markdown }),
      (e: Error) => {
        if (e.name !== "AbortError") setState({ key, error: e.message });
      },
    );
    return () => ctrl.abort();
  }, [key, project.id]);

  const markdown = state?.markdown;
  const failed = [project.understand_job, project.advice_job].find((j) => j.status === "error");
  return (
    <>
      {gaps.length > 0 && (
        <Card title="Still missing from this report">
          <ul className="divide-y divide-border text-[13px]">
            {gaps.map((g) => (
              <li key={g.text} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-2 first:pt-0 last:pb-0">
                <span className="min-w-0 flex-1 basis-[220px] leading-relaxed">{g.text}</span>
                <button type="button" className="btn btn-ghost btn-sm" disabled={g.busy} onClick={g.onClick}>
                  {g.busy ? "Writing…" : g.button}
                </button>
              </li>
            ))}
          </ul>
          {failed && (
            <p role="alert" className="mt-2 text-[13px] text-danger">
              {failed.message}
            </p>
          )}
        </Card>
      )}
      {state?.error ? (
        <Notice
          tone="rose"
          title="Couldn't load the report"
          action={
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAttempt((n) => n + 1)}>
              Retry
            </button>
          }
        >
          {state.error}
        </Notice>
      ) : !markdown ? (
        <div className="space-y-3" role="status" aria-label="Loading the report">
          {[45, 100, 90, 70].map((w) => (
            <div key={w} className="skeleton h-5" style={{ width: `${w}%` }} />
          ))}
        </div>
      ) : (
        <div className="flex items-start gap-6">
          <div className="card min-w-0 flex-1">
            <div className="flex flex-wrap gap-2 px-4 pt-4 md:px-8">
              <button type="button" className="btn btn-primary" onClick={() => window.print()}>
                Print or save as PDF
              </button>
              <a className="btn btn-ghost" href={`/api/cleanup/sessions/${project.id}/download/report`} download>
                Markdown (.md)
              </a>
            </div>
            <div ref={docRef} className="report break-words">
              <DocView markdown={markdown} />
            </div>
          </div>
          <Contents markdown={markdown} root={docRef} />
          {createPortal(
            <div className="print-copy" aria-hidden>
              <DocView markdown={markdown} />
            </div>,
            document.body,
          )}
        </div>
      )}
    </>
  );
}
