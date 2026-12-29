// Types and browser-side client for the cleanup engine's API.

export type Severity = "high" | "medium" | "low";
export type Risk = "safe" | "low" | "medium" | "high";
export type SuggestionStatus = "pending" | "accepted" | "rejected" | "invalid";

export interface EngineConfig {
  ai_available: boolean;
  ai_provider: string | null;
  ai_model: string | null;
  ai_max_functions: number;
  test_execution: boolean;
  max_upload_mb: number;
}

export interface DiffRow {
  type: string;
  l: string | null;
  r: string | null;
  l_no: number | null;
  r_no: number | null;
}

export interface QuickResult {
  filename: string;
  language: string;
  original: string;
  cleaned: string;
  changed: boolean;
  rows: DiffRow[];
  summary: string;
  changes: string[];
  risk: Risk;
  risk_notes: string[];
  warnings: string[];
  issues: {
    line: number;
    end_line: number;
    severity: Severity;
    title: string;
    message: string;
    how_fixed: string | null;
  }[];
  mode: "ai" | "rules";
  ai_error: string | null;
  ai_provider: string | null;
}

export interface Issue {
  id: string;
  file: string;
  line: number;
  end_line: number;
  category: string;
  severity: Severity;
  title: string;
  message: string;
  suggestion: string;
  function_id: string | null;
  related: { file: string; line: number; end_line: number }[];
}

export interface Suggestion {
  id: string;
  file: string;
  start_line: number;
  end_line: number;
  source: "ai" | "rule";
  title: string;
  summary: string;
  explanations: { issue_id: string; explanation: string; how_fixed: string }[];
  changes: string[];
  risk: Risk;
  risk_notes: string[];
  validation: { checks: { name: string; ok: boolean; detail: string }[] };
  issue_ids: string[];
  symbol: string | null;
  status: SuggestionStatus;
  may_break: boolean;
  diff: string;
  rows: DiffRow[];
}

export interface TestRun {
  timed_out: boolean;
  counts: Record<"passed" | "failed" | "error" | "skipped", number>;
  output: string;
}

interface Job {
  status: "idle" | "running" | "done" | "error";
  message?: string | null;
  finished?: string;
}

/** Facts computed from the code, without AI. */
export interface ProjectStructure {
  description: string;
  modules: {
    path: string;
    files: number;
    lines: number;
    functions: number;
    is_tests: boolean;
    languages: string[];
    depends_on: string[];
    used_by: string[];
  }[];
  entry_points: { path: string; reason: string; command: string | null }[];
  routes: { method: string; path: string; file: string; line: number }[];
  frameworks: string[];
  packages: {
    name: string;
    version: string;
    dev: boolean;
    ecosystem: string;
    declared: boolean;
    /** Number of files importing it; null when that can't be determined. */
    used_in: number | null;
  }[];
  central_files: { path: string; used_by: number }[];
  cycles: string[][];
  missing_imports: { file: string; import: string }[];
}

/** AI explanation. Every business rule quotes a line that was found in the code. */
export interface ProjectUnderstanding {
  purpose: string;
  summary: string;
  architecture_style: string;
  architecture: string;
  modules: Record<string, string>;
  business_rules: { title: string; description: string; file: string; line: number; evidence: string }[];
  workflows: { name: string; steps: string[] }[];
  open_questions: string[];
  coverage: { files_total: number; files_read: number; files_partial: number };
}

/** Computed from the code, without AI. */
export interface ProjectInsights {
  findings: { area: string; severity: Severity; title: string; detail: string; action: string; evidence: string[]; evidence_total: number }[];
  tools: { name: string; url: string; purpose: string; why: string }[];
  resources: { kind: string; title: string; url: string; why: string }[];
}

export interface ProjectAdvice {
  weaknesses: { title: string; explanation: string; improvement: string; files: string[] }[];
  /** url is null if the package registry could not be reached */
  libraries: { name: string; ecosystem: string; why: string; files: string[]; url: string | null }[];
  ideas: {
    title: string;
    value: string;
    builds_on: string[];
    steps: string[];
    tools: string[];
    effort: "small" | "medium" | "large";
    watch_out: string;
  }[];
  dropped: number;
}

