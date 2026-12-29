"""Computed insights, checking of AI advice, and the report that combines them."""
import httpx
import pytest
from fastapi.testclient import TestClient

from cleanup_agent.advice import ProjectAdvice, build_advice_prompt, check_advice, issue_types, package_link
from cleanup_agent.app import create_app
from cleanup_agent.ingest import language_for
from cleanup_agent.insights import build_insights
from cleanup_agent.refactor.ai_refactor import AIError
from test_understanding import FakeAI, finish, structure_of
from test_workflow import GOOD_CALC, upload


def insights_of(tmp_path, cfg, files):
    structure, pa = structure_of(tmp_path, cfg, files)
    infos = [{"path": p, "status": "analyzed" if (lang := language_for(p)) else "skipped", "language": lang, "lines": text.count("\n")}
             for p, text in files.items()]
    return build_insights(structure, infos, [f.to_dict() for f in pa.functions], [i.to_dict() for i in pa.issues], cfg)


def test_findings_name_the_evidence(tmp_path, cfg):
    r = insights_of(tmp_path, cfg, {
        ".env": "KEY=1\n",
        "requirements.txt": "flask\n",
        "app/a.py": "import flask\nimport redis\nfrom . import b\ndef f(x):\n    return 1 if x else 2\n",
        "app/b.py": "from . import a\n",
        "app/__init__.py": "",
    })
    found = {f["title"]: f for f in r["findings"]}
    assert found["Environment file inside the project"]["evidence"] == [".env"]
    assert found["1 package used but not declared"]["evidence"] == ["redis"]
    assert found["Python packages without a version"]["evidence"] == ["flask"]
    assert any("circle" in t for t in found) and "No automated tests" in found
    ranks = [{"high": 0, "medium": 1, "low": 2}[f["severity"]] for f in r["findings"]]
    assert ranks == sorted(ranks)
    assert {"Ruff", "pytest", "pip-audit", "Import Linter"} <= {t["name"] for t in r["tools"]}
    assert "Flask documentation" in {x["title"] for x in r["resources"]}


def test_a_project_that_has_it_all_gets_no_advice_about_it(tmp_path, cfg):
    r = insights_of(tmp_path, cfg, {
        "README.md": "# App\n", "ruff.toml": "", ".github/workflows/ci.yml": "", ".github/dependabot.yml": "",
        "requirements.txt": "pytest==8.0\npytest-cov==5.0\npip-audit==2.0\n",
        "app/a.py": "def f(x):\n    return 1 if x else 2\n", "app/__init__.py": "",
        "tests/test_a.py": "from app.a import f\ndef test_f():\n    assert f(1) == 1\n",
    })
    assert r["findings"] == [] and r["tools"] == []


ANSWER = {
    "weaknesses": [
        {"title": "Discount rules in two places", "explanation": "E", "improvement": "I", "files": ["./shop/orders.py:12", "gone.py"]},
        {"title": "Mutable default arguments in add_tag", "explanation": "E", "improvement": "I", "files": ["shop/orders.py"]},
        {"title": "Invented", "explanation": "E", "improvement": "I", "files": ["gone.py"]}],
    "libraries": [{"name": n, "ecosystem": e, "why": "W", "files": ["shop/orders.py"]} for n, e in (
        ("pydantic", "python"), ("no-such-package", "python"), ("express", "javascript"), ("lombok", "java"), ("../evil", "javascript"))],
    "ideas": [
        {"title": "CSV export", "value": "V", "builds_on": ["shop/orders.py"], "steps": ["one", "two"], "tools": [], "effort": "small", "watch_out": "R"},
        {"title": "No steps", "value": "V", "builds_on": ["shop/orders.py"], "steps": [], "tools": [], "effort": "small", "watch_out": "R"}],
}


def registry(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200 if "pydantic" in str(request.url) else 404)


