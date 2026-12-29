"""Facts about how a project is put together: modules, dependencies, entry points, HTTP routes.

Everything here is computed from the code, without AI, so it can be trusted as the basis for the
AI explanation in understanding.py.
"""
from __future__ import annotations

import ast
import posixpath
import re
from collections import Counter
from pathlib import Path

from ..ingest import read_source
from ..models import FunctionInfo
from ..textutil import LineIndex
from .imports import ImportResolver
from .manifests import FRAMEWORKS, MAX_MANIFEST_BYTES, import_key, is_manifest, parse_manifest

MAX_MODULES = 14
MAX_ROUTES = 200
README_CHARS = 6000
HTTP_METHODS = ("get", "post", "put", "patch", "delete")
ENTRY_NAMES = {"main.py", "app.py", "manage.py", "wsgi.py", "asgi.py", "__main__.py", "server.js", "server.ts", "index.php", "artisan"}
_TEST_RE = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|(^|/)test_[^/]*\.py$|_test\.py$|\.(test|spec)\.\w+$|Tests?\.(java|php)$")


def is_test_path(path: str) -> bool:
    return _TEST_RE.search(path) is not None


def build_structure(root: Path, files: list[str], sources: dict[str, tuple[str, str]],
                    functions: list[FunctionInfo]) -> dict:
    def read(rel: str, limit: int = MAX_MANIFEST_BYTES) -> str:
        src, _ = read_source(root / rel, limit)
        return src.text if src else ""

    deps: list[dict] = []
    extras: dict[str, dict] = {}
    for f in files:
        if is_manifest(f):
            found, extras[f] = parse_manifest(f, read(f))
            deps += found
    ts_configs = {f: read(f) for f in files if re.search(r"(^|/)(ts|js)config[\w.]*\.json$", f)}
    resolver = ImportResolver(files, sources, ts_configs)
    imports = {p: resolver.resolve(p) for p in sources}

    module_of = _group_modules(sorted(sources))
    used_by: Counter[str] = Counter(t for imp in imports.values() for t in imp.internal)
    readme = next((f for f in sorted(files, key=lambda f: (f.count("/"), f))
                   if re.fullmatch(r"readme(\.(md|rst|txt))?", posixpath.basename(f), re.I)), None)
    packages = _packages(deps, imports, sources, extras)
    return {
        "readme": {"path": readme, "text": read(readme)[:README_CHARS]} if readme else None,
        "description": next((e["description"] for _, e in sorted(extras.items(), key=lambda x: x[0].count("/"))
                             if e.get("description")), ""),
        "modules": _modules(sources, functions, imports, module_of),
        "entry_points": _entry_points(files, sources, extras, resolver),
        "routes": _routes(sources, resolver),
        "frameworks": _frameworks(deps, imports),
        "packages": packages,
        "central_files": [{"path": p, "used_by": n} for p, n in sorted(used_by.items(), key=lambda x: (-x[1], x[0]))
                          if n > 1 and p in sources][:8],
        "cycles": _cycles(imports)[:20],
        "missing_imports": [{"file": p, "import": name} for p in sorted(imports) for name in sorted(imports[p].missing)][:50],
        "links": sorted([p, t] for p, imp in imports.items() for t in imp.internal)[:20000],
    }


# ---------------------------------------------------------------- modules

def _group_modules(paths: list[str]) -> dict[str, str]:
    """Group files by folder, splitting big folders until the map is detailed but still readable."""
    groups: dict[str, list[str]] = {"": paths}
    done: set[str] = set()
    while True:
        open_groups = [g for g in groups if g not in done]
        if not open_groups:
            break
        g = max(open_groups, key=lambda k: len(groups[k]))
        parts: dict[str, list[str]] = {}
        for p in groups[g]:
            rest = p[len(g) + 1:] if g else p
            head = rest.split("/", 1)[0] if "/" in rest else ""
            parts.setdefault(f"{g}/{head}".strip("/") if head else g, []).append(p)
        big_enough = len(parts) == 1 or len(groups[g]) > max(3, 0.25 * len(paths))
        if set(parts) == {g} or (g and (not big_enough or len(groups) - 1 + len(parts) > MAX_MODULES)):
            done.add(g)
            continue
        del groups[g]
        groups.update(parts)
        if g in parts:
            done.add(g)
    return {p: g for g, ps in groups.items() for p in ps}


