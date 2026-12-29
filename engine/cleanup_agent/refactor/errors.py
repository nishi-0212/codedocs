"""Compare how two versions of some code deal with errors, without running them.

Compared are: which errors are caught and what happens then, which errors are raised, and which calls are protected
by a handler. Handlers that only pass the same error on (for example after logging it) change nothing for the caller
and are ignored. Sets are compared, not counts, so moving code into a helper is not reported.
"""
from __future__ import annotations

import ast
import re
import textwrap
from dataclasses import dataclass, field

from ..analysis.cfamily import match_bracket, strip_code
from ..analysis.generic_analyzer import _find_functions

ANY = "any error"
SAME = "passes the error on"
GOES_ON = "continues"
_ALIASES = {"Exception": ANY, "BaseException": ANY, "Throwable": ANY, "IOError": "OSError", "EnvironmentError": "OSError"}
# moving these in or out of a try block doesn't matter
_HARMLESS = {"append", "len", "print", "range", "str", "push", "log", "println", "add", "count", "isinstance"}
_EMPTY = {"", "None", "null", "undefined"}


@dataclass
class ErrorProfile:
    handlers: set[tuple[str, str]] = field(default_factory=set)  # (caught type, what happens)
    raised: set[str] = field(default_factory=set)
    calls: set[tuple[str, str, bool]] = field(default_factory=set)  # (in function, called name, protected)

    def add_handler(self, types: list[str], outcomes: set[str]) -> bool:
        """False if the handler only passes on what it caught."""
        kept = [t for t in types if not outcomes <= {SAME, f"raises {t}"}]
        self.handlers |= {(t, " or ".join(sorted(outcomes))) for t in kept}
        return bool(kept)

    def protected_calls(self) -> tuple[set[str], set[str]]:
        """Names called only with protection, and names called (also) without. A helper that is only called with
        protection is protected as a whole."""
        defined = {f for f, _, _ in self.calls if f}
        safe: set[str] = set()
        while True:
            open_calls = {name for f, name, ok in self.calls if not ok and f not in safe}
            more = {name for _, name, _ in self.calls if name in defined and name not in open_calls}
            if more <= safe:
                return {name for _, name, _ in self.calls} - open_calls, open_calls
            safe |= more


def _name(text: str) -> str:
    short = text.strip().rsplit("\\", 1)[-1]
    return _ALIASES.get(short, short)


# ---------------------------------------------------------------- Python

class _PythonErrors(ast.NodeVisitor):
    def __init__(self) -> None:
        self.p = ErrorProfile()
        self.function, self.protected = "", False

    def _inside(self, nodes, protected: bool) -> None:
        before, self.protected = self.protected, self.protected or protected
        for n in nodes:
            self.visit(n)
        self.protected = before

    def visit_FunctionDef(self, node) -> None:
        saved = self.function, self.protected
        self.function, self.protected = node.name, False
        self.generic_visit(node)
        self.function, self.protected = saved

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Try(self, node) -> None:
        kept = False
        for h in node.handlers:
            kept |= self.p.add_handler(_caught(h.type), _handler_outcomes(h))
            for n in h.body:
                self._visit_handler(n)
        self._inside(node.body, kept)
        self._inside([*node.orelse, *node.finalbody], False)

    visit_TryStar = visit_Try

    def _visit_handler(self, node) -> None:
        raised = set(self.p.raised)
        self.visit(node)
        self.p.raised = raised  # already part of the handler's outcome

    def visit_With(self, node) -> None:
        caught = [t for i in node.items if isinstance(i.context_expr, ast.Call) and ast.unparse(i.context_expr.func).endswith("suppress")
                  for a in i.context_expr.args for t in _caught(a)]
        if caught:
            self.p.add_handler(caught, {GOES_ON})
            self._inside(node.body, True)
        else:
            self.generic_visit(node)

    def visit_Raise(self, node) -> None:
        self.p.raised.add(_raised(node, None))
        self.generic_visit(node)

    def visit_Assert(self, node) -> None:
        self.p.raised.add("AssertionError")
        self.generic_visit(node)

    def visit_Call(self, node) -> None:
        f = node.func
        name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
        if name:
            self.p.calls.add((self.function, name, self.protected))
        self.generic_visit(node)


def _caught(node: ast.expr | None) -> list[str]:
    if node is None:
        return [ANY]
    return [_name(ast.unparse(n)) for n in (node.elts if isinstance(node, ast.Tuple) else [node])]


