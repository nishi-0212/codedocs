"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { CLEANUP_LANGS, engine, EngineError, type EngineConfig, type QuickResult } from "@/lib/cleanup";
import {
  addProject, addSnippet, dropAllSnippets, dropProject, dropSnippet, readProjects, readSnippets,
  type RecentProject, type RecentSnippet,
} from "@/lib/cleanup-recents";
import { detectLanguage } from "@/lib/languages";
import { deriveTitle, uid } from "@/lib/utils";
import { useApp } from "./app-context";

interface CleanupCtx {
  code: string;
  setCode: (v: string) => void;
  language: string;
  setLanguage: (v: string) => void;
  /** The language that will be used, or null when it is not one the engine supports. */
  effectiveLang: string | null;
  result: QuickResult | null;
  clearResult: () => void;
  busy: boolean;
  error: string | null;
  setError: (v: string | null) => void;
  clean: () => Promise<void>;
  stop: () => void;
  /** Opens the cleanup page with this code filled in. */
  openWith: (code: string, language: string) => void;
  config: EngineConfig | null;
  /** Loads the engine's settings once. Also wakes the engine if its host put it to sleep. */
  loadConfig: () => Promise<EngineConfig>;

  /** Projects and pasted-code cleanups to list as recent, newest first. */
  projects: RecentProject[];
  snippets: RecentSnippet[];
  /** The saved cleanup whose result is open, if any. */
  snippetId: string | null;
  rememberProject: (id: string, name: string) => void;
  forgetProject: (id: string) => void;
  /** Asks first, then deletes the project from the server. */
  deleteProject: (id: string) => void;
  openSnippet: (s: RecentSnippet) => void;
  deleteSnippet: (s: RecentSnippet) => void;
  /** Asks first, then clears everything in the sidebar's recent list. */
  clearRecents: () => void;
}

const Ctx = createContext<CleanupCtx | null>(null);

export function useCleanup(): CleanupCtx {
  const v = useContext(Ctx);
  if (!v) throw new Error("useCleanup must be used inside <CleanupProvider>");
  return v;
}

