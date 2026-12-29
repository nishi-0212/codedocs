"""Extract imports from source files and resolve them to files inside the project.

Nothing is executed or installed. Resolution follows each language's usual rules as far as the
uploaded files allow; whatever cannot be resolved to a project file is reported as a package.
"""
from __future__ import annotations

import ast
import json
import posixpath
import re
import sys
from dataclasses import dataclass

from .cfamily import strip_code

JS_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
NODE_BUILTINS = set("""assert async_hooks buffer child_process cluster console constants crypto dgram diagnostics_channel
dns domain events fs http http2 https inspector module net os path perf_hooks process punycode querystring readline repl
stream string_decoder sys timers tls trace_events tty url util v8 vm wasi worker_threads zlib""".split())


@dataclass(frozen=True)
class Import:
    """One import statement. `lazy` imports don't run at load time, so they can't cause an import cycle."""
    name: str
    lazy: bool = False


@dataclass
class FileImports:
    internal: dict[str, bool]  # project file -> True if only imported lazily / for types
    external: set[str]  # package names (Python/JS), namespaces (Java/PHP)
    missing: set[str]  # relative imports whose target is not in the upload


class ImportResolver:
    def __init__(self, files: list[str], sources: dict[str, tuple[str, str]], ts_configs: dict[str, str]) -> None:
        self.files = set(files)
        self.sources = sources
        self.dirs = {""}  # every folder that holds Python files, directly or deeper
        for f in files:
            d = posixpath.dirname(f) if f.endswith(".py") else ""
            while d and d not in self.dirs:
                self.dirs.add(d)
                d = posixpath.dirname(d)
        self.py_roots = [d for d in sorted(self.dirs) if posixpath.basename(d) in ("src", "lib")]
        self.aliases = _ts_aliases(ts_configs)
        self.java_classes: dict[str, str] = {}
        self.php_classes: dict[str, str] = {}
        self.java_packages: dict[str, dict[str, str]] = {}
        self._stripped: dict[str, str] = {}
        for path, (lang, text) in sources.items():
            if lang not in ("java", "php"):
                continue
            stem = posixpath.basename(path).rsplit(".", 1)[0]
            code = self.stripped(path)
            if lang == "java":
                m = re.search(r"^\s*package\s+([\w.]+)\s*;", code, re.M)
                pkg = m.group(1) if m else ""
                self.java_classes[f"{pkg}.{stem}" if pkg else stem] = path
                self.java_packages.setdefault(pkg, {})[stem] = path
            else:
                m = re.search(r"^\s*(?:<\?php\s+)?namespace\s+([\w\\]+)", code, re.M)
                self.php_classes[f"{m.group(1)}\\{stem}" if m else stem] = path

    def stripped(self, path: str) -> str:
        """Code with comments and string contents blanked out; offsets match the original text."""
        if path not in self._stripped:
            lang, text = self.sources[path]
            self._stripped[path] = strip_code(text, lang)
        return self._stripped[path]

    def resolve(self, path: str) -> FileImports:
        lang, text = self.sources[path]
        out = FileImports({}, set(), set())
        if lang == "python":
            self._python(path, text, out)
        elif lang in ("javascript", "typescript"):
            self._javascript(path, text, out)
        elif lang == "java":
            self._java(path, out)
        elif lang == "php":
            self._php(path, text, out)
        out.internal.pop(path, None)
        return out

    @staticmethod
    def _link(out: FileImports, target: str, lazy: bool) -> None:
        out.internal[target] = out.internal.get(target, True) and lazy

    # ------------------------------------------------------------ Python
    def _python(self, path: str, text: str, out: FileImports) -> None:
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return
        here = posixpath.dirname(path)
        for node, lazy in _python_imports(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self._python_module(here, alias.name, [], lazy, out)
            elif node.level:
                base = here
                for _ in range(node.level - 1):
                    base = posixpath.dirname(base)
                rel = posixpath.join(base, *(node.module or "").split(".")) if node.module else base
                hits = self._python_targets(rel, [a.name for a in node.names])
                for h in hits:
                    self._link(out, h, lazy)
                if not hits and rel not in self.dirs:
                    out.missing.add("." * node.level + (node.module or ""))
            else:
                self._python_module(here, node.module or "", [a.name for a in node.names], lazy, out)

    def _python_module(self, here: str, module: str, names: list[str], lazy: bool, out: FileImports) -> None:
        top = module.split(".")[0]
        if not top or top in sys.stdlib_module_names:
            return
        roots, d = [here], here
        while d:
            d = posixpath.dirname(d)
            roots.append(d)
        for root in roots + self.py_roots:
            hits = self._python_targets(posixpath.join(root, *module.split(".")), names)
            if hits:
                for h in hits:
                    self._link(out, h, lazy)
                return
            if posixpath.join(root, top) in self.dirs:
                return  # a project folder, but the exact module is not in the upload
        out.external.add(top)

    def _python_targets(self, base: str, names: list[str]) -> list[str]:
        submodules = [f"{base}/{n}.py".lstrip("/") for n in names]
        hits = [s for s in submodules if s in self.files]
        if len(hits) == len(names) and names:
            return hits
        for own in (f"{base}.py", f"{base}/__init__.py".lstrip("/")):
            if own in self.files:
                return hits + [own]
        return hits

    # ------------------------------------------------------------ JavaScript / TypeScript
    def _javascript(self, path: str, text: str, out: FileImports) -> None:
        for imp in _js_imports(self.stripped(path), text):
            name = imp.name.split("?")[0]
            if not name or name.startswith(("http:", "https:", "data:", "node:")):
                continue
            if name.startswith("."):
                target = self._js_file(posixpath.normpath(posixpath.join(posixpath.dirname(path), name)))
                if target:
                    self._link(out, target, imp.lazy)
                else:
                    out.missing.add(name)
                continue
            aliased = self._js_alias(path, name)
            if aliased:
                self._link(out, aliased, imp.lazy)
                continue
            if name.startswith(("@/", "~/", "#", "/")):
                continue  # an alias we cannot resolve, never a package
            parts = name.split("/")
            package = "/".join(parts[:2]) if name.startswith("@") else parts[0]
            if package not in NODE_BUILTINS:
                out.external.add(package)

    def _js_alias(self, path: str, name: str) -> str | None:
        for scope, prefix, suffix, target in self.aliases:
            if scope and not path.startswith(scope + "/"):
                continue
            if name.startswith(prefix) and name.endswith(suffix) and len(name) >= len(prefix) + len(suffix):
                star = name[len(prefix):len(name) - len(suffix)]
                hit = self._js_file(posixpath.normpath(posixpath.join(scope, target.replace("*", star, 1))))
                if hit:
                    return hit
        return None

    def _js_file(self, base: str) -> str | None:
        if base.startswith(".."):
            return None
        base = "" if base == "." else base
        candidates = [base] + [base + e for e in JS_EXTS] + [posixpath.join(base, "index" + e) for e in JS_EXTS]
        stem, ext = posixpath.splitext(base)
        if ext in (".js", ".jsx", ".mjs", ".cjs"):  # TypeScript sources are imported by their compiled name
            candidates += [stem + e for e in JS_EXTS]
        return next((c for c in candidates if c in self.files), None)

    # ------------------------------------------------------------ Java
    def _java(self, path: str, out: FileImports) -> None:
        code = self.stripped(path)
        for m in re.finditer(r"^[ \t]*import[ \t]+(static[ \t]+)?([\w.]+)(\.\*)?[ \t]*;", code, re.M):
            name = m.group(2)
            owner = name.rsplit(".", 1)[0]
            hit = self.java_classes.get(name) or (self.java_classes.get(owner) if m.group(1) else None)
            if hit:
                self._link(out, hit, True)  # Java has no load-time import cycles
            elif name in self.java_packages:
                for target in self._mentioned(code, self.java_packages[name]):
                    self._link(out, target, True)
            elif not name.startswith(("java.", "javax.", "jdk.")):
                out.external.add(".".join(name.split(".")[:3 if name.startswith(("org.", "com.", "io.", "net.")) else 2]))
        # classes of the same package need no import statement
        m = re.search(r"^\s*package\s+([\w.]+)\s*;", code, re.M)
        for target in self._mentioned(code, self.java_packages.get(m.group(1) if m else "", {})):
            self._link(out, target, True)

    @staticmethod
    def _mentioned(code: str, classes: dict[str, str]) -> list[str]:
        if not classes:
            return []
        words = set(re.findall(r"\b[A-Z]\w*", code))
        return [p for name, p in classes.items() if name in words]

    # ------------------------------------------------------------ PHP
    def _php(self, path: str, text: str, out: FileImports) -> None:
        code = self.stripped(path)
        for m in re.finditer(r"^[ \t]*use[ \t]+(?:function[ \t]+|const[ \t]+)?\\?([\w\\]+)", code, re.M):
            name = m.group(1)
            hit = self.php_classes.get(name)
            if hit:
                self._link(out, hit, True)
            elif "\\" in name:
                out.external.add(name.split("\\")[0])
        for m in re.finditer(r"\b(?:require|include)(?:_once)?\b([^;\n]{0,300});", code):
            quoted = re.findall(r"['\"]([^'\"]+)['\"]", text[m.start(1):m.end(1)])
            if len(quoted) != 1 or "$" in m.group(1):
                continue  # built dynamically
            rel = quoted[0].lstrip("/")
            options = [posixpath.normpath(posixpath.join(posixpath.dirname(path), rel)), posixpath.normpath(rel)]
            hit = next((o for o in options if o in self.files), None)
            if hit:
                self._link(out, hit, False)
            else:
                out.missing.add(quoted[0])


def _python_imports(tree: ast.Module):
    """Yield (node, lazy). Imports in functions or under TYPE_CHECKING don't run at load time."""
    stack: list[tuple[ast.AST, bool]] = [(tree, False)]
    while stack:
        node, lazy = stack.pop()
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            yield node, lazy
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            lazy = True
        if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.dump(node.test):
            stack.extend((c, True) for c in node.body)
            stack.extend((c, lazy) for c in node.orelse)
            continue
        if isinstance(node, ast.expr):
            continue
        stack.extend((c, lazy) for c in ast.iter_child_nodes(node))


def _js_imports(code: str, text: str) -> list[Import]:
    found = []
    pattern = r"\bfrom\s*(['\"])|\bimport\s*(['\"])|\bimport\s*\(\s*(['\"])|\brequire\s*\(\s*(['\"])"
    for m in re.finditer(pattern, code):
        quote = m.group(m.lastindex)
        end = code.find(quote, m.end())
        if end < 0 or end - m.end() > 300 or "\n" in code[m.end():end]:
            continue
        lazy = m.lastindex == 3
        if m.lastindex == 1:
            window = code[max(0, m.start() - 2000):m.start()]
            start = max(window.rfind("import"), window.rfind("export"))
            if start < 0:
                continue
            lazy = re.match(r"(?:import|export)\s+type\b(?!\s*,)", window[start:]) is not None
        found.append(Import(text[m.end():end], lazy))
    return found


def loads_relaxed(text: str):
    """JSON with comments and trailing commas (tsconfig.json). Returns None if unreadable."""
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        pass
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        elif c == "," and re.match(r"\s*[}\]]", text[i + 1:i + 200]):
            i += 1
        else:
            out.append(c)
            i += 1
    try:
        return json.loads("".join(out))
    except (ValueError, RecursionError):
        return None


def _ts_aliases(configs: dict[str, str]) -> list[tuple[str, str, str, str]]:
    """(folder of the config, text before *, text after *, target) for every tsconfig path alias."""
    aliases = []
    for path, text in configs.items():
        data = loads_relaxed(text)
        options = data.get("compilerOptions") if isinstance(data, dict) else None
        if not isinstance(options, dict):
            continue
        base = options.get("baseUrl") if isinstance(options.get("baseUrl"), str) else "."
        paths = options.get("paths") if isinstance(options.get("paths"), dict) else {}
        for pattern, targets in paths.items():
            prefix, _, suffix = pattern.partition("*")
            for t in targets if isinstance(targets, list) else []:
                if isinstance(t, str) and prefix:
                    aliases.append((posixpath.dirname(path), prefix, suffix, posixpath.join(base, t)))
    return aliases
