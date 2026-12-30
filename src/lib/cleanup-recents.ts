import type { QuickResult } from "./cleanup";

/** An uploaded project. Only the link is kept here; the project itself is on the server until it expires. */
export interface RecentProject {
  id: string;
  name: string;
  openedAt: number;
}

/** A pasted-code cleanup, kept in this browser with its result. */
export interface RecentSnippet {
  id: string;
  title: string;
  createdAt: number;
  /** The language picked in the editor, which may be "auto". */
  language: string;
  result: QuickResult;
}

const PROJECTS_KEY = "cd-projects-v1";
const SNIPPETS_KEY = "cd-cleanups-v1";
const PROJECT_TTL = 24 * 3600_000;
const MAX_PROJECTS = 8;
const MAX_SNIPPETS = 20;
/** Browser storage is shared with the saved documents, so cleanups may only use a part of it. */
const MAX_SNIPPET_CHARS = 1_000_000;

function read<T>(key: string): T[] {
  try {
    const list = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(list) ? list.filter((x) => x?.id) : [];
  } catch {
    return [];
  }
}

function write(key: string, list: unknown[]) {
  try {
    localStorage.setItem(key, JSON.stringify(list));
  } catch {
    /* storage full or unavailable */
  }
}

/** The newest snippets that fit the limits. */
export function fitSnippets(list: RecentSnippet[], maxChars = MAX_SNIPPET_CHARS): RecentSnippet[] {
  let used = 0;
  const kept: RecentSnippet[] = [];
  for (const s of list.slice(0, MAX_SNIPPETS)) {
    used += JSON.stringify(s).length;
    if (used > maxChars) break;
    kept.push(s);
  }
  return kept;
}

export const readProjects = () => read<RecentProject>(PROJECTS_KEY).filter((p) => Date.now() - p.openedAt < PROJECT_TTL);
export const readSnippets = () => read<RecentSnippet>(SNIPPETS_KEY).filter((s) => s.result);

/* Each change starts from what is stored, so two open tabs don't overwrite each other. */

export function addProject(id: string, name: string) {
  write(PROJECTS_KEY, [{ id, name, openedAt: Date.now() }, ...readProjects().filter((p) => p.id !== id)].slice(0, MAX_PROJECTS));
}

export function dropProject(id: string) {
  write(PROJECTS_KEY, readProjects().filter((p) => p.id !== id));
}

export function addSnippet(snippet: RecentSnippet) {
  const list = [snippet, ...readSnippets().filter((s) => s.id !== snippet.id)].sort((a, b) => b.createdAt - a.createdAt);
  write(SNIPPETS_KEY, fitSnippets(list));
}

export function dropSnippet(id: string) {
  write(SNIPPETS_KEY, readSnippets().filter((s) => s.id !== id));
}

export function dropAllSnippets() {
  write(SNIPPETS_KEY, []);
}
