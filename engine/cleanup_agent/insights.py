"""Weak points, recommended tools and learning resources, computed from the project without AI.

Each entry exists because of something found in the code, and says what. Links come only from the
lists in this file, so a recommendation can never point to an invented page.
"""
from __future__ import annotations

import posixpath
import re
from collections import Counter

from .analysis.structure import is_test_path
from .config import Settings

LARGE_FILE_LINES = 500
MAX_EVIDENCE = 8
SEVERITY = {"high": 0, "medium": 1, "low": 2}

LOCKFILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb", "npm-shrinkwrap.json"}
LINT_CONFIGS = {
    "python": r"(ruff|\.ruff)\.toml|\.flake8|\.pylintrc|pylintrc",
    "javascript": r"\.eslintrc(\..+)?|eslint\.config\..+|biome\.jsonc?",
}
CI_FILES = r"\.github/workflows/.+\.ya?ml|\.gitlab-ci\.yml|azure-pipelines\.yml|Jenkinsfile|\.circleci/config\.yml|bitbucket-pipelines\.yml"

FRAMEWORK_DOCS = {
    "React": "https://react.dev/learn", "Next.js": "https://nextjs.org/docs", "Vue": "https://vuejs.org/guide/introduction.html",
    "Nuxt": "https://nuxt.com/docs", "Angular": "https://angular.dev/overview", "Svelte": "https://svelte.dev/docs",
    "Express": "https://expressjs.com/", "Fastify": "https://fastify.dev/docs/latest/", "NestJS": "https://docs.nestjs.com/",
    "Koa": "https://koajs.com/", "Electron": "https://www.electronjs.org/docs/latest/",
    "React Native": "https://reactnative.dev/docs/getting-started", "Vite": "https://vite.dev/guide/",
    "Tailwind CSS": "https://tailwindcss.com/docs", "Prisma": "https://www.prisma.io/docs", "Mongoose": "https://mongoosejs.com/docs/",
    "Jest": "https://jestjs.io/docs/getting-started", "Vitest": "https://vitest.dev/guide/", "Playwright": "https://playwright.dev/docs/intro",
    "Django": "https://docs.djangoproject.com/", "Flask": "https://flask.palletsprojects.com/", "FastAPI": "https://fastapi.tiangolo.com/",
    "Streamlit": "https://docs.streamlit.io/", "SQLAlchemy": "https://docs.sqlalchemy.org/", "Celery": "https://docs.celeryq.dev/",
    "pandas": "https://pandas.pydata.org/docs/", "NumPy": "https://numpy.org/doc/stable/",
    "PyTorch": "https://docs.pytorch.org/docs/stable/index.html", "TensorFlow": "https://www.tensorflow.org/guide",
    "scikit-learn": "https://scikit-learn.org/stable/user_guide.html", "pytest": "https://docs.pytest.org/",
    "LangChain": "https://docs.langchain.com/", "OpenAI SDK": "https://platform.openai.com/docs", "Anthropic SDK": "https://docs.claude.com/",
    "Groq SDK": "https://console.groq.com/docs", "Laravel": "https://laravel.com/docs", "Symfony": "https://symfony.com/doc/current/index.html",
    "PHPUnit": "https://phpunit.de/", "Spring": "https://spring.io/projects/spring-framework",
    "Spring Boot": "https://spring.io/projects/spring-boot", "JUnit": "https://junit.org/", "Hibernate": "https://hibernate.org/orm/documentation/",
}