def _modules(sources, functions, imports, module_of) -> list[dict]:
    mods: dict[str, dict] = {}
    for p, (lang, text) in sources.items():
        m = mods.setdefault(module_of[p], {"files": 0, "lines": 0, "functions": 0, "tests": 0,
                                           "languages": Counter(), "out": Counter(), "in": Counter()})
        m["files"] += 1
        m["lines"] += text.count("\n") + (not text.endswith("\n") and bool(text))
        m["tests"] += is_test_path(p)
        m["languages"][lang] += 1
    for f in functions:
        mods[module_of[f.file]]["functions"] += 1
    for p, imp in imports.items():
        for t in imp.internal:
            a, b = module_of[p], module_of.get(t)
            if b is not None and a != b:
                mods[a]["out"][b] += 1
                mods[b]["in"][a] += 1
    return [{"path": path or ".", "files": m["files"], "lines": m["lines"], "functions": m["functions"],
             "is_tests": m["tests"] == m["files"], "languages": [x for x, _ in m["languages"].most_common()],
             "depends_on": [x or "." for x, _ in m["out"].most_common()],
             "used_by": [x or "." for x, _ in m["in"].most_common()]}
            for path, m in sorted(mods.items(), key=lambda x: (x[1]["tests"] == x[1]["files"], -x[1]["lines"], x[0]))]


def _cycles(imports) -> list[list[str]]:
    """Groups of files that import each other at load time (strongly connected components)."""
    graph = {p: [t for t, lazy in imp.internal.items() if not lazy and t in imports] for p, imp in imports.items()}
    reverse: dict[str, list[str]] = {p: [] for p in graph}
    for p, targets in graph.items():
        for t in targets:
            reverse[t].append(p)

    order, seen = [], set()
    for start in graph:
        if start in seen:
            continue
        seen.add(start)
        stack = [(start, iter(graph[start]))]
        while stack:
            node, it = stack[-1]
            nxt = next((t for t in it if t not in seen), None)
            if nxt is None:
                order.append(node)
                stack.pop()
            else:
                seen.add(nxt)
                stack.append((nxt, iter(graph[nxt])))
    groups, seen = [], set()
    for start in reversed(order):
        if start in seen:
            continue
        seen.add(start)
        group, todo = [], [start]
        while todo:
            node = todo.pop()
            group.append(node)
            for t in reverse[node]:
                if t not in seen:
                    seen.add(t)
                    todo.append(t)
        if len(group) > 1:
            groups.append(sorted(group))
    return sorted(groups, key=lambda g: (-len(g), g))


# ---------------------------------------------------------------- packages

def _ecosystem(lang: str) -> str:
    return "javascript" if lang == "typescript" else lang


def _packages(deps, imports, sources, extras) -> list[dict]:
    """Declared dependencies plus imported packages that no manifest lists.

    `used_in` counts importing files. It is None for Java and PHP, where imports can't be matched to
    package names reliably.
    """
    usage: dict[tuple[str, str], int] = Counter()
    for p, imp in imports.items():
        for name in imp.external:
            usage[_ecosystem(sources[p][0]), name] += 1
    lowered: Counter = Counter()
    for (eco, name), n in usage.items():
        lowered[eco, name.lower()] += n

    out, seen = [], set()
    for d in deps:
        key = (d["ecosystem"], d["name"].lower())
        if key in seen:
            continue
        seen.add(key)
        known = d["ecosystem"] in ("python", "javascript")
        out.append({**d, "declared": True, "used_in": lowered[d["ecosystem"], import_key(d)] if known else None})
    declared = {(d["ecosystem"], import_key(d)) for d in deps}
    own = {e["name"].lower() for e in extras.values() if e.get("name")}
    for (eco, name), n in usage.items():
        if eco in ("python", "javascript") and (eco, name.lower()) not in declared and name.lower() not in own:
            out.append({"name": name, "version": "", "dev": False, "ecosystem": eco, "manifest": None,
                        "declared": False, "used_in": n})
    return sorted(out, key=lambda d: (d["dev"], -(d["used_in"] or 0), d["name"].lower()))[:300]


def _frameworks(deps, imports) -> list[str]:
    names = {d["name"].lower() for d in deps} | {d["name"].split(":")[0] for d in deps if d["ecosystem"] == "java"}
    names |= {n.lower() for imp in imports.values() for n in imp.external}
    return sorted({label for key, label in FRAMEWORKS.items() if key in names})


# ---------------------------------------------------------------- entry points and routes

