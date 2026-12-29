"use client";

import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { CLEANUP_LANGS, engine, type EngineConfig, type QuickResult } from "@/lib/cleanup";
import { detectLanguage } from "@/lib/languages";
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
}

const Ctx = createContext<CleanupCtx | null>(null);

export function useCleanup(): CleanupCtx {
  const v = useContext(Ctx);
  if (!v) throw new Error("useCleanup must be used inside <CleanupProvider>");
  return v;
}

export function CleanupProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { notify } = useApp();
  const [code, setCode] = useState("");
  const [language, setLanguage] = useState("auto");
  const [result, setResult] = useState<QuickResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [config, setConfig] = useState<EngineConfig | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const configRef = useRef<Promise<EngineConfig> | null>(null);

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
      if (abortRef.current === ctrl) setResult(r);
    } catch (e) {
      if (abortRef.current === ctrl) setError((e as Error).message);
    } finally {
      if (abortRef.current === ctrl) {
        abortRef.current = null;
        setBusy(false);
      }
    }
  }, [code, effectiveLang, notify]);

  const clearResult = useCallback(() => setResult(null), []);

  const openWith = useCallback(
    (text: string, lang: string) => {
      stop();
      setCode(text);
      setLanguage(lang in CLEANUP_LANGS ? lang : "auto");
      setResult(null);
      setError(null);
      router.push("/cleanup");
    },
    [router, stop],
  );

  const value = useMemo<CleanupCtx>(
    () => ({
      code, setCode, language, setLanguage, effectiveLang, result, clearResult, busy, error, setError,
      clean, stop, openWith, config, loadConfig,
    }),
    [code, language, effectiveLang, result, clearResult, busy, error, clean, stop, openWith, config, loadConfig],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
