"""Check that a refactoring keeps the literal values and the error behavior of the original code.

Discount codes, tax rates, limits and messages usually appear as literals. If one is gone from the
new version, business logic may have been lost. This is static, so it also works without tests.
"""
from __future__ import annotations

import ast
import re
import textwrap

from ..analysis.cfamily import strip_code
from .errors import error_changes

IGNORED_NUMBERS = {0.0, 1.0}
MAX_LISTED = 6
_NUMBER = re.compile(r"(?<![\w.$])(?:0[xX][\da-fA-F_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?|\.\d+)")
_IMPORT = re.compile(r"\b(?:from|import|require\s*\()\s*$")
_PLACEHOLDER = re.compile(r"%[-+ #0-9.]*[a-zA-Z]|\$?\{[^{}]*\}|\$\w+")


def _python_values(code: str) -> tuple[set[float], list[str]] | None:
    try:
        tree = ast.parse(textwrap.dedent(code))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
    numbers, strings = set(), []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Constant) or id(n) in docs:
            continue
        if isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            try:
                numbers.add(float(n.value))
            except OverflowError:
                pass
        elif isinstance(n.value, str):
            strings.append(n.value)
    return numbers, strings


def _brace_values(code: str, lang: str) -> tuple[set[float], list[str]]:
    stripped = strip_code(code, lang)
    strings, i = [], 0
    while i < len(stripped):
        q = stripped[i]
        if q in "'\"" or (q == "`" and lang in ("javascript", "typescript")):
            end = stripped.find(q, i + 1)
            if end < 0:
                break
            if not _IMPORT.search(stripped[max(0, i - 40):i]):  # module names are not business values
                strings.append(code[i + 1:end])
            i = end
        i += 1
    numbers = set()
    for m in _NUMBER.finditer(stripped):
        raw = m.group().replace("_", "")
        numbers.add(float(int(raw, 16)) if raw[:2].lower() == "0x" else float(raw))
    return numbers, strings


def missing_values(lang: str, before: str, after: str) -> list[str]:
    """Literals of `before` that no longer appear in `after`, as readable text."""
    old = _python_values(before) if lang == "python" else _brace_values(before, lang)
    new = _python_values(after) if lang == "python" else _brace_values(after, lang)
    if old is None or new is None:
        return []
    gone = [f"{n:g}" for n in sorted(old[0] - new[0] - IGNORED_NUMBERS)]
    kept = "\n".join(new[1]) + "\n"
    for text in dict.fromkeys(old[1]):
        # 'Total %s' may become f'Total {x}', so compare the fixed parts around placeholders
        parts = [p.strip() for p in _PLACEHOLDER.split(text)]
        if any(re.search(r"\w", p) and p not in kept for p in parts):
            gone.append(f"'{text if len(text) <= 40 else text[:37] + '...'}'")
    return gone


def softened_lookups(before: str, after: str) -> list[str]:
    """Python keys that were required (x["k"]) and are now optional (x.get("k")): a missing key no longer fails."""
    def keys(code: str) -> tuple[set[str], set[str]]:
        required, optional = set(), set()
        for n in ast.walk(ast.parse(textwrap.dedent(code))):
            if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load):
                key, found = n.slice, required
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args:
                key, found = n.args[0], optional
            else:
                continue
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                found.add(key.value)
        return required, optional

    try:
        (old_required, old_optional), (_, new_optional) = keys(before), keys(after)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    return sorted((old_required & new_optional) - old_optional)


def check_values(validation: dict, lang: str, before: str, after: str) -> None:
    """Add the results to a validation record. Lost values and changes in error behavior make it at least
    medium risk, whatever the AI says about it."""
    if not validation["syntax_ok"]:
        return
    gone = missing_values(lang, before, after)
    listed = ", ".join(gone[:MAX_LISTED]) + (f" and {len(gone) - MAX_LISTED} more" if len(gone) > MAX_LISTED else "")
    validation["checks"].append({"name": "Values preserved", "ok": not gone,
                                 "detail": f"no longer in the code: {listed}" if gone else "all numbers and texts still present"})
    soft = softened_lookups(before, after) if lang == "python" else []
    if lang == "python":
        validation["checks"].append({"name": "Missing keys still fail", "ok": not soft,
                                     "detail": f"now optional: {', '.join(soft)}" if soft else "no required key became optional"})
    if soft:
        validation["warnings"].append(f"A missing {' or '.join(repr(k) for k in soft)} used to raise an error and is now accepted silently.")
    if gone:
        validation["warnings"].append(f"Values from the original no longer appear: {listed}. Check that no rule was lost.")
    changes = error_changes(lang, before, after)
    validation["checks"].append({"name": "Same error behavior", "ok": not changes,
                                 "detail": " ".join(changes) or "the same errors are caught and raised"})
    validation["warnings"] += changes
    if gone or soft or changes:
        if validation["risk"] in ("safe", "low"):
            validation["risk"] = "medium"
