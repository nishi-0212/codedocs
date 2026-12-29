"""The full report: summary, escaping, test results, and the shortened version for the page."""
from cleanup_agent import app as app_module
from cleanup_agent.textutil import md_text
from test_insights import advisor  # noqa: F401
from test_understanding import finish
from test_workflow import upload


def test_free_text_is_escaped_but_code_stays():
    assert md_text("Move __init__ to load_orders,\nsee `a_*b`") == "Move \\_\\_init\\_\\_ to load_orders, see `a_*b`"
    assert md_text("![x](http://e.com) <b> a|b *c*") == "!\\[x\\](http://e.com) \\<b> a\\|b \\*c\\*"


def report(c, sid):
    return c.get(f"/api/sessions/{sid}/report").json()["markdown"]


def test_report_summarizes_only_what_exists(advisor):  # noqa: F811
    c, _ = advisor
    sid = upload(c)
    text = report(c, sid)
    summary = text.split("## What the project does")[0]
    assert "nothing yet, no changes have been accepted" in summary and "**Main weak points:**" in summary
    assert "Improved" not in summary and "Could be built next" not in summary
    assert "## Before and after" not in text and "## Validation" not in text

    c.post(f"/api/sessions/{sid}/advise")
    finish(c, sid, "advice_job")
    c.post(f"/api/sessions/{sid}/suggestions/bulk", json={"status": "accepted", "max_risk": "high"})
    text = report(c, sid)
    summary = text.split("## What the project does")[0]
    assert "Totals shop orders." in summary and "**Improved:**" in summary and "**Could be built next:** CSV export." in summary
    heads = [line for line in text.splitlines() if line.startswith("## ")]
    assert heads == ["## Summary", "## What the project does", "## What was cleaned up", "## Before and after", "## Validation",
                     "## Recommended tools and resources", "## Technical insights", "## Future development",
                     "## Appendix: all issues found in the original code"]


def test_report_contains_test_results(advisor):  # noqa: F811
    c, _ = advisor
    sid = upload(c)
    c.post(f"/api/sessions/{sid}/suggestions/bulk", json={"status": "accepted", "max_risk": "high"})
    s = c.app.state.store.get(sid)
    run = lambda ok, bad: {"counts": {"passed": ok, "failed": bad, "error": 0, "skipped": 0}, "timed_out": False}  # noqa: E731
    s.test_job = {"status": "done", "accepted_ids": [], "verdict": "regressions", "suites": [
        {"suite": "pytest", "before": run(7, 0), "after": run(6, 1), "comparison": {"verdict": "regressions", "regressions": ["test_a::test_x"], "fixed": []}}]}
    text = report(c, sid)
    assert "| `pytest` | 7 passed, 0 failed, 0 skipped | 6 passed, 1 failed, 0 skipped | some tests that passed before now fail |" in text
    assert "- test_a::test_x" in text


def test_page_shortens_the_issue_list_and_the_download_does_not(advisor, monkeypatch):  # noqa: F811
    c, _ = advisor
    monkeypatch.setattr(app_module, "REPORT_PAGE_ISSUES", 3)
    sid = upload(c)
    total = len(c.get(f"/api/sessions/{sid}").json()["issues"])
    page = report(c, sid).split("## Appendix")[1]
    full = c.get(f"/api/sessions/{sid}/download/report").text.split("## Appendix")[1]
    assert f"The 3 most severe of {total}" in page and page.count("- Line ") == 3
    assert full.count("- Line ") == total and "most severe" not in full