class _Facts:
    """The few aggregates that the rules below ask about."""

    def __init__(self, structure: dict, files: list[dict], functions: list[dict], issues: list[dict]) -> None:
        self.structure, self.functions, self.issues = structure, functions, issues
        self.paths = [f["path"] for f in files]
        self.names = {posixpath.basename(p) for p in self.paths}
        self.source = [f for f in files if f["status"] in ("analyzed", "parse_error")]
        self.code = [f for f in self.source if not is_test_path(f["path"])]
        self.tests = [f["path"] for f in self.source if is_test_path(f["path"])]
        self.languages = Counter("javascript" if f["language"] == "typescript" else f["language"] for f in self.code)
        self.language_of = {f["path"]: f["language"] for f in self.source}
        self.packages = {p["name"].lower() for p in structure["packages"]}
        self.categories = Counter(i["category"] for i in issues)

    def count(self, category: str, *languages: str) -> int:
        return sum(i["category"] == category and self.language_of.get(i["file"]) in languages for i in self.issues)

    def has_file(self, pattern: str) -> bool:
        return any(re.fullmatch(rf"(.*/)?({pattern})", p) for p in self.paths)

    def untested(self) -> list[str]:
        """Source files that no test reaches through imports, directly or through other files."""
        graph: dict[str, list[str]] = {}
        for a, b in self.structure["links"]:
            graph.setdefault(a, []).append(b)
        reached, todo = set(self.tests), list(self.tests)
        while todo:
            for t in graph.get(todo.pop(), []):
                if t not in reached:
                    reached.add(t)
                    todo.append(t)
        decisions = Counter()
        for f in self.functions:
            decisions[f["file"]] += f["complexity"]
        return sorted((f["path"] for f in self.code if f["path"] not in reached and decisions[f["path"]]), key=lambda p: (-decisions[p], p))


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def build_insights(structure: dict, files: list[dict], functions: list[dict], issues: list[dict], cfg: Settings) -> dict:
    facts = _Facts(structure, files, functions, issues)
    return {"findings": _findings(facts, cfg), "tools": _tools(facts), "resources": _resources(facts)}


# ---------------------------------------------------------------- weak points

