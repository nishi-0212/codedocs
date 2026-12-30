"""AI refactoring through Groq's OpenAI-compatible chat API (works with a free GROQ_API_KEY).

Same contract as the Claude refactorer: one request per function, a structured
RefactorProposal back, then the same static validation and human review.
Free-tier keys have low tokens-per-minute limits, so prompts are kept smaller,
requests run one at a time, and 429 responses are retried after the advised wait.
"""
from __future__ import annotations

import json
import math
import os
import time

import httpx
from pydantic import BaseModel, ValidationError

from ..config import Settings
from ..models import FunctionInfo, Issue
from .ai_refactor import (AIError, ModelT, RefactorProposal, SNIPPET_SYSTEM_PROMPT, SYSTEM_PROMPT, build_prompt,
                          build_snippet_prompt)

FULL_FILE_LINE_LIMIT = 300
CONTEXT_LINES = 40
MAX_RETRIES = 4
MAX_RETRY_WAIT = 60.0
# A pasted snippet is cleaned while the browser waits, and the web host gives up after 120 s.
INTERACTIVE_BUDGET = 90.0
GENERATE_BUDGET = 240.0  # background work: long enough to wait out a rate limit

_STR = {"type": "string"}
PROPOSAL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["no_change", "refactored_code", "summary", "issue_explanations", "changes",
                 "behavior_change_risk", "risk_notes"],
    "properties": {
        "no_change": {"type": "boolean"},
        "refactored_code": _STR,
        "summary": _STR,
        "issue_explanations": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["issue_id", "explanation", "how_fixed"],
                "properties": {"issue_id": _STR, "explanation": _STR, "how_fixed": _STR},
            },
        },
        "changes": {"type": "array", "items": _STR},
        "behavior_change_risk": {"type": "string", "enum": ["none", "low", "medium", "high"]},
        "risk_notes": {"type": "array", "items": _STR},
    },
}

JSON_INSTRUCTIONS = """

Respond with a single JSON object only (no markdown fences), with exactly these keys:
- "no_change": boolean
- "refactored_code": string, the complete replacement text for the target line range (no line-number prefixes)
- "summary": string
- "issue_explanations": array of {"issue_id": string, "explanation": string, "how_fixed": string}
- "changes": array of strings
- "behavior_change_risk": one of "none", "low", "medium", "high"
- "risk_notes": array of strings"""

STRICT_SCHEMA_PREFIXES = ("openai/gpt-oss",)


class UnreadableAnswer(AIError):
    """The provider answered, but not with what was asked for."""


