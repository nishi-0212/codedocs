"""Access control, rate limits and the endpoints that link cleanup to documentation."""
import dataclasses
import io
import time
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from cleanup_agent.app import create_app
from cleanup_agent.refactor import groq_refactor
from cleanup_agent.refactor.ai_refactor import AIError
from cleanup_agent.refactor.groq_refactor import GroqRefactorer
from cleanup_agent.security import RateLimiter, sign_ticket, verify_ticket
from conftest import make_zip, sample_zip

TOKEN = "s3cret"
SITE = "https://site.example"
AUTH = {"x-engine-token": TOKEN}


@pytest.fixture
def locked(cfg):
    return dataclasses.replace(cfg, engine_token=TOKEN, allowed_origins=(SITE,))


def up(client, data=None, name="shop.zip", headers=None):
    return client.post("/api/upload", files={"files": (name, data or sample_zip())}, headers=headers or {})


def test_token_required(locked):
    c = TestClient(create_app(locked))
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/config").status_code == 401
    assert c.get("/api/config", headers={"x-engine-token": "nope"}).status_code == 401
    assert c.get("/api/config", headers=AUTH).status_code == 200
    assert c.get("/docs", headers=AUTH).status_code == 404


def test_upload_ticket(locked):
    c = TestClient(create_app(locked))
    soon = int(time.time()) + 60
    assert up(c).status_code == 401
    good = sign_ticket(TOKEN, soon, "abc")
    r = up(c, headers={"x-upload-ticket": good, "origin": SITE})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == SITE
    bad = up(c, headers={"x-upload-ticket": sign_ticket("other", soon, "abc"), "origin": SITE})
    assert bad.status_code == 401 and bad.headers["access-control-allow-origin"] == SITE
    # a ticket only opens the upload endpoint
    assert c.get("/api/config", headers={"x-upload-ticket": good}).status_code == 401


def test_ticket_tampering_and_expiry():
    t = sign_ticket(TOKEN, 1000, "abc")
    assert verify_ticket(TOKEN, t, now=999) == "abc"
    assert verify_ticket(TOKEN, t, now=1001) is None
    assert verify_ticket(TOKEN, t.replace("1000", "9999"), now=999) is None
    assert verify_ticket(TOKEN, t.replace("abc", "xyz"), now=999) is None
    for junk in ("", "a.b.c", "1000.abc", "²³.abc.x", "1000.abc.é"):
        assert verify_ticket(TOKEN, junk, now=1) is None


def test_ticket_matches_web_app_format():
    # Same vector as src/lib/engine.test.ts: both sides must sign identically.
    assert sign_ticket("secret", 1700000000, "0123abcd") == (
        "1700000000.0123abcd.4cb51b41b198b9fc32f76a3d3b826ddacb9ea0fec3ff04b99974e5f7a64108b2")


def test_cors_preflight(locked):
    c = TestClient(create_app(locked))
    ask = {"access-control-request-method": "POST", "access-control-request-headers": "x-upload-ticket"}
    assert c.options("/api/upload", headers={"origin": SITE, **ask}).status_code == 200
    assert c.options("/api/upload", headers={"origin": "https://evil.example", **ask}).status_code == 400


def test_rate_limit_is_per_client(locked, monkeypatch):
    for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    c = TestClient(create_app(dataclasses.replace(locked, ai_requests_per_minute=2)))
    body = {"code": "import os\nx = 1\n", "filename": "a.py"}
    codes = [c.post("/api/quick-clean", json=body, headers={**AUTH, "x-client-id": "a"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert c.post("/api/quick-clean", json=body, headers={**AUTH, "x-client-id": "b"}).status_code == 200


def test_rate_limiter_refills(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("cleanup_agent.security.time.monotonic", lambda: now[0])
    rl = RateLimiter(60)
    assert [rl.check("k") for _ in range(61)][-1] == 1
    now[0] += 1
    assert rl.check("k") == 0


def test_json_body_size_is_capped(cfg):
    c = TestClient(create_app(cfg))
    assert c.post("/api/quick-clean", json={"code": "x" * 1_100_000, "filename": "a.py"}).status_code == 413


def test_sources_include_accepted_changes(cfg):
    c = TestClient(create_app(cfg))
    sid = up(c, make_zip({"a.py": "import os\nimport json\nprint(json)\n", "tests/test_a.py": "y = 2\n"})).json()["session_id"]
    sug = c.get(f"/api/sessions/{sid}").json()["suggestions"][0]
    before = c.get(f"/api/sessions/{sid}/sources").json()
    assert [f["path"] for f in before["files"]] == ["a.py", "tests/test_a.py"] and not before["omitted"]
    assert "import os" in before["files"][0]["text"]
    c.post(f"/api/sessions/{sid}/suggestions/{sug['id']}", json={"status": "accepted"})
    assert "import os" not in c.get(f"/api/sessions/{sid}/sources").json()["files"][0]["text"]


def test_sources_report_what_did_not_fit(cfg):
    c = TestClient(create_app(cfg))
    sid = up(c, make_zip({"a.py": "x = 1\n" * 300, "b.py": "y = 1\n"})).json()["session_id"]
    d = c.get(f"/api/sessions/{sid}/sources?max_chars=1000").json()
    assert [f["path"] for f in d["files"]] == ["b.py"] and d["omitted"] == ["a.py"]


def test_delete_project(cfg):
    app = create_app(cfg)
    c = TestClient(app)
    sid = up(c).json()["session_id"]
    app.state.store.get(sid).ai_job = {"status": "running"}
    assert c.delete(f"/api/sessions/{sid}").status_code == 409
    app.state.store.get(sid).ai_job = {"status": "done"}
    assert c.delete(f"/api/sessions/{sid}").status_code == 204
    assert c.get(f"/api/sessions/{sid}").status_code == 404
    assert not (cfg.data_dir / "sessions" / sid).exists()


def test_non_ascii_project_name_downloads(cfg):
    c = TestClient(create_app(cfg))
    sid = up(c, name="проект.zip").json()["session_id"]
    for kind in ("zip", "patch", "report"):
        r = c.get(f"/api/sessions/{sid}/download/{kind}")
        assert r.status_code == 200 and "filename*=" in r.headers["content-disposition"].lower()
    assert zipfile.ZipFile(io.BytesIO(c.get(f"/api/sessions/{sid}/download/zip").content)).testzip() is None
    assert not list((cfg.data_dir / "sessions" / sid).glob("cleaned*.zip"))  # temp file removed


def test_snippet_gives_up_before_the_web_host_does(cfg, monkeypatch):
    """A long Groq wait must become a clear error, not a gateway timeout."""
    slept = []
    monkeypatch.setattr(groq_refactor.time, "sleep", slept.append)
    client = httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(429, headers={"retry-after": "300"}, json={"error": {"message": "slow"}})))
    monkeypatch.setattr(groq_refactor, "INTERACTIVE_BUDGET", 30.0)
    with pytest.raises(AIError, match="rate limit"):
        GroqRefactorer(cfg, client=client, api_key="k").clean_snippet("a.py", "python", "x = 1\n", [])
    assert not slept