def _raised(node: ast.Raise, caught_as: str | None) -> str:
    e = node.exc
    if e is None or (isinstance(e, ast.Name) and e.id == caught_as):
        return SAME
    if isinstance(e, ast.Call):
        e = e.func
    text = ast.unparse(e)
    return _name(text) if text.rsplit(".", 1)[-1][:1].isupper() else "an error"


def _handler_outcomes(h: ast.ExceptHandler) -> set[str]:
    out: set[str] = set()
    for n in (x for stmt in h.body for x in ast.walk(stmt)):
        if isinstance(n, ast.Raise):
            what = _raised(n, h.name)
            out.add(what if what == SAME else f"raises {what}")
        elif isinstance(n, ast.Return):
            text = ast.unparse(n.value) if n.value else ""
            literal = n.value is None or not any(isinstance(x, (ast.Name, ast.Call)) for x in ast.walk(n.value))
            out.add("returns nothing" if text in _EMPTY else f"returns {text}" if literal else "returns a value")
        elif isinstance(n, ast.Call) and ast.unparse(n.func) in ("sys.exit", "exit", "quit", "os._exit"):
            out.add("ends the program")
    if not isinstance(h.body[-1], (ast.Raise, ast.Return)) and "ends the program" not in out:
        out.add(GOES_ON)
    return out


def _python_errors(code: str) -> ErrorProfile | None:
    for text in (textwrap.dedent(code), "if 1:\n" + code):  # a method is indented
        try:
            visitor = _PythonErrors()
            visitor.visit(ast.parse(text))
            return visitor.p
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue
    return None


# ---------------------------------------------------------------- JavaScript, TypeScript, Java, PHP

_TRY = re.compile(r"\btry\b\s*(?=[({])")
_CATCH = re.compile(r"\s*catch\b\s*")
_PROMISE_CATCH = re.compile(r"\.\s*catch\s*(?=\()")
_THROW = re.compile(r"\bthrow\b\s*(new\s+)?([\w$.\\]+)")
_THROWS = re.compile(r"\)\s*throws\s+([\w.,\s]+)")
_RETURN = re.compile(r"\breturn\b([^;}\n]*)")
_EXIT = re.compile(r"\b(?:process\.exit|System\.exit|exit|die)\s*\(")
_CALL = re.compile(r"([\w$]+)\s*\(")
_LITERAL = re.compile(r"(?:null|undefined|true|false|-?[\d.]+|\[\s*\]|\{\s*\}|'[^']*'|\"[^\"]*\"|new\s+\w+(?:<>)?\(\s*\))")
_KEYWORDS = {"if", "for", "foreach", "while", "switch", "catch", "return", "function", "throw", "new", "typeof", "await", "array", "isset", "empty"}


def _value(text: str) -> str:
    text = text.strip().rstrip(";").strip()
    return "returns nothing" if text in _EMPTY else f"returns {' '.join(text.split())}" if _LITERAL.fullmatch(text) else "returns a value"


def _brace_outcomes(code: str, stripped: str, start: int, end: int, variable: str) -> set[str]:
    body = stripped[start:end]
    out = set()
    for m in _THROW.finditer(body):
        out.add(SAME if not m.group(1) and m.group(2) == variable else f"raises {_name(m.group(2))}" if m.group(1) else "raises an error")
    for m in _RETURN.finditer(body):
        out.add(_value(code[start + m.start(1):start + m.end(1)]))
    if _EXIT.search(body):
        out.add("ends the program")
    elif not re.match(r"(throw|return)\b", ([s for s in re.split(r"[;\n]", body) if s.strip()] or [""])[-1].strip()):
        out.add(GOES_ON)
    return out


