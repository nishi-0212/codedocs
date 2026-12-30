"""Together provider and its Groq backup (no network)."""
import dataclasses
import json

import httpx
import pytest

from cleanup_agent.refactor import groq_refactor
from cleanup_agent.refactor.ai_refactor import AIError, make_refactorer, with_backup
from cleanup_agent.refactor.groq_refactor import GroqRefactorer
from cleanup_agent.refactor.together_refactor import FallbackRefactorer, TogetherRefactorer
from test_groq import FN, ISSUES, PROPOSAL, TEXT, ok


def client(kind, cfg, handler):
    return kind(cfg, client=httpx.Client(transport=httpx.MockTransport(handler)), api_key="k")


def pair(cfg, together, groq):
    return FallbackRefactorer(client(TogetherRefactorer, cfg, together), client(GroqRefactorer, cfg, groq))


def fail(status, message="nope"):
    return lambda req: httpx.Response(status, json={"error": {"message": message}})


def good(req):
    return ok(json.dumps(PROPOSAL))


def test_request_shape(cfg):
    seen = []

    def handler(req):
        seen.append((str(req.url), json.loads(req.content)))
        return good(req)

    client(TogetherRefactorer, cfg, handler).propose("a.py", "python", TEXT, FN, ISSUES)
    url, body = seen[0]
    assert url == "https://api.together.ai/v1/chat/completions" and body["model"] == cfg.together_model
    assert "max_completion_tokens" not in body
    # described, not enforced: enforcing it makes the model answer "..."
    assert "response_format" not in body and "refactored_code" in body["messages"][0]["content"]


def test_a_placeholder_answer_is_asked_again(cfg):
    calls = []

    def handler(req):
        calls.append(1)
        return good(req) if len(calls) > 1 else ok(json.dumps({**PROPOSAL, "refactored_code": "..."}))

    assert client(TogetherRefactorer, cfg, handler).clean_snippet("a.py", "python", TEXT, []).refactored_code != "..."
    assert len(calls) == 2


def test_reasoning_setting_is_dropped_if_the_model_lacks_it(cfg):
    seen = []

    def handler(req):
        seen.append("reasoning_effort" in json.loads(req.content))
        return good(req) if len(seen) > 1 else fail(400, "reasoning_effort is not supported")(req)

    client(TogetherRefactorer, cfg, handler).propose("a.py", "python", TEXT, FN, ISSUES)
    assert seen == [True, False]


@pytest.mark.parametrize("status", [401, 402, 404, 429, 503])
def test_groq_takes_over(cfg, monkeypatch, status):
    monkeypatch.setattr(groq_refactor.time, "sleep", lambda s: None)
    both = pair(cfg, fail(status), good)
    assert both.propose("a.py", "python", TEXT, FN, ISSUES).summary == "Simplified."
    assert both.used.provider == "groq"
    assert both.clean_snippet("a.py", "python", TEXT, []).summary == "Simplified."


def test_groq_is_not_called_when_together_works(cfg):
    both = pair(cfg, good, lambda req: pytest.fail("should not be called"))
    both.propose("a.py", "python", TEXT, FN, ISSUES)
    assert both.used.provider == "together"


def test_both_failing_names_both_problems(cfg):
    with pytest.raises(AIError, match="Together account has no credit left.*backup failed too: Groq authentication failed"):
        pair(cfg, fail(402), fail(401)).propose("a.py", "python", TEXT, FN, ISSUES)


def test_backup_gets_a_prompt_that_fits_it(cfg):
    sizes = []

    def run(c):
        sizes.append(c.project_chars)
        if c is not both.backup:
            raise AIError("down")
        return "done"

    both = pair(cfg, good, good)
    assert with_backup(both, run) == "done" and sizes == [150_000, 14_000]


def test_selection(cfg, monkeypatch):
    monkeypatch.setenv("TOGETHER_API_KEY", "t")
    monkeypatch.setenv("GROQ_API_KEY", "g")
    assert cfg.ai_provider == "together" and cfg.active_model == cfg.together_model
    assert isinstance(make_refactorer(cfg), FallbackRefactorer)
    assert dataclasses.replace(cfg, ai_provider_pref="groq").ai_provider == "groq"
    monkeypatch.delenv("GROQ_API_KEY")
    assert isinstance(make_refactorer(cfg), TogetherRefactorer)