def test_advice_keeps_only_what_can_be_checked():
    structure = {"packages": [{"name": "express"}]}
    with httpx.Client(transport=httpx.MockTransport(registry)) as http:
        r = check_advice(ProjectAdvice(**ANSWER), structure, {"shop/orders.py"}, ["Mutable default argument in 'add_tag'"], http)
    assert [(w["title"], w["files"]) for w in r["weaknesses"]] == [("Discount rules in two places", ["shop/orders.py"])]
    assert [(x["name"], x["url"]) for x in r["libraries"]] == [("pydantic", "https://pypi.org/project/pydantic/")]
    assert [i["title"] for i in r["ideas"]] == ["CSV export"]
    assert r["dropped"] == 7


def test_unreachable_registry_keeps_the_library_without_a_link():
    def down(request):
        raise httpx.ConnectError("offline")
    with httpx.Client(transport=httpx.MockTransport(down)) as http:
        assert package_link("python", "pydantic", http) == (True, None)
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503))) as http:
        assert package_link("javascript", "@scope/pkg", http) == (True, None)


def test_prompt_lists_known_findings_and_stays_in_the_limit(tmp_path, cfg):
    text = "def f():\n    return 1\n" * 2000
    structure, _ = structure_of(tmp_path, cfg, {"a.py": text})
    insights = {"findings": [{"title": "No automated tests"}]}
    prompt = build_advice_prompt("p", structure, [], {"a.py": text}, None, insights, ["Unused import 'os'"], 6000)
    assert "- No automated tests" in prompt and "Unused import" in prompt and "'os'" not in prompt
    assert len(prompt) < 6500
    assert issue_types(["Unused import 'os'", "Unused import `re`"]) == ["Unused import ..."]


class Advisor(FakeAI):
    fail_advice = False

    def generate(self, system, prompt, output):
        if output is not ProjectAdvice:
            return super().generate(system, prompt, output)
        self.calls.append("<advise>")
        self.prompt = prompt
        if self.fail_advice:
            raise AIError("Rate limit reached.")
        return ProjectAdvice(**ANSWER)


@pytest.fixture
def advisor(cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr("cleanup_agent.advice.package_link", lambda e, n, c: (n == "pydantic", "https://pypi.org/project/pydantic/"))
    fake = Advisor({"calcTotal": (GOOD_CALC, "low")})
    return TestClient(create_app(cfg, refactorer_factory=lambda _: fake)), fake


def test_advice_reads_the_project_first_and_ends_up_in_the_report(advisor, cfg):
    c, fake = advisor
    sid = upload(c)
    before = c.get(f"/api/sessions/{sid}").json()
    assert before["insights"]["findings"] and before["advice"] is None
    assert "_AI ideas have not been generated" in c.get(f"/api/sessions/{sid}/download/report").text

    assert c.post(f"/api/sessions/{sid}/advise").status_code == 200
    s = finish(c, sid, "advice_job")
    assert fake.calls == ["<understand>", "<advise>"] and "Purpose: Totals shop orders." in fake.prompt
    assert s["advice_job"]["status"] == "done" and [i["title"] for i in s["advice"]["ideas"]] == ["CSV export"]

    report = c.get(f"/api/sessions/{sid}/download/report").text
    order = ["## Summary", "## What the project does", "## What was cleaned up", "## Verification",
             "## Recommended tools and resources", "## Technical insights", "## Future development", "## Appendix"]
    positions = [report.index(h) for h in order]
    assert positions == sorted(positions)
    assert "[pydantic](https://pypi.org/project/pydantic/)" in report and "### CSV export (effort: small)" in report

    c.post(f"/api/sessions/{sid}/advise")
    finish(c, sid, "advice_job")
    assert fake.calls.count("<understand>") == 1


def test_failed_advice_keeps_the_previous_one(advisor):
    c, fake = advisor
    sid = upload(c)
    c.post(f"/api/sessions/{sid}/advise")
    finish(c, sid, "advice_job")
    fake.fail_advice = True
    c.post(f"/api/sessions/{sid}/advise")
    s = finish(c, sid, "advice_job")
    assert s["advice_job"] | {"finished": 0} == {"status": "error", "finished": 0, "message": "Rate limit reached."}
    assert s["advice"]["ideas"]


def test_advice_needs_ai(cfg, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    c = TestClient(create_app(cfg))
    assert c.post(f"/api/sessions/{upload(c)}/advise").status_code == 400