def _brace_errors(code: str, lang: str) -> ErrorProfile:
    s = strip_code(code, lang)
    p = ErrorProfile()
    js = lang in ("javascript", "typescript")
    protected: list[tuple[int, int]] = []
    handlers: list[tuple[int, int]] = []
    for m in _TRY.finditer(s):
        start = at = m.end()
        if s[at] == "(":  # Java: try (resources)
            close = match_bracket(s, at)
            at = s.find("{", close) if close >= 0 else -1
        end = match_bracket(s, at) if at >= 0 else -1
        if end < 0:
            continue
        kept, body_end = False, end
        while c := _CATCH.match(s, end + 1):
            at, params = c.end(), ""
            if at < len(s) and s[at] == "(":
                close = match_bracket(s, at)
                if close < 0:
                    break
                params = s[at + 1:close]
                at = s.find("{", close)
            end_handler = match_bracket(s, at) if 0 <= at < len(s) and s[at] == "{" else -1
            if end_handler < 0:
                break
            words = re.sub(r"\bfinal\b", "", params).split(":")[0].split()
            types = [ANY] if js else [_name(t.split()[0]) for t in re.sub(r"\bfinal\b", "", params).split("|") if t.split()]
            kept |= p.add_handler(types or [ANY], _brace_outcomes(code, s, at + 1, end_handler, words[-1] if words else ""))
            handlers.append((at, end_handler))
            end = end_handler
        if kept:
            protected.append((start, body_end))
    if js:
        for m in _PROMISE_CATCH.finditer(s):
            close = match_bracket(s, m.end())
            if close < 0:
                continue
            arrow = s.find("=>", m.end(), close)
            brace = s.find("{", m.end(), close)
            variable = (re.findall(r"[\w$]+", s[m.end():arrow if arrow > 0 else close]) or [""])[0]
            if arrow > 0 and not s[arrow + 2:close].lstrip().startswith("{"):
                outcomes = {_value(code[arrow + 2:close].strip().removeprefix("(").removesuffix(")") if s[arrow + 2:close].strip().startswith("(") else code[arrow + 2:close])}
            elif brace > 0:
                outcomes = _brace_outcomes(code, s, brace + 1, match_bracket(s, brace), variable)
            else:
                outcomes = {"calls a handler"}
            p.add_handler([ANY], outcomes)
            handlers.append((m.end(), close))

    def within(pos: int, ranges: list[tuple[int, int]]) -> bool:
        return any(a <= pos <= b for a, b in ranges)

    for m in _THROW.finditer(s):
        if not within(m.start(), handlers):
            p.raised.add(_name(m.group(2)) if m.group(1) else "an error")
    if lang == "java":
        p.raised |= {f"{_name(t)} (declared)" for m in _THROWS.finditer(s) for t in m.group(1).split(",") if t.strip()}
    functions = _find_functions(s, lang)
    for m in _CALL.finditer(s):
        if m.group(1) in _KEYWORDS or any(f[1] <= m.start() < f[2] for f in functions):
            continue
        inside = [f for f in functions if f[2] < m.start() < f[3]]
        # a try around the definition of a function does not protect the calls in it
        opened = max((f[2] for f in inside), default=-1)
        p.calls.add((max(inside, key=lambda f: f[2])[0] if inside else "", m.group(1),
                     any(max(opened, -1) < a and a <= m.start() <= b for a, b in protected)))
    return p


# ---------------------------------------------------------------- comparison

def error_changes(lang: str, before: str, after: str) -> list[str]:
    """Differences in error behavior as readable sentences; empty if there are none."""
    old = _python_errors(before) if lang == "python" else _brace_errors(before, lang)
    new = _python_errors(after) if lang == "python" else _brace_errors(after, lang)
    if old is None or new is None:
        return ["The error handling could not be compared."]

    def describe(handlers: set[tuple[str, str]]) -> str:
        return "; ".join(f"{t} is caught and the code {what}" for t, what in sorted(handlers)[:4])

    out = []
    if old.handlers != new.handlers:
        gone, added = old.handlers - new.handlers, new.handlers - old.handlers
        if gone and added:
            out.append(f"Errors are handled differently. Before: {describe(gone)}. Now: {describe(added)}.")
        elif gone:
            out.append(f"Errors that were handled here now reach the caller. Before: {describe(gone)}.")
        else:
            out.append(f"Errors that reached the caller may now be handled here: {describe(added)}.")
    if gone := sorted(old.raised - new.raised):
        out.append(f"No longer raises: {', '.join(gone)}.")
    if added := sorted(new.raised - old.raised):
        out.append(f"Now raises: {', '.join(added)}.")
    if old.handlers and new.handlers:
        (old_safe, old_open), (new_safe, new_open) = old.protected_calls(), new.protected_calls()
        if names := sorted((old_safe & new_open) - _HARMLESS):
            out.append(f"Errors in these calls are no longer caught: {', '.join(names[:6])}.")
        if names := sorted((old_open & new_safe) - _HARMLESS):
            out.append(f"Errors in these calls are now caught: {', '.join(names[:6])}.")
    return out
