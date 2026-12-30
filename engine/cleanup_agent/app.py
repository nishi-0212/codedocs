"""HTTP API of the cleanup engine. The UI is the CodeDocs web app (see ../src)."""
from __future__ import annotations

import asyncio
import logging
import re
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from .config import Settings, settings
from .ingest import IngestError, extract_zip, language_for, save_uploaded_files, sanitize_relpath
from .quick import QuickCleanError, quick_clean
from .refactor.ai_refactor import make_refactorer
from .security import CLIENT_HEADER, TICKET_HEADER, TOKEN_HEADER, RateLimiter, token_matches, verify_ticket
from .report import report_markdown
from .sessions import (
    ReviewError, Session, SessionStore, build_output_zip, bulk_status, cleaned_sources, combined_patch, comparison, dashboard,
    file_diff, issues_sorted, run_analysis, set_status, start_ai_job, start_test_job,
    start_advice_job, start_understand_job, verification_status,
)

log = logging.getLogger("cleanup_agent")
REPORT_PAGE_ISSUES = 300  # the page shows this many; the download has all

EXPIRY_CHECK_SECONDS = 15 * 60
MAX_JSON_BYTES = 1024 * 1024


class StatusBody(BaseModel):
    status: str


class BulkBody(BaseModel):
    status: str
    file: str | None = None
    max_risk: str = "low"
    source: str | None = None


class QuickBody(BaseModel):
    code: str
    filename: str


class RefactorBody(BaseModel):
    function_ids: list[str] | None = None
    limit: int | None = None


