"""Project understanding: computed structure, checking of AI claims, and use in refactoring."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from cleanup_agent.analysis import analyze_project
from cleanup_agent.analysis.structure import build_structure
from cleanup_agent.app import create_app
from cleanup_agent.refactor.ai_refactor import AIError
from cleanup_agent.understanding import ProjectUnderstanding, _find_line, build_understanding_prompt
from conftest import wait_for
from test_groq import make
from test_workflow import GOOD_CALC, FakeRefactorer, upload


def structure_of(tmp_path, cfg, files):
    for name, text in files.items():
        p = tmp_path / "p" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    pa = analyze_project(tmp_path / "p", list(files), cfg)
    return build_structure(tmp_path / "p", list(files), pa.sources, pa.functions), pa


def test_python_structure(tmp_path, cfg):
    s, _ = structure_of(tmp_path, cfg, {
        "requirements.txt": "fastapi>=0.1\nPyYAML==6.0  # config\n-r other.txt\n",
        "app/main.py": "import json\nimport yaml\nimport redis\nfrom fastapi import FastAPI\nfrom .models import Order\nfrom app.utils import helpers\n"
                       "app = FastAPI()\n\n@app.get('/orders/{id}')\ndef get(id):\n    return Order\n\nif __name__ == '__main__':\n    pass\n",
        "app/__init__.py": "",
        "app/models.py": "from . import cycle\nclass Order: pass\n",
        "app/cycle.py": "from .models import Order\n",
        "app/lazy.py": "def f():\n    from .main import app\n    return app\n",
        "app/utils/helpers.py": "from ..gone import x\n",
        "tests/test_main.py": "from app.main import app\n",
    })
    links = {tuple(x) for x in s["links"]}
    assert {("app/main.py", "app/models.py"), ("app/main.py", "app/utils/helpers.py"), ("tests/test_main.py", "app/main.py")} <= links
    assert s["cycles"] == [["app/cycle.py", "app/models.py"]]  # the import inside a function is not a cycle
    pk = {p["name"]: p for p in s["packages"]}
    assert pk["PyYAML"]["used_in"] == 1 and pk["PyYAML"]["version"] == "==6.0"
    assert pk["redis"]["declared"] is False and "json" not in pk
    assert s["routes"] == [{"method": "GET", "path": "/orders/{id}", "file": "app/main.py", "line": 10}]
    assert s["entry_points"][0]["path"] == "app/main.py" and s["frameworks"] == ["FastAPI"]
    assert s["missing_imports"] == [{"file": "app/utils/helpers.py", "import": "..gone"}]


def test_javascript_structure(tmp_path, cfg):
    s, _ = structure_of(tmp_path, cfg, {
        "package.json": json.dumps({"name": "shop", "main": "src/server.js", "scripts": {"start": "node src/server.js"},
                                    "dependencies": {"express": "^4", "@scope/kit": "1"}}),
        "tsconfig.json": '{ // comment\n "compilerOptions": {"paths": {"@/*": ["./src/*"],}}, }',
        "src/server.js": "const express = require('express');\nimport kit from '@scope/kit/deep';\nimport fs from 'node:fs';\n"
                         "// import x from 'commented'\nconst s = \"import y from 'instring'\";\napp.get('/health', h);\nimport './lib/a.js';\n",
        "src/lib/a.ts": "import type { B } from './b';\nimport { c } from '@/lib';\n",
        "src/lib/b.ts": "import { a } from './a';\n",
        "src/lib/index.ts": "export const c = 1;\n",
        "src/app/(shop)/api/cart/[id]/route.ts": "export async function GET() {}\nimport z from 'zod';\n",
    })
    assert {tuple(x) for x in s["links"]} == {("src/server.js", "src/lib/a.ts"), ("src/lib/a.ts", "src/lib/b.ts"),
                                              ("src/lib/a.ts", "src/lib/index.ts"), ("src/lib/b.ts", "src/lib/a.ts")}
    assert s["cycles"] == []  # type-only imports disappear at runtime
    assert {p["name"]: p["declared"] for p in s["packages"]} == {"express": True, "@scope/kit": True, "zod": False}
    assert {(r["method"], r["path"]) for r in s["routes"]} == {("GET", "/health"), ("GET", "/api/cart/[id]")}


def test_java_and_php_links(tmp_path, cfg):
    s, _ = structure_of(tmp_path, cfg, {
        "src/shop/Cart.java": "package shop;\nimport shop.tax.Rates;\nclass Cart { Item i; Rates r; }\n",
        "src/shop/Item.java": "package shop;\nclass Item {}\n",
        "src/shop/tax/Rates.java": "package shop.tax;\npublic class Rates {}\n",
        "lib/Report.php": "<?php\nnamespace App;\nuse App\\Row;\nrequire_once __DIR__ . '/util.php';\nclass Report {}\n",
        "lib/Row.php": "<?php\nnamespace App;\nclass Row {}\n",
        "lib/util.php": "<?php\nfunction u() {}\n",
        "pom.xml": "<dependency><groupId>org.springframework</groupId><artifactId>spring-web</artifactId><version>6</version></dependency>",
    })
    assert {tuple(x) for x in s["links"]} == {
        ("src/shop/Cart.java", "src/shop/Item.java"), ("src/shop/Cart.java", "src/shop/tax/Rates.java"),
        ("lib/Report.php", "lib/Row.php"), ("lib/Report.php", "lib/util.php")}
    assert s["packages"][0]["name"] == "org.springframework:spring-web" and s["packages"][0]["used_in"] is None


@pytest.mark.parametrize("name,text", [
    ("package.json", '{"dependencies": ["x"], "scripts": 3, "bin": [1], "main": {}}'), ("package.json", "[" * 100000),
    ("pyproject.toml", "project = 3"), ("pyproject.toml", '[project]\ndependencies = 5'), ("composer.json", "null"),
    ("pom.xml", "<dependency>" * 5000), ("tsconfig.json", '{"compilerOptions": {"paths": {"@/*": 1}}}'),
], ids=range(7))
def test_malformed_manifests_are_harmless(tmp_path, cfg, name, text):
    s, _ = structure_of(tmp_path, cfg, {name: text, "a.py": "def broken(:\n"})
    assert s["packages"] == [] and len(s["modules"]) == 1


def test_prompt_respects_budget_and_reports_coverage(tmp_path, cfg):
    s, pa = structure_of(tmp_path, cfg, {f"m{i}/f.py": f"def f{i}(x):\n" + "    x += 1\n" * 400 for i in range(12)})
    texts = {p: t for p, (_, t) in pa.sources.items()}
    prompt, full, partial = build_understanding_prompt("p", s, [f.to_dict() for f in pa.functions], texts, 14_000)
    assert len(prompt) < 15_500 and 0 < len(full) + len(partial) < 12


def test_quotes_must_match_the_code():
    text = "a = 1\nif total > 100:\n    fee = 10\n"
    assert _find_line(text, "if total > 100:") == 2
    assert _find_line(text, "if total>100: fee = 10") == 2  # joined lines are still a real quote
    assert _find_line(text, "if total > 200:") is None
    assert _find_line(text, "a") is None


class FakeAI(FakeRefactorer):
    project_chars = 14_000
    fail = False

    def generate(self, system, prompt, output):
        self.calls.append("<understand>")
        if self.fail:
            raise AIError("Rate limit reached.")
        return ProjectUnderstanding(
            purpose="Totals shop orders.", summary="S", architecture_style="scripts", architecture="A",
            modules=[{"path": "shop", "responsibility": "Orders"}, {"path": "invented", "responsibility": "?"}],
            business_rules=[
                {"title": "Half price", "description": "HALF halves the total", "file": "shop/orders.py", "evidence": 'elif discount_code == "HALF":'},
                {"title": "Invented", "description": "x", "file": "shop/orders.py", "evidence": "if customer.is_admin():"},
                {"title": "No file", "description": "x", "file": "../secret.py", "evidence": "import os, sys"}],
            workflows=[{"name": "W", "steps": ["load"]}], open_questions=[])

    def propose(self, path, lang, text, fn, issues, project_context=""):
        self.contexts = {**getattr(self, "contexts", {}), fn.qualname: project_context}
        return super().propose(path, lang, text, fn, issues)


@pytest.fixture
def ai(cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    fake = FakeAI({"calcTotal": (GOOD_CALC, "low")})
    return TestClient(create_app(cfg, refactorer_factory=lambda _: fake)), fake


def finish(c, sid, job):
    wait_for(lambda: c.get(f"/api/sessions/{sid}/status").json()[job]["status"] != "running")
    return c.get(f"/api/sessions/{sid}").json()


def test_understanding_keeps_only_verified_claims(ai):
    c, _ = ai
    sid = upload(c)
    view = c.get(f"/api/sessions/{sid}").json()
    assert view["understanding"] is None and "shop" in [m["path"] for m in view["structure"]["modules"]]
    assert c.post(f"/api/sessions/{sid}/understand").status_code == 200
    view = finish(c, sid, "understand_job")
    u = view["understanding"]
    assert u["modules"] == {"shop": "Orders"}
    assert [(r["title"], r["line"]) for r in u["business_rules"]] == [("Half price", 30)]
    assert u["dropped"] == 3 and u["coverage"]["files_total"] == 8
    report = c.get(f"/api/sessions/{sid}/download/report").text
    assert "Totals shop orders." in report and "`shop/orders.py:30`" in report


def test_refactoring_understands_the_project_first(ai):
    c, fake = ai
    sid = upload(c)
    c.post(f"/api/sessions/{sid}/refactor", json={"limit": 30})
    view = finish(c, sid, "ai_job")
    assert fake.calls[0] == "<understand>" and fake.calls.count("<understand>") == 1 and view["understanding"]
    assert "Totals shop orders." in fake.contexts["calcTotal"] and "Half price" in fake.contexts["calcTotal"]
    assert "Half price" not in fake.contexts["load_orders"]


def test_refactoring_works_when_understanding_fails(ai):
    c, fake = ai
    fake.fail = True
    sid = upload(c)
    c.post(f"/api/sessions/{sid}/refactor", json={"limit": 30})
    view = finish(c, sid, "ai_job")
    assert view["ai_job"]["status"] == "done" and any(s["symbol"] == "calcTotal" for s in view["suggestions"])
    assert view["understand_job"]["message"] == "Rate limit reached." and fake.contexts["calcTotal"] == ""


def test_groq_generate_retries_broken_json(cfg):
    answer = {"purpose": "P", "summary": "", "architecture_style": "", "architecture": "", "modules": [],
              "business_rules": [], "workflows": [], "open_questions": []}
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        if len(bodies) == 1:
            return httpx.Response(400, json={"error": {"code": "json_validate_failed", "message": "bad"}})
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]})

    assert make(cfg, handler).generate("sys", "prompt", ProjectUnderstanding).purpose == "P"
    schema = bodies[0]["response_format"]["json_schema"]["schema"]
    assert len(bodies) == 2 and "$defs" not in schema and "$ref" not in json.dumps(schema)
    rule = schema["properties"]["business_rules"]["items"]
    assert rule["additionalProperties"] is False and "title" in rule["required"] and "title" in rule["properties"]
