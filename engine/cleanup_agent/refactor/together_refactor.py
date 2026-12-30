"""AI refactoring through Together's OpenAI-compatible API, with Groq as an optional backup."""
from __future__ import annotations

import logging
import os
import threading
import time

from ..config import Settings
from ..models import FunctionInfo, Issue
from .ai_refactor import SYSTEM_PROMPT, AIError, ModelT, RefactorProposal
from .groq_refactor import JSON_INSTRUCTIONS, PROPOSAL_SCHEMA, GroqRefactorer, UnreadableAnswer

log = logging.getLogger("cleanup_agent")

# The browser is waiting for a pasted snippet, and the web host gives up after 120 s.
SNIPPET_BUDGET = 65.0  # for Together, so that the backup still has time to answer
SNIPPET_TOTAL = 100.0


class TogetherRefactorer(GroqRefactorer):
    provider = "together"
    label = "Together"
    key_env = "TOGETHER_API_KEY"
    model_env = "CLEANUP_TOGETHER_MODEL"
    url = os.environ.get("TOGETHER_BASE_URL", "https://api.together.ai/v1").rstrip("/") + "/chat/completions"

    def _setup(self, cfg: Settings) -> None:
        self.model = cfg.together_model
        self.max_concurrency = cfg.ai_concurrency
        self.project_chars = 150_000
        self.use_schema = False

    def _body(self, prompt: str, system: str = SYSTEM_PROMPT, instructions: str = JSON_INSTRUCTIONS,
              schema: dict = PROPOSAL_SCHEMA, name: str = "refactor_proposal") -> dict:
        return {
            "model": self.model,
            "messages": [
                # The format is only described here. Enforcing it with response_format makes GLM-5.3 skip its
                # reasoning and fill the fields with "..." (seen in December 2026).
                {"role": "system", "content": system + (instructions or self.schema_instructions(schema))},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.1,
            "max_tokens": 24_000,  # the model's reasoning counts towards this
            "reasoning_effort": "medium",
        }

    def _parse(self, body: dict, budget: float | None, output: type[ModelT]) -> ModelT:
        end = None if budget is None else time.monotonic() + budget
        try:
            return super()._parse(body, budget, output)
        except UnreadableAnswer:  # rare without an enforced format; a second try usually works
            left = None if end is None else end - time.monotonic()
            if left is not None and left < 20:
                raise
            return super()._parse(body, left, output)


class FallbackRefactorer:
    """Uses the primary provider and repeats a failed request with the backup."""

    def __init__(self, primary: GroqRefactorer, backup: GroqRefactorer) -> None:
        self.primary = primary
        self.backup = backup
        self.max_concurrency = primary.max_concurrency
        self.project_chars = primary.project_chars
        self.used = primary  # who gave the last answer
        self._backup_lock = threading.Lock()  # a free Groq key can't take parallel requests

    def propose(self, path: str, lang: str, text: str, fn: FunctionInfo, issues: list[Issue],
                project_context: str = "") -> RefactorProposal:
        def ask(client):
            return client.propose(path, lang, text, fn, issues, project_context)
        return self._run(ask, ask)

    def clean_snippet(self, path: str, lang: str, text: str, issues: list[Issue]) -> RefactorProposal:
        end = time.monotonic() + SNIPPET_TOTAL
        return self._run(lambda c: c.clean_snippet(path, lang, text, issues, SNIPPET_BUDGET),
                         lambda c: c.clean_snippet(path, lang, text, issues, max(5.0, end - time.monotonic())))

    def generate(self, system: str, prompt: str, output: type[ModelT]) -> ModelT:
        # No backup here: its prompt has to be much shorter, so with_backup() builds a new one.
        return self.primary.generate(system, prompt, output)

    def _run(self, first, second):
        try:
            result = first(self.primary)
            self.used = self.primary
            return result
        except AIError as exc:
            log.warning("%s failed, trying %s: %s", self.primary.label, self.backup.label, exc)
            problem = exc
        try:
            with self._backup_lock:
                result = second(self.backup)
        except AIError as exc:
            raise AIError(f"{problem} The backup failed too: {exc}") from exc
        self.used = self.backup
        return result
