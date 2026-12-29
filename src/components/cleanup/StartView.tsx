"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { CLEANUP_LANGS, recentProjects, uploadProject, type RecentProject, type UploadItem } from "@/lib/cleanup";
import { timeAgo } from "@/lib/utils";
import { useApp } from "../app-context";
import { useCleanup } from "../cleanup-context";
import PageHeader from "../PageHeader";
import { Chip, Select } from "../ui";
import { Icon } from "../icons";
import { Notice } from "./parts";

const CodeEditor = dynamic(() => import("../CodeEditor"), { ssr: false });

const SAMPLE = `import os
import json

def load_orders(path):
    try:
        f = open(path)
        data = json.loads(f.read())
        result = []
        for o in data:
            if o != None:
                if o["qty"] > 0:
                    if o["price"] > 0:
                        result.append(o["qty"] * o["price"])
        return result
    except:
        return None
`;

export default function StartView() {
  const router = useRouter();
  const { modKey } = useApp();
  const c = useCleanup();
  const [progress, setProgress] = useState<string | null>(null);
  const [waking, setWaking] = useState(false);
  const [drag, setDrag] = useState(false);
  const [recent, setRecent] = useState<RecentProject[]>([]);
  const zipRef = useRef<HTMLInputElement>(null);
  const filesRef = useRef<HTMLInputElement>(null);
  const folderRef = useRef<HTMLInputElement>(null);
  const { loadConfig, setError, config } = c;

  useEffect(() => {
    setRecent(recentProjects());
    let live = true;
    const slow = setTimeout(() => setWaking(true), 2500);
    loadConfig()
      .catch((e: Error) => live && setError(e.message))
      .finally(() => {
        clearTimeout(slow);
        if (live) setWaking(false);
      });
    return () => {
      live = false;
      clearTimeout(slow);
    };
  }, [loadConfig, setError]);

  const upload = async (items: UploadItem[]) => {
    if (!items.length || progress) return;
    setError(null);
    setProgress("Connecting…");
    try {
      const cfg = await loadConfig();
      const size = items.reduce((n, i) => n + i.file.size, 0);
      if (size > cfg.max_upload_mb * 1024 * 1024) throw new Error(`That's larger than the ${cfg.max_upload_mb} MB upload limit.`);
      const id = await uploadProject(items, (f) =>
        setProgress(f < 1 ? `Uploading… ${Math.round(f * 100)}%` : "Extracting and analyzing…"),
      );
      router.push(`/cleanup?p=${id}`);
    } catch (e) {
      setError((e as Error).message);
      setProgress(null);
    }
  };

  const onPick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const items = Array.from(e.target.files ?? [], (file) => ({ file, path: file.webkitRelativePath || file.name }));
    e.target.value = "";
    void upload(items);
  };

  return (
    <>
      <PageHeader
        progress={c.busy || !!progress}
        left={<span className="text-[13px] font-medium">Clean up</span>}
        right={
          config && (
            <Chip tone={config.ai_available ? "mint" : "peach"} dot>
              {config.ai_available ? "AI on" : "AI off"}
            </Chip>
          )
        }
      />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-[1120px] space-y-5 px-4 py-7 md:px-8">
          <div>
            <h1 className="text-[26px] font-semibold tracking-[-0.03em]">Clean up code</h1>
            <p className="mt-1 text-[13.5px] text-muted">
              Find problems, get simpler code, and review every change before you use it. Works with Python, JavaScript, TypeScript, Java and PHP.
            </p>
          </div>

          {waking && (
            <Notice tone="sky" title="Starting the cleanup engine…">
              This can take up to a minute if it hasn&apos;t been used for a while.
            </Notice>
          )}
          {c.error && <Notice tone="rose">{c.error}</Notice>}

          <div className="grid gap-4 lg:grid-cols-[1.5fr_1fr]">
            <section className="card flex min-w-0 flex-col overflow-hidden" aria-label="Paste code">
              <div className="flex h-11 flex-none items-center justify-between gap-2 border-b border-border px-3">
                <span className="text-[13px] font-medium">Paste code</span>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    className="btn btn-quiet btn-sm"
                    onClick={() => {
                      c.setCode(SAMPLE);
                      c.setLanguage("auto");
                      setError(null);
                    }}
                  >
                    <Icon.Sparkle className="h-3.5 w-3.5" />
                    Example
                  </button>
                  <Select
                    label="Language"
                    value={c.language}
                    onChange={c.setLanguage}
                    options={[
                      {
                        value: "auto",
                        label: c.language === "auto" && c.effectiveLang ? `Auto · ${CLEANUP_LANGS[c.effectiveLang].label}` : "Auto-detect",
                      },
                      ...Object.entries(CLEANUP_LANGS).map(([value, l]) => ({ value, label: l.label })),
                    ]}
                  />
                </div>
              </div>
              <div className="relative h-[340px]">
                <CodeEditor
                  value={c.code}
                  onChange={c.setCode}
                  language={c.effectiveLang ?? "auto"}
                  onSubmit={() => void c.clean()}
                  placeholderText="Paste a function, a class or a whole file…"
                />
              </div>
              <div className="flex flex-none items-center justify-between gap-3 border-t border-border px-3 py-2">
                <span className="text-[11.5px] text-subtle">Up to 800 lines. Your code is never run.</span>
                <button
                  type="button"
                  className={`btn ${c.busy ? "btn-live" : "btn-primary"}`}
                  onClick={c.busy ? c.stop : () => void c.clean()}
                  disabled={!c.busy && !c.code.trim()}
                >
                  {c.busy ? <Icon.Stop className="h-3 w-3" /> : <Icon.Sparkle className="h-3.5 w-3.5" />}
                  {c.busy ? "Stop cleaning" : "Clean code"}
                  {!c.busy && <span className="kbd hidden md:inline-flex">{modKey}↵</span>}
                </button>
              </div>
            </section>

            <div className="space-y-4">
              <section
                className="card p-6 text-center"
                style={{ borderStyle: "dashed", ...(drag ? { borderColor: "var(--accent-line)", background: "var(--accent-soft)" } : {}) }}
                aria-label="Upload a project"
                onDragOver={(e) => {
                  e.preventDefault();
                  setDrag(true);
                }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDrag(false);
                  void upload(Array.from(e.dataTransfer.files, (file) => ({ file, path: file.name })));
                }}
              >
                <Icon.Upload className="mx-auto h-5 w-5 text-lavender" />
                <h2 className="mt-3 text-[15px] font-semibold tracking-[-0.01em]">Or upload a project</h2>
                <p className="mt-1.5 text-[12.5px] leading-relaxed text-muted">
                  Get a full report, accept or reject each change, then download the cleaned project.
                </p>
                {progress ? (
                  <p className="mt-5 text-[13px] text-muted" role="status">
                    {progress}
                  </p>
                ) : (
                  <div className="mt-5 flex flex-wrap justify-center gap-2">
                    <button type="button" className="btn btn-primary" onClick={() => zipRef.current?.click()}>
                      Choose ZIP
                    </button>
                    <button type="button" className="btn btn-ghost" onClick={() => filesRef.current?.click()}>
                      Files
                    </button>
                    <button type="button" className="btn btn-ghost" onClick={() => folderRef.current?.click()}>
                      Folder
                    </button>
                  </div>
                )}
                <p className="mt-4 text-[11.5px] leading-relaxed text-subtle">
                  {config ? `Up to ${config.max_upload_mb} MB. ` : ""}Kept on the server for about a day, then deleted. You can delete it sooner.
                </p>
                <input ref={zipRef} type="file" accept=".zip" hidden aria-label="Choose a ZIP file" onChange={onPick} />
                <input ref={filesRef} type="file" multiple hidden aria-label="Choose files" onChange={onPick} />
                <input ref={folderRef} type="file" multiple hidden aria-label="Choose a folder" onChange={onPick} {...{ webkitdirectory: "" }} />
              </section>

              {recent.length > 0 && (
                <section className="card p-4">
                  <h2 className="mb-2 text-[13px] font-semibold">Recent projects</h2>
                  {recent.map((p) => (
                    <Link
                      key={p.id}
                      href={`/cleanup?p=${p.id}`}
                      className="flex items-center justify-between gap-3 rounded-lg px-2 py-1.5 text-[13px] text-muted transition-colors hover:bg-hover hover:text-fg"
                    >
                      <span className="truncate">{p.name}</span>
                      <span className="flex-none text-[11.5px] text-subtle">{timeAgo(p.openedAt)}</span>
                    </Link>
                  ))}
                </section>
              )}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
