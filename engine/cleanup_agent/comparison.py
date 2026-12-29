"""Measure what the changes achieve: the same analysis, run on the code with the changes applied.

Every number comes from re-analyzing the code. Nothing here is estimated by AI and no project code runs.
"""
from __future__ import annotations

import re
from collections import Counter

from .analysis import analyze_file
from .analysis.duplicates import find_duplicate_blocks, find_repeated_logic
from .config import Settings
from .models import CATEGORIES, FunctionInfo, Issue
from .textutil import line_slice, md_text, split_lines, to_lf

CROSS_FILE = ("duplicate_code", "repeated_logic")
MAX_LISTED = 100


def reanalyze(sources: dict[str, tuple[str, str]], modified: dict[str, str], functions: list[FunctionInfo],
              issues: list[Issue], cfg: Settings) -> tuple[dict[str, tuple[str, str]], list[FunctionInfo], list[Issue]]:
    """Analysis of the project with `modified` applied. Unchanged files keep their earlier results."""
    after = {p: (lang, modified.get(p, text)) for p, (lang, text) in sources.items()}
    new_functions = [f for f in functions if f.file not in modified]
    new_issues = [i for i in issues if i.file not in modified and i.category not in CROSS_FILE]
    for path in modified:
        lang, text = after[path]
        fa = analyze_file(path, text, lang, cfg)
        new_functions += fa.functions
        new_issues += fa.issues
    new_functions.sort(key=lambda f: (f.file, f.start_line))
    new_issues += find_duplicate_blocks(after, cfg.duplicate_min_lines)
    new_issues += find_repeated_logic(new_functions, {p: split_lines(t) for p, (_, t) in after.items()})
    return after, new_functions, list({i.id: i for i in new_issues}.values())


def _duplicated_lines(issues: list[Issue]) -> int:
    lines = set()
    for i in issues:
        if i.category == "duplicate_code":
            for file, a, b in [(i.file, i.line, i.end_line)] + [(r["file"], r["line"], r["end_line"]) for r in i.related]:
                lines.update((file, n) for n in range(a, b + 1))
    return len(lines)


def _measure(sources, functions: list[FunctionInfo], issues: list[Issue], cfg: Settings) -> dict:
    n = len(functions)
    return {
        "issues": len(issues),
        "serious_issues": sum(i.severity in ("high", "medium") for i in issues),
        "complex_functions": sum(f.complexity > cfg.complexity_warn for f in functions),
        "max_complexity": max((f.complexity for f in functions), default=0),
        "avg_complexity": round(sum(f.complexity for f in functions) / n, 1) if n else 0,
        "max_nesting": max((f.nesting for f in functions), default=0),
        "longest_function": max((f.length for f in functions), default=0),
        "duplicated_lines": _duplicated_lines(issues),
        "functions": n,
        "lines": sum(len(split_lines(t)) for _, t in sources.values()),
    }


def _metrics(before: dict, after: dict, cfg: Settings) -> list[dict]:
    labels = [
        ("issues", "Issues", True), ("serious_issues", "High and medium issues", True),
        ("complex_functions", f"Functions above complexity {cfg.complexity_warn}", True),
        ("max_complexity", "Highest function complexity", True), ("avg_complexity", "Average function complexity", True),
        ("max_nesting", "Deepest nesting", True), ("longest_function", "Longest function (lines)", True),
        ("duplicated_lines", "Duplicated lines", True), ("functions", "Functions", False), ("lines", "Lines of code", False),
    ]
    out = []
    for key, label, lower_is_better in labels:
        a, b = before[key], after[key]
        verdict = "same" if a == b else "neutral" if not lower_is_better else "better" if b < a else "worse"
        out.append({"key": key, "label": label, "before": a, "after": b, "verdict": verdict})
    return out


def _issue_changes(before: list[Issue], after: list[Issue]) -> tuple[list[dict], list[dict]]:
    """(fixed, new). An issue that only moved, e.g. into an extracted helper, is neither."""
    def place(i: Issue) -> tuple:
        return ("", i.category) if i.category in CROSS_FILE else (i.file, i.category)

    def title(i: Issue) -> str:
        return re.sub(r"\d+", "#", i.title)

    groups: dict[tuple, tuple[list[Issue], list[Issue]]] = {}
    for side, issues in enumerate((before, after)):
        for i in issues:
            groups.setdefault(place(i), ([], []))[side].append(i)
    fixed, new = [], []
    for old, cur in groups.values():
        left = Counter(title(i) for i in cur)
        unmatched_old = []
        for i in old:
            if left[title(i)] > 0:
                left[title(i)] -= 1
            else:
                unmatched_old.append(i)
        unmatched_new = []
        for i in cur:
            if left[title(i)] > 0:
                left[title(i)] -= 1
                unmatched_new.append(i)
        moved = min(len(unmatched_old), len(unmatched_new))
        fixed += unmatched_old[moved:]
        new += unmatched_new[moved:]

    def record(i: Issue) -> dict:
        return {"file": i.file, "line": i.line, "category": i.category, "severity": i.severity, "title": i.title}

    key = lambda i: (i.file, i.line)  # noqa: E731
    return [record(i) for i in sorted(fixed, key=key)], [record(i) for i in sorted(new, key=key)]