def create_app(cfg: Settings = settings, refactorer_factory=None) -> FastAPI:
    store = SessionStore(cfg)
    store.cleanup_expired()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        async def expire_sessions() -> None:
            while True:
                await asyncio.sleep(EXPIRY_CHECK_SECONDS)
                try:
                    await run_in_threadpool(store.cleanup_expired)
                except Exception:
                    log.exception("Could not remove expired projects")

        if not cfg.engine_token:
            log.warning("CLEANUP_ENGINE_TOKEN is not set: the API is open to anyone who can reach this port.")
        task = asyncio.create_task(expire_sessions())
        yield
        task.cancel()

    app = FastAPI(title="CodeDocs cleanup engine", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    ai_limiter = RateLimiter(cfg.ai_requests_per_minute)
    upload_limiter = RateLimiter(cfg.uploads_per_minute)
    analysis_slots = asyncio.Semaphore(cfg.analysis_concurrency)
    app.state.store = store
    app.state.cfg = cfg

    @app.middleware("http")
    async def limit_upload_size(request: Request, call_next):
        if request.url.path == "/api/upload":
            length = request.headers.get("content-length")
            if length is None or not length.isdigit():
                return JSONResponse({"detail": "Upload must declare its size (Content-Length)."}, status_code=411)
            if int(length) > cfg.max_upload_bytes + 1024 * 1024:
                return JSONResponse(
                    {"detail": f"Upload is larger than the {cfg.max_upload_bytes // (1024 * 1024)} MB limit."},
                    status_code=413)
        elif request.method not in ("GET", "HEAD", "DELETE", "OPTIONS"):
            length = request.headers.get("content-length", "0" if "transfer-encoding" not in request.headers else "")
            if not length.isdigit() or int(length) > MAX_JSON_BYTES:
                return JSONResponse({"detail": "Pasted code is too large; upload it as a file instead."}, status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        """Runs before the size check. Sets request.state.client, the key used for rate limits."""
        client = request.client.host if request.client else "unknown"
        if cfg.engine_token and request.url.path != "/api/health":
            if token_matches(cfg.engine_token, request.headers.get(TOKEN_HEADER)):
                client = request.headers.get(CLIENT_HEADER) or client
            elif request.url.path == "/api/upload" and request.headers.get(TICKET_HEADER):
                ticket_client = verify_ticket(cfg.engine_token, request.headers[TICKET_HEADER])
                if ticket_client is None:
                    return JSONResponse({"detail": "The upload permission expired. Please try again."}, status_code=401)
                client = ticket_client
            else:
                return JSONResponse({"detail": "Not authorized."}, status_code=401)
        request.state.client = client
        return await call_next(request)

    # Added last, so it wraps everything: browsers can also read error responses.
    app.add_middleware(CORSMiddleware, allow_origins=list(cfg.allowed_origins), allow_methods=["POST"],
                       allow_headers=[TICKET_HEADER], max_age=600)

    def enforce(limiter: RateLimiter, request: Request) -> None:
        wait = limiter.check(request.state.client)
        if wait:
            raise HTTPException(429, f"Too many requests. Try again in {wait}s.", headers={"Retry-After": str(wait)})

    @app.exception_handler(ReviewError)
    async def review_error(_, exc: ReviewError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    def get_session(sid: str) -> Session:
        s = store.get(sid)
        if s is None:
            raise HTTPException(404, "Project not found (it may have expired).")
        return s

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/config")
    def config():
        return {
            "ai_available": cfg.ai_available, "ai_provider": cfg.ai_provider, "ai_model": cfg.active_model, "ai_max_functions": cfg.ai_max_functions,
            "test_execution": cfg.allow_test_execution,
            "max_upload_mb": cfg.max_upload_bytes // (1024 * 1024),
            "languages": ["Python", "JavaScript", "TypeScript", "Java", "PHP"],
        }

    @app.post("/api/upload")
    async def upload(request: Request, files: list[UploadFile] = File(...), paths: list[str] | None = Form(None)):
        if not files:
            raise HTTPException(400, "No files uploaded.")
        enforce(upload_limiter, request)
        session = store.new()
        incoming = session.dir / "incoming"
        incoming.mkdir()
        try:
            saved: list[tuple[str, Path]] = []
            total = 0
            for idx, up in enumerate(files):
                name = (paths[idx] if paths and idx < len(paths) and paths[idx] else up.filename) or f"file{idx}"
                tmp = incoming / f"{idx}.bin"
                with open(tmp, "wb") as out:
                    while chunk := await up.read(1024 * 1024):
                        total += len(chunk)
                        if total > cfg.max_upload_bytes:
                            raise IngestError(f"Upload is larger than the {cfg.max_upload_bytes // (1024 * 1024)} MB limit.")
                        out.write(chunk)
                saved.append((name, tmp))

            zips = [n for n, _ in saved if n.lower().endswith(".zip")]
            if zips and len(saved) > 1:
                raise IngestError("Upload either one .zip archive or individual source files, not both.")
            # CPU-heavy: keep it off the event loop so other users are not blocked, a few at a time
            async with analysis_slots:
                await run_in_threadpool(ingest_and_analyze, session, saved, bool(zips))
        except IngestError as exc:
            store.discard(session)
            raise HTTPException(400, str(exc))
        except Exception:
            store.discard(session)
            raise
        finally:
            shutil.rmtree(incoming, ignore_errors=True)
        return {"session_id": session.id, "dashboard": dashboard(session)}

    def ingest_and_analyze(session: Session, saved: list[tuple[str, Path]], is_zip: bool) -> None:
        if is_zip:
            shutil.move(str(saved[0][1]), session.upload_zip)
            result = extract_zip(session.upload_zip, session.root, cfg)
            session.source = "zip"
            session.name = re.sub(r"[^\w.\- ]", "_", Path(saved[0][0].replace("\\", "/")).stem)[:80] or "project"
        else:
            result = save_uploaded_files(saved, session.root, cfg)
            session.source = "files"
            first = sanitize_relpath(saved[0][0]) or "files"
            session.name = first.split("/")[0] if "/" in first else "uploaded-files"
        if not any(language_for(f) for f in result.files):
            raise IngestError(
                "No supported source files found (supported: .py, .js, .jsx, .mjs, .cjs, .ts, .tsx, .java, .php).")
        run_analysis(session, result, cfg)

    def session_view(s: Session) -> dict:
        with s.lock:
            sugs = sorted(s.suggestions.values(), key=lambda x: (x["file"], x["start_line"], x["source"]))
            return {
                "id": s.id, "name": s.name, "created": s.created, "source": s.source,
                "dashboard": dashboard(s), "files": s.files, "issues": issues_sorted(s.issues),
                "functions": s.functions, "suggestions": sugs, "skipped": s.skipped,
                "excluded_dirs": s.excluded_dirs, "test_suites": s.test_suites,
                "ai_job": s.ai_job, "test_job": s.test_job, "understand_job": s.understand_job,
                "advice_job": s.advice_job, "insights": s.insights, "advice": s.advice,
                "structure": {k: v for k, v in s.structure.items() if k not in ("links", "readme")} if s.structure else None,
                "understanding": s.understanding,
                "verification": verification_status(s, cfg),
            }

    @app.get("/api/sessions/{sid}")
    def get_session_view(sid: str):
        return session_view(get_session(sid))

    @app.delete("/api/sessions/{sid}", status_code=204)
    def delete_session(sid: str):
        s = get_session(sid)
        with s.lock:
            if "running" in (s.ai_job.get("status"), s.test_job.get("status"),
                             s.understand_job.get("status"), s.advice_job.get("status")):
                raise HTTPException(409, "A job is still running for this project. Wait for it to finish, then delete it.")
            store.discard(s)

    @app.get("/api/sessions/{sid}/sources")
    def get_sources(sid: str, max_chars: int = 90_000):
        """Cleaned source files (accepted changes applied), to hand over to the documentation generator."""
        return cleaned_sources(get_session(sid), max(1000, min(max_chars, 1_000_000)))

    @app.get("/api/sessions/{sid}/status")
    def status(sid: str):
        s = get_session(sid)
        with s.lock:
            return {"ai_job": s.ai_job, "test_job": s.test_job, "understand_job": s.understand_job,
                    "advice_job": s.advice_job, "suggestions": len(s.suggestions)}

    @app.get("/api/sessions/{sid}/file")
    def get_file(sid: str, path: str):
        s = get_session(sid)
        rec = next((f for f in s.files if f["path"] == path and f["status"] in ("analyzed", "parse_error")), None)
        if rec is None:
            raise HTTPException(404, "File not available.")
        src = s.source_text(path)
        if src is None:
            raise HTTPException(404, "File not readable.")
        return {"path": path, "language": rec["language"], "text": src.text.replace("\r\n", "\n")}

    @app.post("/api/quick-clean")
    def quick(request: Request, body: QuickBody):
        refactorer = None
        enforce(ai_limiter, request)
        if cfg.ai_available:
            refactorer = refactorer_factory(cfg) if refactorer_factory else make_refactorer(cfg)
        try:
            result = quick_clean(body.code, body.filename, cfg, refactorer)
        except QuickCleanError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        used = getattr(refactorer, "used", None)  # differs from the configured provider when the backup answered
        result["ai_provider"] = used.provider if used else cfg.ai_provider
        result["ai_model"] = used.model if used else cfg.active_model
        return result

    def text_client(request: Request):
        enforce(ai_limiter, request)
        if not cfg.ai_available:
            raise HTTPException(400, "AI is not configured on this server, so only the computed facts are available.")
        return refactorer_factory(cfg) if refactorer_factory else make_refactorer(cfg)

    @app.post("/api/sessions/{sid}/understand")
    def understand(request: Request, sid: str):
        return start_understand_job(get_session(sid), text_client(request))

    @app.post("/api/sessions/{sid}/advise")
    def advise(request: Request, sid: str):
        return start_advice_job(get_session(sid), text_client(request))

    @app.post("/api/sessions/{sid}/refactor")
    def refactor(request: Request, sid: str, body: RefactorBody):
        s = get_session(sid)
        enforce(ai_limiter, request)
        if not cfg.ai_available:
            raise HTTPException(400, "AI refactoring is not configured: set TOGETHER_API_KEY, GROQ_API_KEY or ANTHROPIC_API_KEY on the server. "
                                     "Rule-based suggestions are still available.")
        refactorer = refactorer_factory(cfg) if refactorer_factory else make_refactorer(cfg)
        limit = max(1, min(body.limit or cfg.ai_max_functions, 50))
        return start_ai_job(s, cfg, body.function_ids, limit, refactorer)

    @app.post("/api/sessions/{sid}/suggestions/bulk")
    def bulk(sid: str, body: BulkBody):
        s = get_session(sid)
        if body.max_risk not in ("safe", "low", "medium", "high"):
            raise HTTPException(400, "max_risk must be safe, low, medium or high")
        return bulk_status(s, body.status, body.file, body.max_risk, body.source)

    @app.post("/api/sessions/{sid}/suggestions/{sug_id}")
    def review(sid: str, sug_id: str, body: StatusBody):
        return set_status(get_session(sid), sug_id, body.status)

    @app.get("/api/sessions/{sid}/diff")
    def diff(sid: str, path: str, mode: str = "accepted"):
        s = get_session(sid)
        statuses = ("accepted",) if mode == "accepted" else ("accepted", "pending")
        return {"path": path, "diff": file_diff(s, path, statuses)}

    @app.get("/api/sessions/{sid}/comparison")
    def compare(sid: str, mode: str = "accepted"):
        if mode not in ("accepted", "all"):
            raise HTTPException(400, "mode must be accepted or all")
        return comparison(get_session(sid), cfg, mode)

    @app.post("/api/sessions/{sid}/tests/run")
    def run_tests(sid: str):
        return start_test_job(get_session(sid), cfg)

    def _attachment(name: str) -> dict:
        # headers are latin-1: send an ASCII fallback plus the real name (RFC 5987)
        ascii_name = re.sub(r'[^\x20-\x7e]|["\\]', "_", name)
        return {"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"}

    @app.get("/api/sessions/{sid}/download/zip")
    def download_zip(sid: str):
        s = get_session(sid)
        out = s.dir / f"cleaned-{uuid.uuid4().hex}.zip"  # unique, so parallel downloads can't clash
        try:
            build_output_zip(s, out)
        except Exception:
            out.unlink(missing_ok=True)
            raise
        return FileResponse(out, media_type="application/zip", filename=f"{s.name}-cleaned.zip",
                            background=BackgroundTask(out.unlink, missing_ok=True))

    @app.get("/api/sessions/{sid}/download/patch")
    def download_patch(sid: str):
        s = get_session(sid)
        return PlainTextResponse(combined_patch(s) or "# No accepted changes.\n",
                                 headers=_attachment(f"{s.name}-cleanup.patch"))

    @app.get("/api/sessions/{sid}/report")
    def report(sid: str):
        return {"markdown": report_markdown(get_session(sid), cfg, max_issues=REPORT_PAGE_ISSUES)}

    @app.get("/api/sessions/{sid}/download/report")
    def download_report(sid: str):
        s = get_session(sid)
        return PlainTextResponse(report_markdown(s, cfg), media_type="text/markdown",
                                 headers=_attachment(f"{s.name}-report.md"))

    return app


app = create_app()
