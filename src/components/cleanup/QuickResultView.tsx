"use client";

import { CLEANUP_LANGS, PROVIDER_NAMES, type QuickResult } from "@/lib/cleanup";
import { saveText } from "@/lib/utils";
import { useCleanup } from "../cleanup-context";
import { useWorkspace } from "../workspace-context";
import PageHeader from "../PageHeader";
import { Chip } from "../ui";
import { Icon } from "../icons";
import { Bullets, Card, CodeLines, Notice, RiskChip, SeverityChip, SideBySide } from "./parts";

export default function QuickResultView({ result: r }: { result: QuickResult }) {
  const { clearResult, config } = useCleanup();
  const ws = useWorkspace();
  const warnings = [...r.warnings, ...r.risk_notes];
  const by = r.mode === "ai" ? (PROVIDER_NAMES[r.ai_provider ?? ""] ?? "AI") : "rule-based checks";

  return (
    <>
      <PageHeader
        left={
          <button type="button" onClick={clearResult} className="inline-flex items-center gap-1.5 text-[13px] text-muted transition-colors hover:text-fg">
            <Icon.ArrowLeft className="h-3.5 w-3.5" />
            Back to code
          </button>
        }
        right={
          <>
            {r.changed && (
              <button type="button" className="btn btn-ghost" onClick={() => saveText(r.cleaned, r.filename)} aria-label="Download cleaned code">
                <Icon.Download className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Download</span>
              </button>
            )}
            <button type="button" className="btn btn-ghost" onClick={() => ws.loadCode(r.cleaned, r.language)}>
              <Icon.File className="h-3.5 w-3.5" />
              Document it
            </button>
            {r.changed && (
              <button type="button" className="btn btn-primary" onClick={() => void ws.copyText(r.cleaned, "Cleaned code copied")}>
                <Icon.Copy className="h-3.5 w-3.5" />
                Copy
              </button>
            )}
          </>
        }
      />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-[1240px] space-y-4 px-4 py-7 md:px-8">
          <div>
            <h1 className="text-[24px] font-semibold tracking-[-0.03em]">{r.changed ? "Cleaned code" : "No changes needed"}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <Chip>{CLEANUP_LANGS[r.language]?.label ?? r.language}</Chip>
              <Chip>By {by}</Chip>
              {r.changed && <RiskChip value={r.risk} />}
            </div>
            <p className="mt-3 max-w-[820px] text-[13.5px] leading-relaxed text-muted">
              {r.summary || (r.changed ? "" : "Nothing here is worth changing safely.")}
            </p>
          </div>

          {r.ai_error ? (
            <Notice>{r.ai_error}</Notice>
          ) : (
            r.mode === "rules" && config && !config.ai_available && <Notice>AI is off on this server, so only safe rule-based fixes were applied.</Notice>
          )}
          {r.changed && warnings.length > 0 && (
            <Notice tone={r.risk === "high" ? "rose" : "peach"} title="Check before using">
              <Bullets items={warnings} />
            </Notice>
          )}

          {r.changed ? <SideBySide rows={r.rows} rightLabel="Cleaned" /> : <CodeLines text={r.original} />}

          {r.changed && r.changes.length > 0 && (
            <Card title="What changed and why">
              <div className="text-[13px] leading-relaxed text-muted">
                <Bullets items={r.changes} />
              </div>
            </Card>
          )}
          {r.issues.length > 0 && (
            <Card title={`Problems found in the original (${r.issues.length})`}>
              <ul className="divide-y divide-border">
                {r.issues.map((i, n) => (
                  <li key={n} className="flex flex-wrap items-start gap-x-3 gap-y-1.5 py-2.5 text-[13px] sm:flex-nowrap">
                    <span className="w-16 flex-none pt-0.5 font-mono text-[11.5px] text-subtle">
                      L{i.line}
                      {i.end_line > i.line ? `-${i.end_line}` : ""}
                    </span>
                    <SeverityChip value={i.severity} />
                    <div className="min-w-0 leading-relaxed">
                      <span className="font-medium">{i.title}</span>
                      <div className="text-muted">{i.message}</div>
                      {i.how_fixed && <div className="text-success">{i.how_fixed}</div>}
                    </div>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          {r.changed && (
            <p className="pb-8 text-[12px] text-subtle">
              Checked for syntax and for renamed or missing functions, but not run. Test it before relying on it.
            </p>
          )}
        </div>
      </div>
    </>
  );
}
