"use client";

import type { ReactNode } from "react";
import { engine, PROVIDER_NAMES, type ProjectAdvice, type ProjectInsights } from "@/lib/cleanup";
import { useCleanup } from "../cleanup-context";
import { Chip } from "../ui";
import { Bullets, Card, Notice, SeverityChip } from "./parts";
import type { TabProps } from "./ProjectView";

const EFFORT = { small: "about a day", medium: "about a week", large: "more than a week" };

const Files = ({ paths }: { paths: string[] }) => <span className="break-all font-mono text-[11.5px] text-subtle">{paths.join(", ")}</span>;

const ExternalLink = ({ href, children }: { href: string; children: ReactNode }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className="font-medium underline underline-offset-2">
    {children}
  </a>
);

function Findings({ findings }: { findings: ProjectInsights["findings"] }) {
  return (
    <Card title="Weak points and technical debt">
      {findings.length === 0 && <p className="text-[13px] text-muted">None of the checks for architecture, tests, dependencies and process found a problem.</p>}
      <ul className="divide-y divide-border">
        {findings.map((f) => (
          <li key={f.title} className="max-w-[900px] py-3 text-[13px] leading-relaxed first:pt-0 last:pb-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{f.title}</span>
              <SeverityChip value={f.severity} />
              <Chip>{f.area}</Chip>
            </div>
            <p className="mt-1 text-muted">{f.detail}</p>
            <p className="mt-1">
              <span className="font-medium">What to do:</span> {f.action}
            </p>
            {f.evidence.length > 0 && (
              <details className="mt-1 text-[12.5px]" open={f.evidence.length <= 3}>
                <summary className="cursor-pointer text-muted">Where ({f.evidence_total})</summary>
                <div className="break-words text-muted">
                  <Bullets items={f.evidence_total > f.evidence.length ? [...f.evidence, `and ${f.evidence_total - f.evidence.length} more`] : f.evidence} />
                </div>
              </details>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Advice({ project, act }: Pick<TabProps, "project" | "act">) {
  const { config } = useCleanup();
  const { advice, advice_job: job } = project;
  const running = job.status === "running";
  const start = () =>
    act(async () => {
      await engine(`/sessions/${project.id}/advise`, { method: "POST" });
    });
  return (
    <Card title="AI advice">
      <p className="max-w-[780px] text-[13px] leading-relaxed text-muted">
        {advice
          ? "The design observations, libraries and ideas on this page are written by AI. Each one refers to files that exist in your project, but the reasoning can still be wrong. Check it before you act on it."
          : config && !config.ai_available
            ? "AI is off on this server, so this page shows only what can be computed from the code."
            : `${PROVIDER_NAMES[config?.ai_provider ?? ""] ?? "AI"} can look for design problems, suggest libraries and propose features to build next. The most important files are sent to the AI provider. This takes up to a few minutes.`}
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-3 text-[13px]">
        <button type="button" className={`btn ${advice && !running ? "btn-ghost btn-sm" : "btn-primary"}`} disabled={!config?.ai_available || running} onClick={() => void start()}>
          {running ? (project.understand_job.status === "running" ? "Reading the project…" : "Writing advice…") : advice ? "Ask again" : "Get AI advice"}
        </button>
        {advice && advice.dropped > 0 && !running && (
          <span className="text-[12.5px] text-subtle">
            {advice.dropped} suggestion{advice.dropped === 1 ? " was" : "s were"} left out: already covered here, or naming a file or package that couldn&apos;t be confirmed.
          </span>
        )}
        {job.status === "error" && (
          <span role="alert" className="text-danger">
            {job.message}
          </span>
        )}
      </div>
    </Card>
  );
}

function Design({ weaknesses }: { weaknesses: ProjectAdvice["weaknesses"] }) {
  if (!weaknesses.length) return null;
  return (
    <Card title="Design observations (AI)">
      <ul className="divide-y divide-border">
        {weaknesses.map((w, i) => (
          <li key={i} className="max-w-[900px] py-3 text-[13px] leading-relaxed first:pt-0 last:pb-0">
            <div className="font-medium">{w.title}</div>
            <p className="mt-1 text-muted">{w.explanation}</p>
            <p className="mt-1">
              <span className="font-medium">What to do:</span> {w.improvement}
            </p>
            <Files paths={w.files} />
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Ideas({ ideas }: { ideas: ProjectAdvice["ideas"] }) {
  if (!ideas.length) return null;
  return (
    <Card title="What you could build next (AI)">
      <div className="grid gap-x-8 gap-y-6 md:grid-cols-2">
        {ideas.map((idea, i) => (
          <div key={i} className="min-w-0 text-[13px] leading-relaxed">
            <div className="font-medium">{idea.title}</div>
            <p className="mt-1 text-muted">{idea.value}</p>
            <ol className="mt-2 list-decimal space-y-1 break-words pl-5">
              {idea.steps.map((s, j) => (
                <li key={j}>{s}</li>
              ))}
            </ol>
            <dl className="mt-2 space-y-0.5 text-[12.5px] text-muted [&_dt]:inline [&_dt]:font-medium [&_dt]:text-fg [&_dd]:inline">
              <div>
                <dt>Effort:</dt> <dd>{EFFORT[idea.effort]}</dd>
              </div>
              {idea.tools.length > 0 && (
                <div>
                  <dt>Needs:</dt> <dd>{idea.tools.join(", ")}</dd>
                </div>
              )}
              <div>
                <dt>Watch out:</dt> <dd>{idea.watch_out}</dd>
              </div>
              <div>
                <dt>Builds on:</dt>{" "}
                <dd>
                  <Files paths={idea.builds_on} />
                </dd>
              </div>
            </dl>
          </div>
        ))}
      </div>
    </Card>
  );
}

function Links({ title, items }: { title: string; items: { name: string; url: string | null; note?: string; why: string; files?: string[] }[] }) {
  if (!items.length) return null;
  return (
    <Card title={title}>
      <ul className="divide-y divide-border">
        {items.map((x) => (
          <li key={x.name} className="py-2.5 text-[13px] leading-relaxed first:pt-0 last:pb-0">
            {x.url ? <ExternalLink href={x.url}>{x.name}</ExternalLink> : <span className="font-medium">{x.name}</span>}
            {x.note && <span className="text-[12px] text-subtle"> {x.note}</span>}
            <p className="text-muted">{x.why}</p>
            {x.files && <Files paths={x.files} />}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export default function InsightsTab({ project, act }: TabProps) {
  const { insights, advice } = project;
  if (!insights) {
    return <Notice title="No insights">This project was uploaded before this page existed. Upload it again to see it.</Notice>;
  }
  return (
    <>
      <Advice project={project} act={act} />
      <Findings findings={insights.findings} />
      {advice && <Design weaknesses={advice.weaknesses} />}
      {advice && <Ideas ideas={advice.ideas} />}
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <div className="space-y-4">
          <Links title="Recommended tools" items={insights.tools.map((t) => ({ ...t, note: t.purpose }))} />
          {advice && (
            <Links
              title="Libraries for this code (AI)"
              items={advice.libraries.map((x) => ({ ...x, note: x.url ? x.ecosystem : `${x.ecosystem}, not looked up: the registry didn't answer` }))}
            />
          )}
        </div>
        <Links title="Documentation, guides and research" items={insights.resources.map((r) => ({ ...r, name: r.title, note: r.kind }))} />
      </div>
    </>
  );
}
