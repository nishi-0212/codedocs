"""The full project report as Markdown: shown in the app, printed and downloaded.

The order is fixed: summary, what the project does, what was cleaned up, before and after, validation,
tools and resources, technical insights, future development, and all issues as an appendix.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .advice import ideas_markdown, insights_markdown, tools_markdown
from .comparison import comparison_markdown
from .config import Settings
from .models import CATEGORIES
from .sessions import Session, comparison, dashboard, issues_sorted, verification_status
from .textutil import md_text
from .understanding import understanding_markdown

VERDICTS = {"verified": "Verified by tests", "unverified": "Not verified by tests", "pending": "Tests not run yet",
            "stale": "Test results are out of date", "failed": "Some tests now fail"}
TEST_VERDICTS = {"no_regressions": "everything that passed before still passes", "regressions": "some tests that passed before now fail"}


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _summary(session: Session, d: dict, v: dict, c: dict | None) -> list[str]:
    status = d["suggestions_by_status"]
    out = ["## Summary", ""]
    if session.understanding:
        out += [md_text(session.understanding["purpose"]), ""]
    out.append(f"- **Found:** {_count(d['total_issues'], 'issue')} in {_count(d['files_scanned'], 'file')}, "
               f"{d['by_severity']['high']} of them with high severity.")
    undecided = f" {_count(status['pending'], 'proposal')} still undecided." if status["pending"] else ""
    if c:
        out.append(f"- **Cleaned up:** {_count(status['accepted'], 'accepted change')} in {_count(d['files_modified'], 'file')}.{undecided}")
        better = [f"{m['label'][0].lower() + m['label'][1:]} from {m['before']} to {m['after']}" for m in c["metrics"] if m["verdict"] == "better"]
        worse = [f"{m['label'][0].lower() + m['label'][1:]} from {m['before']} to {m['after']}" for m in c["metrics"] if m["verdict"] == "worse"]
        if better:
            out.append(f"- **Improved:** {'; '.join(better[:4])}.")
        if worse:
            out.append(f"- **Got worse:** {'; '.join(worse[:4])}.")
        out.append(f"- **Validation:** {VERDICTS[v['level']].lower()}{', for the code that they cover' if v['level'] == 'verified' else ''}.")
    else:
        out.append(f"- **Cleaned up:** nothing yet, no changes have been accepted.{undecided}")
    if session.insights and session.insights["findings"]:
        out.append(f"- **Main weak points:** {'; '.join(md_text(f['title']) for f in session.insights['findings'][:3])}.")
    if session.advice and session.advice["ideas"]:
        out.append(f"- **Could be built next:** {'; '.join(md_text(i['title']) for i in session.advice['ideas'])}.")
    return out + [""]


def _changes(session: Session) -> list[str]:
    out = ["## What was cleaned up", ""]
    accepted = sorted((s for s in session.suggestions.values() if s["status"] == "accepted"), key=lambda s: (s["file"], s["start_line"]))
    if not accepted:
        return out + ["No changes have been accepted, so the cleaned project is the same as the original.", ""]
    rules = [s for s in accepted if s["source"] != "ai"]
    if rules:
        out += ["### Automatic fixes", ""] + [f"- `{s['file']}` line {s['start_line']}: {md_text(s['title'])} (risk: {s['risk']})" for s in rules]
        notes = dict.fromkeys(n for s in rules for n in s["risk_notes"])
        out += [""] + [f"Risk: {md_text(n)}\n" for n in notes]
    for s in accepted:
        if s["source"] != "ai":
            continue
        out += [f"### {md_text(s['title'])}", "",
                f"`{s['file']}` lines {s['start_line']}-{s['end_line']}, suggested by AI, risk: {s['risk']}", "",
                md_text(s["summary"]), ""]
        notes = [f"- {md_text(c)}" for c in s["changes"]] + [f"- Risk: {md_text(n)}" for n in s["risk_notes"]]
        out += notes + ([""] if notes else [])
    return out


def _validation(session: Session, v: dict) -> list[str]:
    out = ["## Validation", "", f"**{VERDICTS[v['level']]}.** {v['message']}", ""]
    job = session.test_job
    if job.get("status") != "done" or not job.get("suites"):
        return out
    if v["level"] == "stale":
        out += ["The results below are from before the latest decisions.", ""]

    def cell(run: dict) -> str:
        n = run["counts"]
        return "timed out" if run["timed_out"] else f"{n['passed']} passed, {n['failed'] + n['error']} failed, {n['skipped']} skipped"

    out += ["| Tests | Original | Cleaned | Result |", "|---|---|---|---|"]
    out += [f"| `{r['suite']}` | {cell(r['before'])} | {cell(r['after'])} | {TEST_VERDICTS.get(r['comparison']['verdict'], 'inconclusive')} |" for r in job["suites"]]
    out.append("")
    broken = [t for r in job["suites"] for t in r["comparison"]["regressions"]]
    if broken:
        out += ["Passed before, fail now:", ""] + [f"- {md_text(t)}" for t in broken] + [""]
    return out


def _appendix(session: Session, limit: int | None) -> list[str]:
    out = ["## Appendix: all issues found in the original code", ""]
    issues = issues_sorted(session.issues)
    shown = sorted(issues[:limit], key=lambda i: (i["file"], i["line"]))
    if not issues:
        return out + ["None.", ""]
    if len(shown) < len(issues):
        out += [f"The {len(shown)} most severe of {len(issues)}. The downloaded report lists all of them.", ""]
    file = None
    for i in shown:
        if i["file"] != file:
            file = i["file"]
            out += ([""] if out[-1] else []) + [f"### `{file}`", ""]
        out.append(f"- Line {i['line']}: {md_text(i['title'])} ({CATEGORIES.get(i['category'], i['category'])}, {i['severity']})")
    return out + [""]


def report_markdown(session: Session, cfg: Settings, max_issues: int | None = None) -> str:
    d, v = dashboard(session), verification_status(session, cfg)
    c = comparison(session, cfg) if d["files_modified"] else None
    lines = [
        f"# Project report: {md_text(session.name)}", "",
        f"Created by CodeDocs on {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Parts written by AI are marked and can contain mistakes.", "",
        *_summary(session, d, v, c),
        *understanding_markdown(session.structure, session.understanding),
        *_changes(session),
        *(comparison_markdown(c) if c else []),
        *(_validation(session, v) if c else []),
        *tools_markdown(session.insights, session.advice),
        *insights_markdown(session.insights, session.advice),
        *ideas_markdown(session.advice),
        *_appendix(session, max_issues),
    ]
    return "\n".join(lines).rstrip() + "\n"