def _findings(x: _Facts, cfg: Settings) -> list[dict]:
    s = x.structure
    out: list[dict] = []

    def add(area: str, severity: str, title: str, detail: str, action: str, evidence=()) -> None:
        evidence = list(evidence)
        out.append({"area": area, "severity": severity, "title": title, "detail": detail, "action": action,
                    "evidence": evidence[:MAX_EVIDENCE], "evidence_total": len(evidence)})

    secrets = [p for p in x.paths if re.fullmatch(r"\.env(\.(local|production|prod|staging|development))?", posixpath.basename(p))]
    if secrets:
        add("security", "high", "Environment file inside the project",
            "Files like .env usually hold passwords and API keys. They were part of the upload, so they may also be in version control.",
            "Keep them out of version control, commit an .env.example without values, and replace any key that was ever shared.", secrets)
    if s["cycles"]:
        add("architecture", "high" if any(len(c) > 3 for c in s["cycles"]) else "medium",
            f"{_plural(len(s['cycles']), 'group')} of files import each other in a circle",
            "None of these files can be understood, tested or reused without the others, and the load order can cause errors.",
            "Move what they share into a separate file that imports none of them.", [", ".join(c[:6]) for c in s["cycles"]])
    pairs = sorted({tuple(sorted((m["path"], d))) for m in s["modules"] for d in m["depends_on"] if d in m["used_by"]})
    if pairs:
        add("architecture", "medium", "Modules that depend on each other in both directions",
            "A change in one side can force a change in the other, so the boundary between them doesn't protect anything.",
            "Decide which module is the lower layer and remove its imports of the other one.", [f"{a} and {b}" for a, b in pairs])

    if x.code and not x.tests:
        add("testing", "high", "No automated tests",
            "Nothing shows whether a change breaks existing behavior, which makes every cleanup or feature riskier.",
            "Start with tests for the most complex functions, then run them on every change.")
    elif x.tests and (untested := x.untested()):
        share = len(untested) / max(1, len(x.code))
        add("testing", "medium" if share > 0.3 else "low", f"{_plural(len(untested), 'source file')} not reached by any test",
            f"{len(untested)} of {len(x.code)} source files contain logic but are not imported by a test, directly or indirectly. "
            "Tests that go through HTTP or a browser can't be seen here.",
            "Add tests for the first files in this list: they contain the most decisions.", untested)

    used_by = Counter(b for _, b in s["links"])
    worst: dict[str, dict] = {}
    for f in x.functions:
        if f["complexity"] > cfg.complexity_warn and not is_test_path(f["file"]) and f["complexity"] > worst.get(f["file"], f | {"complexity": 0})["complexity"]:
            worst[f["file"]] = f
    hot = sorted(worst.values(), key=lambda f: (-f["complexity"] * (1 + used_by[f["file"]]), f["file"]))
    if hot:
        add("debt", "high" if hot[0]["complexity"] > cfg.complexity_high else "medium", "Complex functions slow down changes",
            f"{_plural(len(hot), 'file')} {'has' if len(hot) == 1 else 'have'} functions above complexity {cfg.complexity_warn}. The list starts with those that also have the most dependents.",
            "Refactor from the top of the list, with tests in place first.",
            [f"{f['file']}: {f['qualname']} (complexity {f['complexity']}, file used by {used_by[f['file']]})" for f in hot])
    large = sorted((f for f in x.code if f["lines"] > LARGE_FILE_LINES), key=lambda f: -f["lines"])
    if large:
        add("debt", "medium", f"{_plural(len(large), 'file')} longer than {LARGE_FILE_LINES} lines",
            "Very long files usually mix several responsibilities and cause merge conflicts.",
            "Split them by responsibility.", [f"{f['path']} ({f['lines']} lines)" for f in large])
    copies = x.categories["duplicate_code"] + x.categories["repeated_logic"]
    if copies:
        add("debt", "medium" if copies > 3 else "low", f"Logic repeated in {_plural(copies, 'place')}",
            "Copies drift apart: a fix in one is easily forgotten in the others.", "Move the shared steps into one function.",
            [f"{i['file']}:{i['line']} {i['title']}" for i in x.issues if i["category"] in ("duplicate_code", "repeated_logic")])
    if x.categories["error_handling"] >= 3:
        by_file = Counter(i["file"] for i in x.issues if i["category"] == "error_handling")
        add("debt", "medium", "Errors are handled inconsistently",
            f"{x.categories['error_handling']} places ignore, hide or don't handle errors, so failures are hard to notice and trace.",
            "Agree on one approach: which errors to handle, where to log them, and what callers receive.",
            [f"{p} ({n})" for p, n in by_file.most_common()])

    undeclared = [p["name"] for p in s["packages"] if not p["declared"]]
    if undeclared:
        add("dependencies", "medium", f"{_plural(len(undeclared), 'package')} used but not declared",
            "The code imports them, but no dependency file lists them. A fresh install will fail or depend on luck.",
            "Add them to the dependency file with a version.", undeclared)
    if s["missing_imports"]:
        add("dependencies", "medium", "Imports of files that are not in the project",
            "These files were not in the upload. If they are missing from the repository too, this code can't run.",
            "Restore the files or remove the imports.", [f"{m['file']} imports {m['import']}" for m in s["missing_imports"]])
    loose = [p["name"] for p in s["packages"] if p["declared"] and p["ecosystem"] == "python" and not p["version"]]
    if loose and not x.names & {"poetry.lock", "uv.lock", "Pipfile.lock", "pdm.lock"}:
        add("dependencies", "low", "Python packages without a version", "Installing later can bring in a newer, incompatible release.",
            "Pin versions, or use a lock file.", loose)
    if any(p["declared"] and p["ecosystem"] == "javascript" for p in s["packages"]) and not x.names & LOCKFILES:
        add("dependencies", "medium", "No lock file for the JavaScript packages", "Every install can produce different versions.",
            "Commit package-lock.json, or the lock file of your package manager.")

    if len(x.code) >= 3 and not x.has_file(CI_FILES):
        add("process", "low", "No automated checks on changes", "No CI configuration was found, so tests and linting depend on someone remembering them.",
            "Run them automatically on every push.")
    if not s["readme"]:
        add("process", "low", "No README", "New developers have to work out the purpose and the setup from the code.",
            "Describe what the project does, how to run it and how to test it. The Document page can write a first version.")
    return sorted(out, key=lambda f: SEVERITY[f["severity"]])