export function CleanupProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { notify, askConfirm, items: docs, clearDocs } = useApp();
  const [code, setCode] = useState("");
  const [language, setLanguage] = useState("auto");
  const [result, setResult] = useState<QuickResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [config, setConfig] = useState<EngineConfig | null>(null);
  const [projects, setProjects] = useState<RecentProject[]>([]);
  const [snippets, setSnippets] = useState<RecentSnippet[]>([]);
  const [snippetId, setSnippetId] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const configRef = useRef<Promise<EngineConfig> | null>(null);

  const refresh = useCallback(() => {
    setProjects(readProjects());
    setSnippets(readSnippets());
  }, []);

  useEffect(() => {
    refresh();
    window.addEventListener("storage", refresh); // changes made in another tab
    return () => window.removeEventListener("storage", refresh);
  }, [refresh]);

  const effectiveLang = useMemo(() => {
    if (language !== "auto") return language;
    const found = detectLanguage(code);
    return found && found in CLEANUP_LANGS ? found : null;
  }, [code, language]);

  const loadConfig = useCallback(() => {
    configRef.current ??= engine<EngineConfig>("/config").then(
      (c) => {
        setConfig(c);
        return c;
      },
      (e) => {
        configRef.current = null; // allow a retry
        throw e;
      },
    );
    return configRef.current;
  }, []);

  const stop = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setBusy(false);
  }, []);

  const clean = useCallback(async () => {
    if (abortRef.current) return;
    if (!code.trim()) {
      notify("Paste some code first");
      return;
    }
    if (!effectiveLang) {
      setError("Couldn't tell which supported language this is. Pick Python, JavaScript, TypeScript, Java or PHP.");
      return;
    }
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setBusy(true);
    setError(null);
    try {
      const r = await engine<QuickResult>("/quick-clean", {
        method: "POST",
        body: { code, filename: `snippet.${CLEANUP_LANGS[effectiveLang].ext}` },
        signal: ctrl.signal,
      });
      if (abortRef.current === ctrl) {
        const id = uid();
        addSnippet({ id, title: deriveTitle(code), createdAt: Date.now(), language, result: r });
        refresh();
        setResult(r);
        setSnippetId(id);
      }
    } catch (e) {
      if (abortRef.current === ctrl) setError((e as Error).message);
    } finally {
      if (abortRef.current === ctrl) {
        abortRef.current = null;
        setBusy(false);
      }
    }
  }, [code, language, effectiveLang, notify, refresh]);

  const clearResult = useCallback(() => {
    setResult(null);
    setSnippetId(null);
  }, []);

  const openWith = useCallback(
    (text: string, lang: string) => {
      stop();
      setCode(text);
      setLanguage(lang in CLEANUP_LANGS ? lang : "auto");
      clearResult();
      setError(null);
      router.push("/cleanup");
    },
    [router, stop, clearResult],
  );

  const rememberProject = useCallback(
    (id: string, name: string) => {
      addProject(id, name);
      refresh();
    },
    [refresh],
  );

  const forgetProject = useCallback(
    (id: string) => {
      dropProject(id);
      refresh();
    },
    [refresh],
  );

  /** Deletes a project from the server; one that already expired counts as deleted. */
  const removeProject = useCallback(
    async (id: string) => {
      try {
        await engine(`/sessions/${encodeURIComponent(id)}`, { method: "DELETE" });
      } catch (e) {
        if ((e as EngineError).status !== 404) throw e;
      }
      forgetProject(id);
      if (new URLSearchParams(window.location.search).get("p") === id) router.push("/cleanup");
    },
    [forgetProject, router],
  );

  const deleteProject = useCallback(
    (id: string) =>
      askConfirm({
        title: "Delete this project?",
        body: "The uploaded files, the report and your review decisions are removed from the server. Download the cleaned project first if you need it.",
        confirmLabel: "Delete project",
        danger: true,
        onConfirm: async () => {
          try {
            await removeProject(id);
            notify("Project deleted");
          } catch (e) {
            notify((e as Error).message);
          }
        },
      }),
    [askConfirm, notify, removeProject],
  );

  const openSnippet = useCallback(
    (s: RecentSnippet) => {
      stop();
      setCode(s.result.original);
      setLanguage(s.language);
      setError(null);
      setResult(s.result);
      setSnippetId(s.id);
      router.push("/cleanup");
    },
    [router, stop],
  );

  const deleteSnippet = useCallback(
    (s: RecentSnippet) => {
      dropSnippet(s.id);
      refresh();
      if (s.id === snippetId) clearResult();
      notify("Cleanup deleted", {
        label: "Undo",
        run: () => {
          addSnippet(s);
          refresh();
        },
      });
    },
    [snippetId, clearResult, notify, refresh],
  );

  const clearRecents = useCallback(() => {
    const count = (n: number, what: string) => (n ? [`${n} ${what}${n === 1 ? "" : "s"}`] : []);
    const parts = [
      ...count(docs.length, "saved document"),
      ...count(snippets.length, "pasted-code cleanup"),
      ...count(projects.length, "uploaded project"),
    ];
    if (!parts.length) return;
    askConfirm({
      title: "Clear all recents?",
      body:
        `This permanently deletes ${parts.join(", ")}.` +
        (projects.length ? " Projects are also deleted from the server, with their reports and your review decisions." : "") +
        " This can't be undone.",
      confirmLabel: "Clear all",
      danger: true,
      onConfirm: async () => {
        clearDocs();
        dropAllSnippets();
        refresh();
        if (snippetId) clearResult();
        const done = await Promise.allSettled(projects.map((p) => removeProject(p.id)));
        const failed = done.filter((d) => d.status === "rejected").length;
        notify(failed ? `Couldn't delete ${failed} project${failed === 1 ? "" : "s"}. Try again.` : "Recents cleared");
      },
    });
  }, [docs, snippets, projects, snippetId, askConfirm, clearDocs, clearResult, notify, refresh, removeProject]);

  const value = useMemo<CleanupCtx>(
    () => ({
      code, setCode, language, setLanguage, effectiveLang, result, clearResult, busy, error, setError,
      clean, stop, openWith, config, loadConfig,
      projects, snippets, snippetId, rememberProject, forgetProject, deleteProject, openSnippet, deleteSnippet, clearRecents,
    }),
    [
      code, language, effectiveLang, result, clearResult, busy, error, clean, stop, openWith, config, loadConfig,
      projects, snippets, snippetId, rememberProject, forgetProject, deleteProject, openSnippet, deleteSnippet, clearRecents,
    ],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