def _entry_points(files, sources, extras, resolver) -> list[dict]:
    found: dict[str, str] = {}
    known = set(files)
    for manifest, extra in extras.items():
        base = posixpath.dirname(manifest)
        for target, why in [(extra.get("main"), "main file in package.json")] + [(b, "command in package.json") for b in extra.get("bin", [])]:
            path = posixpath.normpath(posixpath.join(base, target)) if target else ""
            if path in known:
                found.setdefault(path, why)
    for path, (lang, _) in sources.items():
        if is_test_path(path):
            continue
        if lang == "python" and re.search(r"^if\s+__name__\s*==\s*['\"]__main__['\"]", sources[path][1], re.M):
            found.setdefault(path, "runs as a script")
        elif lang == "java" and re.search(r"\bpublic\s+static\s+void\s+main\s*\(", resolver.stripped(path)):
            found.setdefault(path, "has a main method")
        elif posixpath.basename(path) in ENTRY_NAMES:
            found.setdefault(path, "conventional start file")
    entries = [{"path": p, "reason": why, "command": None} for p, why in sorted(found.items())][:30]
    for manifest, extra in sorted(extras.items()):
        for name in ("start", "dev", "serve"):
            if extra.get("scripts", {}).get(name):
                entries.append({"path": manifest, "reason": f"npm script '{name}'", "command": extra["scripts"][name]})
    return entries[:40]


def _routes(sources, resolver) -> list[dict]:
    routes = []
    for path in sorted(sources):
        lang, text = sources[path]
        if is_test_path(path):
            continue
        found = _python_routes(text) if lang == "python" else _brace_routes(path, lang, text, resolver.stripped(path))
        routes += [{"method": m.upper(), "path": r[:200], "file": path, "line": line} for m, r, line in found]
        if len(routes) >= MAX_ROUTES:
            break
    return routes[:MAX_ROUTES]


def _python_routes(text: str) -> list[tuple[str, str, int]]:
    if not re.search(r"\.(route|get|post|put|patch|delete)\(|\bpath\(", text):
        return []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    out = []

    def first_str(call: ast.Call) -> str | None:
        a = call.args[0] if call.args else None
        return a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else None

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in node.decorator_list:
                if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)):
                    continue
                route = first_str(d)
                if route is None or not (route.startswith("/") or route == ""):
                    continue
                if d.func.attr in HTTP_METHODS:
                    out.append((d.func.attr, route or "/", node.lineno))
                elif d.func.attr == "route":
                    kw = next((k.value for k in d.keywords if k.arg == "methods"), None)
                    methods = [e.value for e in getattr(kw, "elts", []) if isinstance(e, ast.Constant) and isinstance(e.value, str)]
                    out += [(m, route, node.lineno) for m in methods or ["get"]]
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "urlpatterns" for t in node.targets):
            for call in ast.walk(node.value):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in ("path", "re_path"):
                    route = first_str(call)
                    if route is not None:
                        out.append(("any", "/" + route.lstrip("/"), call.lineno))
    return sorted(out, key=lambda r: r[2])


def _brace_routes(path: str, lang: str, text: str, code: str) -> list[tuple[str, str, int]]:
    index = LineIndex(text)
    out = []

    def literal(pos: int) -> str:
        end = code.find(code[pos], pos + 1)
        return text[pos + 1:end] if 0 < end <= pos + 300 else ""

    if lang in ("javascript", "typescript"):
        nxt = re.search(r"(?:^|/)app/(?:(.*)/)?route\.\w+$", path)
        if nxt:
            url = "/" + "/".join(p for p in (nxt.group(1) or "").split("/") if p and not p.startswith("("))
            for m in re.finditer(r"\bexport\s+(?:async\s+)?(?:function|const)\s+(GET|POST|PUT|PATCH|DELETE)\b", code):
                out.append((m[1], url, index.line(m.start())))
        for m in re.finditer(r"\b(?:app|router|server|api|fastify|\w{1,40}Router)\.(get|post|put|patch|delete)\s*\(\s*(['\"`])", code):
            route = literal(m.start(2))
            if route.startswith("/"):
                out.append((m[1], route, index.line(m.start())))
    elif lang == "java":
        for m in re.finditer(r"@(Get|Post|Put|Patch|Delete)Mapping\b(?:\s*\(\s*(?:(?:value|path)\s*=\s*)?(\")?)?", code):
            out.append((m[1], (literal(m.start(2)) if m[2] else "") or "/", index.line(m.start())))
    elif lang == "php":
        for m in re.finditer(r"\bRoute::(get|post|put|patch|delete)\s*\(\s*(['\"])", code):
            out.append((m[1], "/" + literal(m.start(2)).lstrip("/"), index.line(m.start())))
    return out