# ---------------------------------------------------------------- tools and resources

def _tools(x: _Facts) -> list[dict]:
    out: list[dict] = []

    def add(name: str, url: str, purpose: str, why: str) -> None:
        out.append({"name": name, "url": url, "purpose": purpose, "why": why})

    py, js = x.languages["python"], x.languages["javascript"]
    cycles = {x.language_of.get(p) for c in x.structure["cycles"] for p in c}
    own_lint = {lang: x.has_file(pattern) for lang, pattern in LINT_CONFIGS.items()}
    if py and "ruff" not in x.packages and not own_lint["python"]:
        n = x.count("unused_import", "python") + x.count("unused_variable", "python")
        add("Ruff", "https://docs.astral.sh/ruff/", "Python linter and formatter",
            f"It finds unused names like the {n} reported here, removes unused imports automatically, and stops new ones." if n else f"No linter is set up for the {_plural(py, 'Python file')}.")
    if py >= 3 and not x.packages & {"mypy", "pyright"} and not x.has_file(r"mypy\.ini|pyrightconfig\.json"):
        add("mypy", "https://mypy.readthedocs.io/", "Type checker for Python", f"It checks calls between the {_plural(py, 'Python file')} without running them, which makes refactoring safer.")
    if py and not any(p.endswith(".py") for p in x.tests):
        add("pytest", "https://docs.pytest.org/", "Test framework for Python", "The Python code has no tests yet.")
    elif py and "pytest-cov" not in x.packages and "coverage" not in x.packages:
        add("pytest-cov", "https://pytest-cov.readthedocs.io/", "Test coverage for pytest", "Tests exist, but nothing measures which lines they cover.")
    if any(p["declared"] and p["ecosystem"] == "python" for p in x.structure["packages"]) and "pip-audit" not in x.packages:
        add("pip-audit", "https://pypi.org/project/pip-audit/", "Vulnerability scanner for Python packages", "It checks the declared Python packages for known security problems.")

    if js and not x.packages & {"eslint", "@biomejs/biome", "oxlint"} and not own_lint["javascript"]:
        n = sum(x.count(c, "javascript", "typescript") for c in ("unused_import", "unused_variable", "maintainability"))
        add("ESLint", "https://eslint.org/docs/latest/", "Linter for JavaScript and TypeScript",
            f"It catches the kind of small problems found here in {n} places, such as unused names and loose comparisons." if n > 1 else f"No linter is set up for the {_plural(js, 'JavaScript or TypeScript file')}.")
    if js and not any(x.language_of.get(p) in ("javascript", "typescript") for p in x.tests) and not x.packages & {"jest", "vitest", "mocha"}:
        add("Vitest", "https://vitest.dev/guide/", "Test framework for JavaScript and TypeScript", "The JavaScript code has no tests yet.")
    plain = sum(f["language"] == "javascript" for f in x.code)
    if plain >= 5 and "typescript" not in x.packages:
        add("TypeScript", "https://www.typescriptlang.org/docs/", "Types for JavaScript", f"{plain} files are plain JavaScript. It can be adopted file by file and shows broken calls while you edit.")
    if any(x.language_of.get(r["file"]) in ("javascript", "typescript") for r in x.structure["routes"]) and not x.packages & {"zod", "joi", "yup", "ajv", "valibot"}:
        add("Zod", "https://zod.dev/", "Input validation for JavaScript and TypeScript", "The project has HTTP routes, but no validation library to check what they receive.")
    if any(p["declared"] and p["ecosystem"] == "javascript" for p in x.structure["packages"]):
        add("npm audit", "https://docs.npmjs.com/cli/commands/npm-audit", "Vulnerability scanner for npm packages", "It checks the declared npm packages for known security problems. It is already part of npm.")

    if x.languages["java"]:
        add("SpotBugs", "https://spotbugs.github.io/", "Bug finder for Java", "This tool checks Java only on the surface. SpotBugs analyzes the compiled code in depth.")
    if x.languages["php"] and "phpstan/phpstan" not in x.packages:
        add("PHPStan", "https://phpstan.org/user-guide/getting-started", "Static analysis for PHP", "This tool checks PHP only on the surface. PHPStan finds type errors and undefined calls.")

    if cycles & {"javascript", "typescript"}:
        add("dependency-cruiser", "https://github.com/sverweij/dependency-cruiser", "Import rules for JavaScript", "It reports circular imports like the ones found here, and can block new ones.")
    if "python" in cycles:
        add("Import Linter", "https://import-linter.readthedocs.io/", "Import rules for Python", "It enforces layers between modules, so circular imports like the ones found here can't come back.")
    if x.categories["duplicate_code"] >= 3:
        add("jscpd", "https://github.com/kucherenko/jscpd", "Copy and paste detector", f"It keeps track of duplicates like the {x.categories['duplicate_code']} blocks found here, in many languages.")
    if len(x.code) >= 3 and not x.has_file(CI_FILES):
        add("GitHub Actions", "https://docs.github.com/en/actions", "Automated checks", "No CI was found. It can run the linter and the tests on every push.")
    elif x.structure["packages"] and x.has_file(r"\.github/workflows/.+") and not x.has_file(r"\.github/dependabot\.ya?ml|renovate\.json"):
        add("Dependabot", "https://docs.github.com/en/code-security/dependabot", "Automatic dependency updates", "The project uses GitHub, but nothing keeps its packages up to date.")
    return out