export interface Project {
  id: string;
  name: string;
  dashboard: {
    files_scanned: number;
    files_skipped: number;
    files_excluded: number;
    functions: number;
    languages: Record<string, number>;
    total_issues: number;
    by_category: Record<string, number>;
    by_severity: Record<Severity, number>;
    duplicate_blocks: number;
    duplicate_copies: number;
    complex_functions: number;
    unused_imports: number;
    unused_variables: number;
    suggestions_total: number;
    suggestions_by_status: Record<SuggestionStatus, number>;
    suggestions_ai: number;
    suggestions_rule: number;
    files_modified: number;
    top_files: { path: string; issues: number }[];
  };
  files: { path: string; status: string; reason?: string | null }[];
  issues: Issue[];
  functions: { id: string; file: string; qualname: string }[];
  suggestions: Suggestion[];
  skipped: { path: string; reason: string }[];
  excluded_dirs: Record<string, number>;
  test_suites: { id: string; runner: string; files: number; runnable: boolean; note: string | null }[];
  ai_job: Job & {
    total?: number;
    done?: number;
    current?: string[];
    results?: { function: string; file: string; outcome: string; detail: string }[];
  };
  test_job: Job & {
    suites?: {
      suite: string;
      before: TestRun;
      after: TestRun;
      comparison: { verdict: string; regressions: string[]; fixed: string[] };
    }[];
  };
  /** null for projects uploaded before this existed */
  structure: ProjectStructure | null;
  understanding: ProjectUnderstanding | null;
  understand_job: Job;
  /** null for projects uploaded before this existed */
  insights: ProjectInsights | null;
  advice: ProjectAdvice | null;
  advice_job: Job;
  verification: { level: "verified" | "unverified" | "pending" | "stale" | "failed"; message: string };
}

export interface FunctionNumbers {
  complexity: number;
  nesting: number;
  lines: number;
}

interface ChangedIssue {
  file: string;
  line: number;
  category: string;
  severity: Severity;
  title: string;
}

/** Measurements of the original project and of the project with changes applied. */
export interface Comparison {
  /** `all` also applies the changes that are still undecided. */
  mode: "accepted" | "all";
  metrics: { key: string; label: string; before: number; after: number; verdict: "better" | "worse" | "same" | "neutral" }[];
  categories: { category: string; before: number; after: number }[];
  fixed: ChangedIssue[];
  fixed_total: number;
  new: ChangedIssue[];
  new_total: number;
  functions: { file: string; name: string; status: "changed" | "added" | "removed"; before: FunctionNumbers | null; after: FunctionNumbers | null }[];
  checks: { id: string; title: string; file: string; line: number; risk: Risk; may_break: boolean; passed: number; total: number; failed: string[] }[];
  rules: { title: string; description: string; file: string; line: number; rewritten: boolean }[];
}

export const CATEGORY_LABELS: Record<string, string> = {
  duplicate_code: "Duplicate code",
  repeated_logic: "Repeated logic",
  complexity: "Complex function",
  long_function: "Long function",
  deep_nesting: "Deep nesting",
  unused_import: "Unused import",
  unused_variable: "Unused variable",
  naming: "Poor naming",
  error_handling: "Error handling",
  maintainability: "Maintainability",
  parse_error: "Could not parse",
};

export const PROVIDER_NAMES: Record<string, string> = { groq: "Groq", anthropic: "Claude" };

/** Languages the engine can clean, by the app's language id. */
export const CLEANUP_LANGS: Record<string, { label: string; ext: string }> = {
  python: { label: "Python", ext: "py" },
  javascript: { label: "JavaScript", ext: "js" },
  typescript: { label: "TypeScript", ext: "ts" },
  java: { label: "Java", ext: "java" },
  php: { label: "PHP", ext: "php" },
};