def _function_changes(old_sources, new_sources, before: list[FunctionInfo], after: list[FunctionInfo], modified) -> list[dict]:
    def index(functions, sources) -> dict[tuple, tuple[FunctionInfo, str]]:
        texts = {p: split_lines(sources[p][1]) for p in modified}
        seen: Counter = Counter()
        out = {}
        for f in functions:
            if f.file in texts:
                seen[f.file, f.qualname] += 1
                out[f.file, f.qualname, seen[f.file, f.qualname]] = (f, to_lf(line_slice(texts[f.file], f.start_line, f.end_line)))
        return out

    def numbers(f: FunctionInfo) -> dict:
        return {"complexity": f.complexity, "nesting": f.nesting, "lines": f.length}

    old, new = index(before, old_sources), index(after, new_sources)
    rows = []
    for key, (f, text) in new.items():
        if key not in old:
            rows.append({"file": f.file, "name": f.qualname, "status": "added", "before": None, "after": numbers(f)})
        elif old[key][1] != text:
            rows.append({"file": f.file, "name": f.qualname, "status": "changed", "before": numbers(old[key][0]), "after": numbers(f)})
    rows += [{"file": f.file, "name": f.qualname, "status": "removed", "before": numbers(f), "after": None}
             for key, (f, _) in old.items() if key not in new]
    return sorted(rows, key=lambda r: (r["file"], ("changed", "added", "removed").index(r["status"]), r["name"]))


def _rules(rules: list[dict], suggestions: list[dict], modified: dict[str, str]) -> list[dict]:
    """Business rules inside changed code, and whether their quoted line survived as it was."""
    out = []
    for r in rules:
        if any(s["file"] == r["file"] and s["start_line"] <= r["line"] <= s["end_line"] for s in suggestions):
            lines = {"".join(ln.split()) for ln in split_lines(modified[r["file"]])}
            out.append({"title": r["title"], "description": r["description"], "file": r["file"], "line": r["line"],
                        "rewritten": "".join(r["evidence"].split()) not in lines})
    return out


def compare_project(sources: dict[str, tuple[str, str]], modified: dict[str, str], functions: list[FunctionInfo],
                    issues: list[Issue], suggestions: list[dict], rules: list[dict], cfg: Settings) -> dict:
    after_sources, after_functions, after_issues = reanalyze(sources, modified, functions, issues, cfg)
    fixed, new = _issue_changes(issues, after_issues)
    a, b = Counter(i.category for i in issues), Counter(i.category for i in after_issues)
    return {
        "changes": len(suggestions), "files": len(modified),
        "metrics": _metrics(_measure(sources, functions, issues, cfg), _measure(after_sources, after_functions, after_issues, cfg), cfg),
        "categories": [{"category": c, "before": a[c], "after": b[c]} for c in CATEGORIES if a[c] or b[c]],
        "fixed": fixed[:MAX_LISTED], "fixed_total": len(fixed), "new": new[:MAX_LISTED], "new_total": len(new),
        "functions": _function_changes(sources, after_sources, functions, after_functions, modified),
        "checks": [{"id": s["id"], "title": s["title"], "file": s["file"], "line": s["start_line"], "risk": s["risk"],
                    "may_break": s["may_break"], "passed": sum(c["ok"] for c in s["validation"]["checks"]),
                    "total": len(s["validation"]["checks"]),
                    "failed": [f"{c['name']}: {c['detail']}" for c in s["validation"]["checks"] if not c["ok"]]}
                   for s in sorted(suggestions, key=lambda s: (s["file"], s["start_line"]))],
        "rules": _rules(rules, suggestions, modified),
    }


def comparison_markdown(c: dict) -> list[str]:
    def cell(v) -> str:
        return str(v).replace("|", "\\|").replace("\n", " ")

    out = ["## Before and after", "", f"Measured by analyzing the code again with the {c['changes']} accepted change(s) applied.", "",
           "| Measure | Before | After | Result |", "|---|---|---|---|"]
    out += [f"| {m['label']} | {m['before']} | {m['after']} | {'' if m['verdict'] == 'neutral' else m['verdict']} |" for m in c["metrics"]]
    out += ["", f"Issues fixed: {c['fixed_total']}. New issues: {c['new_total']}.", ""]
    if c["new"]:
        out += ["New issues introduced by the changes:", ""] + [f"- `{i['file']}:{i['line']}` {md_text(i['title'])}" for i in c["new"]] + [""]
    if c["functions"]:
        def nums(x):
            return f"{x['complexity']} / {x['nesting']} / {x['lines']}" if x else "-"
        out += ["### Functions", "", "Complexity / nesting / lines:", "", "| Function | Before | After |", "|---|---|---|"]
        out += [f"| `{cell(f['name'])}` in `{f['file']}`{'' if f['status'] == 'changed' else ' (' + f['status'] + ')'} | {nums(f['before'])} | {nums(f['after'])} |"
                for f in c["functions"]] + [""]
    out += ["### Checks", ""]
    for s in c["checks"]:
        out.append(f"- `{s['file']}:{s['line']}` {md_text(s['title'])}: {s['passed']} of {s['total']} checks passed, risk {s['risk']}"
                   + (f". Failed: {md_text('; '.join(s['failed']))}" if s["failed"] else ""))
    out.append("")
    if c["rules"]:
        out += ["### Business rules in the changed code", "", "Confirm that each one still works as described.", ""]
        out += [f"- {md_text(r['title'])} (originally `{r['file']}:{r['line']}`): "
                + ("the quoted line was rewritten" if r["rewritten"] else "the quoted line is the same, the code around it changed") for r in c["rules"]] + [""]
    return out