def _resources(x: _Facts) -> list[dict]:
    out = []

    def add(kind: str, title: str, url: str, why: str) -> None:
        out.append({"kind": kind, "title": title, "url": url, "why": why})

    for f in x.structure["frameworks"]:
        if f in FRAMEWORK_DOCS:
            add("documentation", f"{f} documentation", FRAMEWORK_DOCS[f], f"The project uses {f}.")
    hard = sum(x.categories[c] for c in ("complexity", "deep_nesting", "long_function"))
    if hard or x.categories["repeated_logic"] or x.categories["duplicate_code"]:
        add("guide", "Refactoring techniques", "https://refactoring.guru/refactoring", "Step-by-step ways to fix long, nested and repeated code like the examples found here.")
    if hard:
        add("research", "A Complexity Measure (McCabe, 1976)", "https://doi.org/10.1109/TSE.1976.233837", "The paper behind the complexity numbers in this report.")
    if x.untested() or not x.tests:
        add("guide", "The Practical Test Pyramid", "https://martinfowler.com/articles/practical-test-pyramid.html", "How to decide what to test first, and at which level.")
    if x.structure["routes"]:
        add("guide", "OWASP API Security Top 10", "https://owasp.org/API-Security/", f"The project exposes {_plural(len(x.structure['routes']), 'HTTP route')}. These are the most common ways APIs get attacked.")
    if x.has_file(r"\.env(\..+)?"):
        add("guide", "The Twelve-Factor App: config", "https://12factor.net/config", "The project uses environment files. This explains how to keep settings and secrets out of the code.")
    if x.count("error_handling", "python"):
        add("documentation", "Python: errors and exceptions", "https://docs.python.org/3/tutorial/errors.html", "Several issues here are about missing or hidden error handling.")
    if x.count("error_handling", "javascript", "typescript"):
        add("documentation", "MDN: control flow and error handling", "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide/Control_flow_and_error_handling", "Several issues here are about missing or hidden error handling.")
    if len(x.issues) >= 20:
        add("guide", "Technical debt", "https://martinfowler.com/bliki/TechnicalDebt.html", "How to decide which of the issues are worth fixing now.")
    return out
