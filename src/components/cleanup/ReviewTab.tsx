"use client";

import { useState } from "react";
import { engine, type Suggestion, type SuggestionStatus } from "@/lib/cleanup";
import type { Tone } from "@/lib/styles";
import { useCleanup } from "../cleanup-context";
import { Chip, Segmented } from "../ui";
import { Icon } from "../icons";
import { Bullets, Notice, RiskChip, SideBySide, UnifiedDiff } from "./parts";
import type { TabProps } from "./ProjectView";

const STATUS_TONE: Partial<Record<SuggestionStatus, Tone>> = { accepted: "mint", rejected: "rose", invalid: "rose" };

function SuggestionCard({ s, project, act }: { s: Suggestion } & Pick<TabProps, "project" | "act">) {
  const { config } = useCleanup();
  const [view, setView] = useState<"split" | "unified">("split");
  const failed = s.validation.checks.filter((c) => !c.ok);
  const invalid = s.status === "invalid";

  const decide = (status: "accepted" | "rejected") =>
    act(async () => {
      await engine(`/sessions/${project.id}/suggestions/${s.id}`, {
        method: "POST",
        body: { status: s.status === status ? "pending" : status }, // clicking again undoes the decision
      });
    });

  return (
    <article className={`card space-y-3 p-4 text-[13px] leading-relaxed ${s.status === "rejected" ? "opacity-70" : ""}`}>
      <div className="flex flex-wrap items-center gap-2">
        <Chip tone="lavender">{s.source === "ai" ? "AI" : "Rule"}</Chip>
        <h4 className="text-[14px] font-medium">{s.title}</h4>
        <span className="font-mono text-[11.5px] text-subtle">
          lines {s.start_line}-{s.end_line}
        </span>
        <RiskChip value={s.risk} />
        {s.status !== "pending" && <Chip tone={STATUS_TONE[s.status]}>{s.status}</Chip>}
        {!invalid && (
          <div className="ml-auto flex gap-2">
            <button type="button" className="btn btn-ghost btn-sm btn-danger" aria-pressed={s.status === "rejected"} onClick={() => void decide("rejected")}>
              {s.status === "rejected" ? "Undo reject" : "Reject"}
            </button>
            <button
              type="button"
              className={`btn btn-sm ${s.status === "accepted" ? "btn-ghost" : "btn-primary"}`}
              aria-pressed={s.status === "accepted"}
              onClick={() => void decide("accepted")}
            >
              {s.status === "accepted" ? "Undo accept" : "Accept"}
            </button>
          </div>
        )}
      </div>

      {invalid ? (
        <Notice tone="rose" title="This proposal failed validation and can't be accepted.">
          <Bullets items={failed.map((c) => `${c.name}: ${c.detail}`)} />
        </Notice>
      ) : (
        (s.may_break || s.risk_notes.length > 0) && (
          <Notice
            tone={s.may_break ? "peach" : "sky"}
            title={s.may_break ? `This could change how the code behaves. Review it carefully${config?.test_execution ? " and run the tests" : ""}.` : "Good to know"}
          >
            {s.risk_notes.length > 0 && <Bullets items={s.risk_notes} />}
          </Notice>
        )
      )}

      <p>{s.summary}</p>
      {s.changes.length > 0 && (
        <div className="text-muted">
          <Bullets items={s.changes} />
        </div>
      )}
      {s.explanations.length > 0 && (
        <details>
          <summary className="cursor-pointer text-muted">Issues addressed ({s.explanations.length})</summary>
          <ul className="mt-2 space-y-2">
            {s.explanations.map((e, i) => (
              <li key={i}>
                <span className="font-medium">{project.issues.find((x) => x.id === e.issue_id)?.title ?? "Issue"}</span>
                <div className="text-muted">
                  {e.explanation} {e.how_fixed}
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-[12px]">
          {s.validation.checks.map((c, i) => (
            <span key={i} title={c.detail} className={`inline-flex items-center gap-1 ${c.ok ? "text-success" : "text-danger"}`}>
              {c.ok ? <Icon.Check className="h-3 w-3" /> : <Icon.Close className="h-3 w-3" />}
              {c.name}
            </span>
          ))}
        </div>
        <Segmented
          label="Diff view"
          value={view}
          onChange={setView}
          options={[
            { value: "split", label: "Side by side" },
            { value: "unified", label: "Unified" },
          ]}
        />
      </div>
      {view === "split" ? <SideBySide rows={s.rows} /> : <UnifiedDiff diff={s.diff || "(no textual change)"} />}
    </article>
  );
}

export default function ReviewTab({ project, act, file, setFile }: TabProps & { file: string | null; setFile: (f: string) => void }) {
  const { config } = useCleanup();
  const byFile = new Map<string, Suggestion[]>();
  for (const s of project.suggestions) byFile.set(s.file, [...(byFile.get(s.file) ?? []), s]);
  const files = [...byFile.keys()].sort();

  if (!files.length) {
    return (
      <p className="py-16 text-center text-[13px] text-muted">
        {config?.ai_available ? "No suggested changes yet. Start AI refactoring from the Overview." : "No suggested changes. The rule-based fixes found nothing to change."}
      </p>
    );
  }

  const current = file && byFile.has(file) ? file : files[0];
  const suggestions = byFile.get(current)!;

  const bulk = (status: "accepted" | "rejected", scope: string | null) =>
    act(async () => {
      const r = await engine<{ changed: number; skipped_conflicts: number }>(`/sessions/${project.id}/suggestions/bulk`, {
        method: "POST",
        body: { status, file: scope, max_risk: status === "accepted" ? "low" : "high" },
      });
      return `${r.changed} change${r.changed === 1 ? "" : "s"} ${status}${r.skipped_conflicts ? `, ${r.skipped_conflicts} skipped because they overlap` : ""}`;
    });

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[250px_minmax(0,1fr)]">
      <nav aria-label="Files with changes" className="card max-h-[40vh] overflow-y-auto p-1.5 lg:sticky lg:top-0 lg:max-h-[75vh]">
        {files.map((f) => {
          const list = byFile.get(f)!;
          const pending = list.filter((s) => s.status === "pending").length;
          return (
            <button
              key={f}
              type="button"
              onClick={() => setFile(f)}
              aria-current={f === current}
              className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left transition-colors ${f === current ? "bg-active text-fg" : "text-muted hover:bg-hover"}`}
            >
              <span className="min-w-0 break-all font-mono text-[12px]">{f}</span>
              {pending ? <span className="flex-none text-[11.5px] text-subtle">{pending}</span> : <Icon.Check className="h-3 w-3 flex-none text-success" />}
            </button>
          );
        })}
      </nav>
      <div className="min-w-0 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="mr-auto break-all font-mono text-[13px]">{current}</h3>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => void bulk("rejected", current)}>
            Reject all in file
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => void bulk("accepted", current)}>
            Accept low-risk in file
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => void bulk("accepted", null)}>
            Accept low-risk everywhere
          </button>
        </div>
        {suggestions.map((s) => (
          <SuggestionCard key={s.id} s={s} project={project} act={act} />
        ))}
      </div>
    </div>
  );
}
