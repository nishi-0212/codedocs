"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { engine, EngineError, forgetProject, rememberProject, type Project } from "@/lib/cleanup";
import { useApp } from "../app-context";
import { useCleanup } from "../cleanup-context";
import { useWorkspace } from "../workspace-context";
import PageHeader from "../PageHeader";
import { Segmented } from "../ui";
import { Icon } from "../icons";
import { Notice } from "./parts";
import ProjectTab from "./ProjectTab";
import OverviewTab from "./OverviewTab";
import IssuesTab, { NO_FILTERS, type IssueFilters } from "./IssuesTab";
import ReviewTab from "./ReviewTab";
import CompareTab from "./CompareTab";
import InsightsTab from "./InsightsTab";
import ReportTab from "./ReportTab";
import VerifyTab from "./VerifyTab";

export type Tab = "project" | "overview" | "issues" | "review" | "compare" | "insights" | "report" | "verify";

const POLL_MS = 2000;

/** What every tab gets. `act` runs an API call, then reloads the project; errors become a toast. */
export interface TabProps {
  project: Project;
  act: (fn: () => Promise<string | void>) => Promise<void>;
  refactor: (functionIds: string[] | null) => Promise<void>;
}

export default function ProjectView({ id }: { id: string }) {
  const router = useRouter();
  const { notify, askConfirm } = useApp();
  const { loadConfig } = useCleanup();
  const ws = useWorkspace();
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState<EngineError | null>(null);
  const [tab, setTab] = useState<Tab>("project");
  const [filters, setFilters] = useState<IssueFilters>(NO_FILTERS);
  const [reviewFile, setReviewFile] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const requestRef = useRef(0);

  const load = useCallback(async () => {
    const request = ++requestRef.current;
    try {
      const p = await engine<Project>(`/sessions/${encodeURIComponent(id)}`);
      if (request !== requestRef.current) return; // a newer load is on its way
      setProject(p);
      setError(null);
    } catch (e) {
      if (request !== requestRef.current) return;
      if ((e as EngineError).status === 404) forgetProject(id);
      setError(e as EngineError);
    }
  }, [id]);

  useEffect(() => {
    void load();
    loadConfig().catch(() => {}); // the load above already reports connection problems
    return () => {
      requestRef.current++;
    };
  }, [load, loadConfig]);

  const name = project?.name;
  useEffect(() => {
    if (name) rememberProject(id, name);
  }, [id, name]);

  const running = [project?.ai_job, project?.test_job, project?.understand_job, project?.advice_job].some((job) => job?.status === "running");
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(t);
  }, [running, load]);

  const open = useCallback((next: Tab) => {
    setTab(next);
    scrollRef.current?.scrollTo({ top: 0 });
  }, []);

  const act = useCallback<TabProps["act"]>(
    async (fn) => {
      try {
        const message = await fn();
        if (message) notify(message);
      } catch (e) {
        notify((e as Error).message);
      }
      await load();
    },
    [load, notify],
  );

  const refactor = useCallback<TabProps["refactor"]>(
    (functionIds) =>
      act(async () => {
        await engine(`/sessions/${id}/refactor`, { method: "POST", body: { function_ids: functionIds } });
        return "AI refactoring started";
      }),
    [act, id],
  );

  const documentProject = async () => {
    try {
      const { files, omitted } = await engine<{ files: { path: string; text: string }[]; omitted: string[] }>(`/sessions/${id}/sources`);
      if (!files.length) {
        notify("None of these files fit the documentation size limit");
        return;
      }
      ws.loadSources(files, project?.name ?? "");
      notify(
        omitted.length
          ? `Loaded ${files.length} of ${files.length + omitted.length} files: the rest don't fit in one document`
          : `Loaded ${files.length} file${files.length === 1 ? "" : "s"} with your accepted changes`,
      );
    } catch (e) {
      notify((e as Error).message);
    }
  };

  const remove = () =>
    askConfirm({
      title: "Delete this project?",
      body: "The uploaded files, the report and your review decisions are removed from the server. Download the cleaned project first if you need it.",
      confirmLabel: "Delete project",
      danger: true,
      onConfirm: async () => {
        try {
          await engine(`/sessions/${id}`, { method: "DELETE" });
          forgetProject(id);
          notify("Project deleted");
          router.push("/cleanup");
        } catch (e) {
          notify((e as Error).message);
        }
      },
    });

  const back = (
    <Link href="/cleanup" className="inline-flex flex-none items-center gap-1.5 text-[13px] text-muted transition-colors hover:text-fg">
      <Icon.ArrowLeft className="h-3.5 w-3.5" />
      Clean up
    </Link>
  );

  if (!project) {
    return (
      <>
        <PageHeader left={back} progress={!error} />
        <div className="mx-auto w-full max-w-[820px] space-y-3 px-6 py-10">
          {error ? (
            <Notice
              tone="rose"
              title={error.status === 404 ? "Project not found" : "Couldn't open the project"}
              action={
                error.status !== 404 && (
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => void load()}>
                    Retry
                  </button>
                )
              }
            >
              {error.status === 404 ? "Projects are deleted after about a day. Upload it again to continue." : error.message}
            </Notice>
          ) : (
            [40, 100, 90, 70].map((w) => <div key={w} className="skeleton h-5" style={{ width: `${w}%` }} />)
          )}
        </div>
      </>
    );
  }

  const tabProps: TabProps = { project, act, refactor };
  const pending = project.dashboard.suggestions_by_status.pending;

  return (
    <>
      <PageHeader
        progress={running}
        left={
          <>
            {back}
            <span className="text-subtle">/</span>
            <span className="truncate text-[13px] font-medium">{project.name}</span>
          </>
        }
        right={
          <>
            <button type="button" className="icon-btn hover:!text-danger" title="Delete project" aria-label="Delete project" onClick={remove}>
              <Icon.Trash className="h-3.5 w-3.5" />
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => void documentProject()} title="Write documentation for this project, including accepted changes">
              <Icon.File className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Document project</span>
            </button>
          </>
        }
      />
      <div className="no-scrollbar flex flex-none overflow-x-auto border-b [&>*]:flex-none border-border px-3 py-2 md:px-4">
        <Segmented<Tab>
          role="tablist"
          label="Project"
          value={tab}
          onChange={open}
          options={[
            { value: "project", label: "Project" },
            { value: "overview", label: "Overview" },
            { value: "issues", label: `Issues ${project.issues.length}` },
            { value: "review", label: pending ? `Review ${pending}` : "Review" },
            { value: "compare", label: "Compare" },
            { value: "insights", label: "Insights" },
            { value: "report", label: "Report" },
            { value: "verify", label: "Download" },
          ]}
        />
      </div>
      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-[1240px] space-y-4 px-4 py-6 md:px-8" role="tabpanel">
          {error && <Notice tone="rose">{error.message}</Notice>}
          {tab === "project" && <ProjectTab {...tabProps} />}
          {tab === "overview" && (
            <OverviewTab
              {...tabProps}
              onCategory={(category) => {
                setFilters({ ...NO_FILTERS, category });
                open("issues");
              }}
              onReview={() => open("review")}
            />
          )}
          {tab === "issues" && (
            <IssuesTab
              {...tabProps}
              filters={filters}
              setFilters={setFilters}
              onReview={(file) => {
                setReviewFile(file);
                open("review");
              }}
            />
          )}
          {tab === "review" && <ReviewTab {...tabProps} file={reviewFile} setFile={setReviewFile} />}
          {tab === "compare" && <CompareTab {...tabProps} onReview={() => open("review")} onTests={() => open("verify")} />}
          {tab === "insights" && <InsightsTab {...tabProps} />}
          {tab === "report" && <ReportTab {...tabProps} open={open} />}
          {tab === "verify" && <VerifyTab {...tabProps} />}
        </div>
      </div>
    </>
  );
}