class GroqRefactorer:
    """Also the base for other OpenAI-compatible providers, see together_refactor.py."""

    provider = "groq"
    label = "Groq"
    key_env = "GROQ_API_KEY"
    model_env = "CLEANUP_GROQ_MODEL"
    url = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/") + "/chat/completions"

    def __init__(self, cfg: Settings, client: httpx.Client | None = None, api_key: str | None = None) -> None:
        self.cfg = cfg
        self.api_key = api_key or os.environ.get(self.key_env, "")
        self.client = client or httpx.Client(timeout=httpx.Timeout(180.0, connect=15.0))
        self._setup(cfg)

    def _setup(self, cfg: Settings) -> None:
        self.model = cfg.groq_model
        self.max_concurrency = 1  # free-tier token-per-minute limits
        self.project_chars = 14_000  # a free key allows few tokens per minute, prompt and answer together
        self.use_schema = self.model.startswith(STRICT_SCHEMA_PREFIXES)

    def _body(self, prompt: str, system: str = SYSTEM_PROMPT, instructions: str = JSON_INSTRUCTIONS,
              schema: dict = PROPOSAL_SCHEMA, name: str = "refactor_proposal") -> dict:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system + instructions},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.1,
            "max_completion_tokens": 8192,
        }
        if self.use_schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": name, "strict": True, "schema": schema}}
        else:
            body["response_format"] = {"type": "json_object"}
        if self.model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "medium"
        return body

    def _post(self, body: dict, budget: float | None = None) -> dict:
        deadline = None if budget is None else time.monotonic() + budget

        def can_wait(seconds: float) -> bool:
            return deadline is None or time.monotonic() + seconds + 10 < deadline

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        for attempt in range(MAX_RETRIES + 1):
            try:
                extra = {} if deadline is None else {"timeout": max(5.0, deadline - time.monotonic())}
                r = self.client.post(self.url, headers=headers, json=body, **extra)
            except httpx.HTTPError as exc:
                raise AIError(f"Could not reach the {self.label} API (network error).") from exc
            if r.status_code == 429 and attempt < MAX_RETRIES:
                wait = _retry_wait(r, attempt)
                if _advised_wait(r) <= MAX_RETRY_WAIT and can_wait(wait):  # a longer wait means a daily limit
                    time.sleep(wait)
                    continue
            if r.status_code == 400 and attempt < 2 and _error_code(r) == "json_validate_failed":
                continue  # the model produced broken JSON; a second try usually works
            if r.status_code == 400 and "reasoning_effort" in body and "reasoning" in _error_message(r):
                body = {k: v for k, v in body.items() if k != "reasoning_effort"}  # not every model has this setting
                continue
            if r.status_code >= 500 and attempt < MAX_RETRIES and can_wait(2 ** attempt):
                time.sleep(2 ** attempt)
                continue
            break
        if r.status_code == 200:
            return r.json()
        detail = _error_message(r)
        if r.status_code == 401:
            raise AIError(f"{self.label} authentication failed - check {self.key_env}.")
        if r.status_code == 402:
            raise AIError(f"The {self.label} account has no credit left.")
        if r.status_code == 404 or "decommissioned" in detail or "does not exist" in detail:
            raise AIError(f"{self.label} model '{self.model}' is not available. Set {self.model_env} to a current model. ({detail})")
        if r.status_code == 429 and _advised_wait(r) > MAX_RETRY_WAIT:
            minutes = math.ceil(_advised_wait(r) / 60)
            raise AIError(f"The daily {self.label} limit is used up. Try again in about {minutes} minutes; finished work is kept.")
        if r.status_code == 429:
            raise AIError(f"{self.label} rate limit reached. Wait a minute and try again; finished work is kept.")
        if r.status_code == 413:
            raise AIError(f"This code is too large for the {self.label} request limit.")
        raise AIError(f"{self.label} API error ({r.status_code}): {detail}")

    def propose(self, path: str, lang: str, text: str, fn: FunctionInfo, issues: list[Issue],
                project_context: str = "") -> RefactorProposal:
        prompt = build_prompt(path, lang, text, fn, issues, FULL_FILE_LINE_LIMIT, CONTEXT_LINES, project_context)
        return self._complete(self._body(prompt))

    def generate(self, system: str, prompt: str, output: type[ModelT]) -> ModelT:
        schema = strict_schema(output)
        body = self._body(prompt, system, "" if self.use_schema else self.schema_instructions(schema), schema, "answer")
        if "reasoning_effort" in body:
            body["reasoning_effort"] = "low"  # long reasoning uses up the answer's token budget
        return self._parse(body, GENERATE_BUDGET, output)

    @staticmethod
    def schema_instructions(schema: dict) -> str:
        return "\n\nRespond with a single JSON object only (no markdown fences) matching this JSON schema:\n" + json.dumps(schema)

    def clean_snippet(self, path: str, lang: str, text: str, issues: list[Issue],
                      budget: float | None = None) -> RefactorProposal:
        body = self._body(build_snippet_prompt(path, lang, text, issues), SNIPPET_SYSTEM_PROMPT)
        if self.provider == "together":
            body["reasoning_effort"] = "low"  # someone is waiting for this answer
        return self._complete(body, budget or INTERACTIVE_BUDGET)

    def _complete(self, body: dict, budget: float | None = None) -> RefactorProposal:
        return self._parse(body, budget, RefactorProposal)

    def _parse(self, body: dict, budget: float | None, output: type[ModelT]) -> ModelT:
        return parse_answer(self._content(body, budget), output)

    def _content(self, body: dict, budget: float | None) -> str:
        data = self._post(body, budget)
        try:
            choice = data["choices"][0]
            content = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise AIError(f"{self.label} returned an unexpected response.") from exc
        if choice.get("finish_reason") == "length":
            raise AIError("The answer was too long and got cut off.")
        return content


def strict_schema(model: type[BaseModel]) -> dict:
    """The model's JSON schema in the form strict mode needs: no references, every key required."""
    root = model.model_json_schema()
    defs = root.pop("$defs", {})

    def clean(node):
        if isinstance(node, list):
            return [clean(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return clean(defs[node["$ref"].rsplit("/", 1)[-1]])
        out = {k: clean(v) for k, v in node.items() if k not in ("title", "properties")}
        if "properties" in node:
            out["properties"] = {k: clean(v) for k, v in node["properties"].items()}
            out.update(additionalProperties=False, required=list(node["properties"]))
        return out

    return clean(root)


def parse_proposal(content: str) -> RefactorProposal:
    return parse_answer(content, RefactorProposal)


def parse_answer(content: str, output: type[ModelT]) -> ModelT:
    raw = content.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1] if "\n" in raw else ""
        raw = raw.rsplit("```", 1)[0]
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise UnreadableAnswer("The model returned an unreadable answer.")
    try:
        answer = output.model_validate(json.loads(raw[start:end + 1]))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise UnreadableAnswer("The model returned an unreadable answer.") from exc
    if isinstance(answer, RefactorProposal) and not answer.no_change and answer.refactored_code.strip() in ("", "...", "…"):
        raise UnreadableAnswer("The model left out the code.")
    return answer


def _advised_wait(r: httpx.Response) -> float:
    try:
        return float(r.headers.get("retry-after", ""))
    except ValueError:
        return 0.0


def _retry_wait(r: httpx.Response, attempt: int) -> float:
    try:
        return min(MAX_RETRY_WAIT, max(1.0, float(r.headers.get("retry-after", ""))))
    except ValueError:
        return min(MAX_RETRY_WAIT, 5.0 * (attempt + 1))


def _error_code(r: httpx.Response) -> str:
    try:
        return str(r.json().get("error", {}).get("code", ""))
    except (ValueError, AttributeError):
        return ""


def _error_message(r: httpx.Response) -> str:
    try:
        return str(r.json().get("error", {}).get("message", "")) or r.text[:300]
    except (ValueError, AttributeError):
        return r.text[:300]
