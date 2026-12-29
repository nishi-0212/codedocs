"use client";

import { useMemo, useState } from "react";
import { CATEGORY_LABELS, engine, type Issue } from "@/lib/cleanup";
import { useApp } from "../app-context";
import { useCleanup } from "../cleanup-context";
import { Select } from "../ui";
import { CategoryChip, CodeLines, SeverityChip } from "./parts";
import type { TabProps } from "./ProjectView";

export interface IssueFilters {
  category: string;
  severity: string;
  file: string;
  q: string;
}

export const NO_FILTERS: IssueFilters = { category: "", severity: "", file: "", q: "" };

const PAGE = 100;

function IssueCard({ issue: i, project, refactor, onReview }: { issue: Issue; onReview: (file: string) => void } & Omit<TabProps, "act">) {
  const { notify } = useApp();
  const { config } = useCleanup();
  const [snippet, setSnippet] = useState<{ text: string; from: number } | null>(null);
  const suggestions = project.suggestions.filter((s) => s.issue_ids.includes(i.id));
  const fn = i.function_id ? project.functions.find((f) => f.id === i.function_id) : undefined;
  const tried = fn && project.suggestions.some((s) => s.source === "ai" && s.symbol === fn.qualname && s.file === fn.file);

  const toggle = async () => {
    if (snippet) {
      setSnippet(null);
      return;
    }
    try {
      const { text } = await engine<{ text: string }>(`/sessions/${project.id}/file?path=${encodeURIComponent(i.file)}`);
      const lines = text.split("\n");
      const from = Math.max(1, i.line - 3);
      setSnippet({ text: lines.slice(from - 1, Math.min(lines.length, i.end_line + 3, from + 80)).join("\n"), from });
    } catch (e) {
      notify((e as Error).message);
    }
  };

  return (
    <article className="card p-4 text-[13px] leading-relaxed">
      <div className="flex flex-wrap items-center gap-2">
        <SeverityChip value={i.severity} />
        <CategoryChip value={i.category} />
        <h4 className="font-medium">{i.title}</h4>
        <span className="font-mono text-[11.5px] text-subtle">
          line {i.line}
          {i.end_line !== i.line ? `-${i.end_line}` : ""}
        </span>
      </div>
      <p className="mt-2">{i.message}</p>
      <p className="mt-1 text-muted">{i.suggestion}</p>
      {i.related.length > 0 && (
        <p className="mt-1 break-all font-mono text-[12px] text-subtle">
          Also at {i.related.map((r) => `${r.file}:${r.line}-${r.end_line}`).join(", ")}
        </p>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        <button type="button" className="btn btn-ghost btn-sm" aria-expanded={!!snippet} onClick={() => void toggle()}>
          {snippet ? "Hide code" : "View code"}
        </button>
        {suggestions.length > 0 && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onReview(suggestions[0].file)}>
            Review fix
          </button>
        )}
        {fn && !tried && config?.ai_available && i.category !== "unused_import" && (
          <button type="button" className="btn btn-ghost btn-sm" disabled={project.ai_job.status === "running"} onClick={() => void refactor([fn.id])}>
            Refactor {fn.qualname} with AI
          </button>
        )}
      </div>
      {snippet && (
        <div className="mt-3">
          <CodeLines text={snippet.text} start={snippet.from} highlight={[i.line, i.end_line]} />
        </div>
      )}
    </article>
  );
}

export default function IssuesTab({
  project,
  refactor,
  filters: f,
  setFilters,
  onReview,
}: TabProps & { filters: IssueFilters; setFilters: (f: IssueFilters) => void; onReview: (file: string) => void }) {
  const [limit, setLimit] = useState(PAGE);
  const set = (patch: Partial<IssueFilters>) => {
    setLimit(PAGE);
    setFilters({ ...f, ...patch });
  };
  const { files, categories } = useMemo(
    () => ({
      files: [...new Set(project.issues.map((i) => i.file))].sort(),
      categories: [...new Set(project.issues.map((i) => i.category))],
    }),
    [project.issues],
  );
  const shown = useMemo(() => {
    const q = f.q.toLowerCase();
    return project.issues
      .filter(
        (i) =>
          (!f.category || i.category === f.category) &&
          (!f.severity || i.severity === f.severity) &&
          (!f.file || i.file === f.file) &&
          (!q || `${i.title} ${i.message} ${i.file}`.toLowerCase().includes(q)),
      );
  }, [project.issues, f]);

  const groups = new Map<string, Issue[]>();
  for (const i of shown.slice(0, limit)) groups.set(i.file, [...(groups.get(i.file) ?? []), i]);

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <Select label="Type" value={f.category} onChange={(category) => set({ category })} options={[{ value: "", label: "All types" }, ...categories.map((c) => ({ value: c, label: CATEGORY_LABELS[c] ?? c }))]} />
        <Select
          label="Severity"
          value={f.severity}
          onChange={(severity) => set({ severity })}
          options={[
            { value: "", label: "All severities" },
            { value: "high", label: "High" },
            { value: "medium", label: "Medium" },
            { value: "low", label: "Low" },
          ]}
        />
        <Select label="File" className="max-w-[260px]" value={f.file} onChange={(file) => set({ file })} options={[{ value: "", label: "All files" }, ...files.map((x) => ({ value: x, label: x }))]} />
        <input className="field w-[180px]" type="search" placeholder="Search issues" aria-label="Search issues" value={f.q} onChange={(e) => set({ q: e.target.value })} />
        <span className="ml-auto text-[12px] text-subtle">
          {shown.length} of {project.issues.length}
        </span>
      </div>
      {shown.length === 0 && <p className="py-16 text-center text-[13px] text-muted">{project.issues.length ? "No issues match these filters." : "No issues found."}</p>}
      {[...groups].map(([file, issues]) => (
        <section key={file} className="space-y-2">
          <h3 className="break-all pt-2 font-mono text-[12.5px] text-muted">{file}</h3>
          {issues.map((i) => (
            <IssueCard key={i.id} issue={i} project={project} refactor={refactor} onReview={onReview} />
          ))}
        </section>
      ))}
      {shown.length > limit && (
        <button type="button" className="btn btn-ghost mx-auto !flex" onClick={() => setLimit(limit + PAGE)}>
          Show more
        </button>
      )}
    </>
  );
}