export class EngineError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

const UNREACHABLE = "The cleanup engine isn't responding. It may still be starting up: wait a moment and try again.";
const OFFLINE = "Could not reach the server. Check your connection.";

/** Calls the engine through the web app (/api/cleanup/*). Errors are readable messages. */
export async function engine<T>(path: string, init: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/cleanup${path}`, {
      method: init.method ?? "GET",
      headers: init.body === undefined ? undefined : { "content-type": "application/json" },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      signal: init.signal,
      cache: "no-store",
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new EngineError(OFFLINE, 0);
  }
  if (res.status === 204) return undefined as T;
  let data: unknown;
  try {
    data = await res.json();
  } catch {
    throw new EngineError(UNREACHABLE, res.status);
  }
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    throw new EngineError(typeof detail === "string" ? detail : `Request failed (${res.status})`, res.status);
  }
  return data as T;
}

export interface UploadItem {
  file: File;
  path: string;
}

/** Uploads straight to the engine (with progress) using a short-lived ticket. Resolves to the project id. */
export async function uploadProject(items: UploadItem[], onProgress: (fraction: number) => void): Promise<string> {
  let grant: { url?: string; ticket?: string | null; detail?: string };
  try {
    grant = await (await fetch("/api/upload-ticket", { method: "POST" })).json();
  } catch {
    throw new EngineError(OFFLINE, 0);
  }
  const { url, ticket } = grant;
  if (!url) throw new EngineError(grant.detail ?? "Uploads are not available right now.", 503);

  const form = new FormData();
  for (const { file, path } of items) {
    form.append("files", file, file.name);
    form.append("paths", path);
  }
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    if (ticket) xhr.setRequestHeader("x-upload-ticket", ticket);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total);
    };
    xhr.onload = () => {
      let data: { session_id?: string; detail?: unknown } = {};
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* non-JSON error page */
      }
      if (xhr.status === 200 && data.session_id) resolve(data.session_id);
      else reject(new EngineError(typeof data.detail === "string" ? data.detail : UNREACHABLE, xhr.status));
    };
    xhr.onerror = () => reject(new EngineError(UNREACHABLE, 0));
    xhr.send(form);
  });
}

/* ---- projects opened in this browser, so they can be found again until they expire ---- */

export interface RecentProject {
  id: string;
  name: string;
  openedAt: number;
}

const RECENT_KEY = "cd-projects-v1";
const RECENT_TTL = 24 * 3600_000;

export function recentProjects(): RecentProject[] {
  try {
    const list = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
    return Array.isArray(list) ? list.filter((p) => p?.id && Date.now() - p.openedAt < RECENT_TTL) : [];
  } catch {
    return [];
  }
}

function storeRecent(list: RecentProject[]) {
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, 8)));
  } catch {
    /* storage unavailable */
  }
}

export function rememberProject(id: string, name: string) {
  storeRecent([{ id, name, openedAt: Date.now() }, ...recentProjects().filter((p) => p.id !== id)]);
}

export function forgetProject(id: string) {
  storeRecent(recentProjects().filter((p) => p.id !== id));
}

/** Splits a changed line pair into [same prefix, changed middle, same suffix]; null when too little is shared. */
export function inlineDiff(a: string, b: string): [string[], string[]] | null {
  let p = 0;
  while (p < a.length && p < b.length && a[p] === b[p]) p++;
  let s = 0;
  while (s < a.length - p && s < b.length - p && a[a.length - 1 - s] === b[b.length - 1 - s]) s++;
  // indentation doesn't count as shared content
  const indent = Math.min(a.length - a.trimStart().length, b.length - b.trimStart().length);
  const common = p + s - indent;
  if (common < 3 || common < 0.3 * Math.max(a.trim().length, b.trim().length, 1)) return null;
  const part = (t: string) => [t.slice(0, p), t.slice(p, t.length - s), t.slice(t.length - s)];
  return [part(a), part(b)];
}
