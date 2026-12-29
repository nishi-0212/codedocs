"use client";

import { engine, PROVIDER_NAMES, type Project, type ProjectStructure } from "@/lib/cleanup";
import { useCleanup } from "../cleanup-context";
import { Chip } from "../ui";
import { Bullets, Card, Notice } from "./parts";
import type { TabProps } from "./ProjectView";

const Mono = ({ children }: { children: string }) => <span className="break-all font-mono text-[12px]">{children}</span>;

const Loading = () => (
  <div className="space-y-2" aria-hidden>
    {[90, 100, 65].map((w) => (
      <div key={w} className="skeleton h-4" style={{ width: `${w}%` }} />
    ))}
  </div>
);

function About({ project, act }: Pick<TabProps, "project" | "act">) {
  const { config } = useCleanup();
  const u = project.understanding;
  const job = project.understand_job;
  const running = job.status === "running";
  const start = () =>
    act(async () => {
      await engine(`/sessions/${project.id}/understand`, { method: "POST" });
    });

  return (
    <Card title="What this project does">
      {u ? (
        <div className="max-w-[820px] space-y-2 leading-relaxed">
          <p className="text-[15px] font-medium">{u.purpose}</p>
          <p className="text-[13px] text-muted">{u.summary}</p>
        </div>
      ) : running ? (
        <Loading />
      ) : (
        <p className="max-w-[780px] text-[13px] leading-relaxed text-muted">
          {project.structure?.description && <span className="mb-2 block text-fg">{project.structure.description}</span>}
          {config && !config.ai_available
            ? "AI is off on this server, so this page shows only what can be computed from the code."
            : `${PROVIDER_NAMES[config?.ai_provider ?? ""] ?? "AI"} can read the most important files and explain the purpose, architecture, business rules and main workflows. Those files are sent to the AI provider. AI refactoring does this first too, so it knows what the code is for.`}
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-3 text-[13px]">
        {(!u || running) && (
          <button type="button" className="btn btn-primary" disabled={!config?.ai_available || running} onClick={() => void start()}>
            {running ? "Reading the project…" : "Explain this project"}
          </button>
        )}
        {u && !running && (
          <>
            <span className="text-[12.5px] text-subtle">
              Written by AI from the structure of the whole project and {u.coverage.files_read} of {u.coverage.files_total} files
              {u.coverage.files_partial > 0 && `, plus parts of ${u.coverage.files_partial} more`}.
            </span>
            <button type="button" className="btn btn-ghost btn-sm" disabled={!config?.ai_available} onClick={() => void start()}>
              Explain again
            </button>
          </>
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

function Modules({ structure, project }: { structure: ProjectStructure; project: Project }) {
  const u = project.understanding;
  return (
    <Card title="Architecture">
      {u && (
        <p className="mb-4 max-w-[820px] text-[13px] leading-relaxed">
          <span className="font-medium">{u.architecture_style}.</span> <span className="text-muted">{u.architecture}</span>
        </p>
      )}
      <ul className="divide-y divide-border">
        {structure.modules.map((m) => (
          <li key={m.path} className="grid gap-x-6 gap-y-1 py-2.5 text-[13px] md:grid-cols-[minmax(0,220px)_1fr]">
            <div>
              <Mono>{m.path === "." ? "(top folder)" : m.path}</Mono>
              <div className="text-[12px] text-subtle">
                {m.files} file{m.files === 1 ? "" : "s"}, {m.lines.toLocaleString()} lines{m.is_tests && ", tests"}
              </div>
            </div>
            <div className="min-w-0">
              {u?.modules[m.path] && <p className="leading-relaxed">{u.modules[m.path]}</p>}
              <p className="text-[12.5px] text-muted">
                {m.depends_on.length > 0 ? `Uses ${m.depends_on.join(", ")}. ` : ""}
                {m.used_by.length > 0 ? `Used by ${m.used_by.join(", ")}.` : ""}
                {!m.depends_on.length && !m.used_by.length && "No imports to or from other modules."}
              </p>
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Findings({ structure }: { structure: ProjectStructure }) {
  const undeclared = structure.packages.filter((p) => !p.declared);
  if (!structure.cycles.length && !structure.missing_imports.length && !undeclared.length) return null;
  return (
    <Card title="Worth checking">
      <div className="space-y-3 text-[13px] leading-relaxed">
        {structure.cycles.length > 0 && (
          <div>
            <div className="font-medium">Files that import each other in a circle</div>
            <Bullets items={structure.cycles.map((c) => (c.length > 6 ? `${c.slice(0, 6).join(", ")} and ${c.length - 6} more` : c.join(", ")))} />
          </div>
        )}
        {structure.missing_imports.length > 0 && (
          <div>
            <div className="font-medium">Imports of files that are not in the upload</div>
            <Bullets items={structure.missing_imports.map((m) => `${m.file} imports ${m.import}`)} />
          </div>
        )}
        {undeclared.length > 0 && (
          <div>
            <div className="font-medium">Packages that are imported but not listed as a dependency</div>
            <p className="text-muted">{undeclared.map((p) => p.name).join(", ")}</p>
          </div>
        )}
      </div>
    </Card>
  );
}

function Dependencies({ structure }: { structure: ProjectStructure }) {
  const declared = structure.packages.filter((p) => p.declared);
  return (
    <Card title="Technology">
      {structure.frameworks.length > 0 && (
        <div className="mb-3 flex flex-wrap gap-1.5">
          {structure.frameworks.map((f) => (
            <Chip key={f} tone="lavender">
              {f}
            </Chip>
          ))}
        </div>
      )}
      {declared.length === 0 && <p className="text-[13px] text-muted">No dependency list (such as package.json or requirements.txt) names any packages.</p>}
      {declared.length > 0 && (
        <details className="text-[13px]" open={declared.length <= 12}>
          <summary className="cursor-pointer text-muted">
            {declared.length} declared package{declared.length === 1 ? "" : "s"}
          </summary>
          <ul className="mt-2 divide-y divide-border">
            {declared.map((p) => (
              <li key={`${p.ecosystem}:${p.name}`} className="flex justify-between gap-4 py-1.5">
                <span className="min-w-0">
                  <Mono>{p.name}</Mono> <span className="text-[12px] text-subtle">{p.version}</span>
                </span>
                <span className="flex-none text-[12px] text-subtle">
                  {p.dev ? "development" : p.used_in === null ? "" : p.used_in ? `${p.used_in} file${p.used_in === 1 ? "" : "s"}` : "not imported directly"}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}

function StartsAndRoutes({ structure }: { structure: ProjectStructure }) {
  const { entry_points: entries, routes, central_files: central } = structure;
  if (!entries.length && !routes.length && !central.length) return null;
  return (
    <Card title="Where to start reading">
      <div className="space-y-4 text-[13px]">
        {entries.length > 0 && (
          <div>
            <div className="mb-1 font-medium">Entry points</div>
            <ul className="space-y-1">
              {entries.map((e, i) => (
                <li key={i}>
                  <Mono>{e.command ?? e.path}</Mono> <span className="text-[12px] text-subtle">{e.reason}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {central.length > 0 && (
          <div>
            <div className="mb-1 font-medium">Most used files</div>
            <ul className="space-y-1">
              {central.map((c) => (
                <li key={c.path}>
                  <Mono>{c.path}</Mono> <span className="text-[12px] text-subtle">used by {c.used_by} files</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {routes.length > 0 && (
          <details open={routes.length <= 10}>
            <summary className="cursor-pointer font-medium">
              {routes.length} HTTP route{routes.length === 1 ? "" : "s"}
            </summary>
            <ul className="mt-1 space-y-1">
              {routes.map((r, i) => (
                <li key={i}>
                  <Mono>{`${r.method} ${r.path}`}</Mono> <span className="break-all text-[12px] text-subtle">{`${r.file}:${r.line}`}</span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </Card>
  );
}

export default function ProjectTab({ project, act }: TabProps) {
  const { structure, understanding: u } = project;
  if (!structure) {
    return <Notice title="No project information">This project was uploaded before this page existed. Upload it again to see it.</Notice>;
  }
  return (
    <>
      <About project={project} act={act} />
      <Modules structure={structure} project={project} />
      {u && u.business_rules.length > 0 && (
        <Card title="Business rules">
          <p className="mb-2 text-[12.5px] text-muted">
            Each quoted line was found in your code. The descriptions are written by AI, so check them against the code.
          </p>
          <ul className="divide-y divide-border">
            {u.business_rules.map((r, i) => (
              <li key={i} className="py-2.5 text-[13px] leading-relaxed">
                <div>
                  <span className="font-medium">{r.title}.</span> <span className="text-muted">{r.description}</span>
                </div>
                <code className="mt-1 block overflow-x-auto whitespace-pre font-mono text-[12px]">{r.evidence}</code>
                <span className="break-all font-mono text-[11.5px] text-subtle">{`${r.file}:${r.line}`}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {u && u.workflows.length > 0 && (
        <Card title="Main workflows">
          <div className="grid gap-x-8 gap-y-5 md:grid-cols-2">
            {u.workflows.map((w, i) => (
              <div key={i} className="text-[13px] leading-relaxed">
                <div className="font-medium">{w.name}</div>
                <ol className="mt-1 list-decimal space-y-0.5 pl-5 text-muted">
                  {w.steps.map((s, j) => (
                    <li key={j}>{s}</li>
                  ))}
                </ol>
              </div>
            ))}
          </div>
        </Card>
      )}
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Dependencies structure={structure} />
        <div className="space-y-4">
          <StartsAndRoutes structure={structure} />
          <Findings structure={structure} />
          {u && u.open_questions.length > 0 && (
            <Card title="Questions the code doesn't answer">
              <div className="text-[13px] leading-relaxed text-muted">
                <Bullets items={u.open_questions} />
              </div>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
