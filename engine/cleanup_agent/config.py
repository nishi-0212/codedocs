"""Runtime configuration, read once from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


MB = 1024 * 1024
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Read KEY=VALUE lines from a .env file; real environment variables win."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.removeprefix("export ").partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and value:  # a blank "KEY=" line must not hide a value from the next file
            os.environ.setdefault(key, value)


# engine/.env first, then the web app's files, so one .env at the repo root can configure both.
for _path in (PROJECT_ROOT / ".env", PROJECT_ROOT.parent / ".env.local", PROJECT_ROOT.parent / ".env"):
    _load_dotenv(_path)


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    # Upload / archive limits
    max_upload_bytes: int
    max_uncompressed_bytes: int
    max_archive_entries: int
    max_extract_file_bytes: int
    max_compression_ratio: int
    # Analysis limits
    max_analyzed_files: int
    max_analyzed_file_bytes: int
    # Thresholds
    long_function_lines: int
    complexity_warn: int
    complexity_high: int
    nesting_warn: int
    max_params: int
    duplicate_min_lines: int
    # AI
    ai_provider_pref: str  # auto | together | groq | anthropic
    ai_model: str  # Claude model
    groq_model: str
    together_model: str
    ai_effort: str
    ai_max_functions: int
    ai_concurrency: int
    ai_use_fallbacks: bool
    # Tests
    allow_test_execution: bool
    test_timeout_seconds: int
    session_ttl_hours: int
    # Access control and abuse limits
    engine_token: str  # shared secret with the web app; empty = open (local development)
    allowed_origins: tuple[str, ...]  # browser origins that may upload directly
    ai_requests_per_minute: int
    uploads_per_minute: int
    analysis_concurrency: int

    @property
    def ai_provider(self) -> str | None:
        """Which AI backend to use: "together", "groq", "anthropic", or None if no key is configured."""
        has_together = bool(os.environ.get("TOGETHER_API_KEY"))
        has_groq = bool(os.environ.get("GROQ_API_KEY"))
        has_claude = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
        pref = self.ai_provider_pref.lower()
        if pref == "together":
            return "together" if has_together else None
        if pref == "groq":
            return "groq" if has_groq else None
        if pref == "anthropic":
            return "anthropic" if has_claude else None
        if has_together:
            return "together"
        if has_groq:
            return "groq"
        return "anthropic" if has_claude else None

    @property
    def ai_available(self) -> bool:
        return self.ai_provider is not None

    @property
    def active_model(self) -> str | None:
        return {"together": self.together_model, "groq": self.groq_model, "anthropic": self.ai_model}.get(self.ai_provider or "")


def load_settings() -> Settings:
    root = Path(os.environ.get("CLEANUP_DATA_DIR", PROJECT_ROOT / "data"))
    return Settings(
        data_dir=root,
        max_upload_bytes=_env_int("CLEANUP_MAX_UPLOAD_MB", 100) * MB,
        max_uncompressed_bytes=_env_int("CLEANUP_MAX_UNCOMPRESSED_MB", 500) * MB,
        max_archive_entries=_env_int("CLEANUP_MAX_ARCHIVE_ENTRIES", 20000),
        max_extract_file_bytes=_env_int("CLEANUP_MAX_EXTRACT_FILE_MB", 20) * MB,
        max_compression_ratio=_env_int("CLEANUP_MAX_COMPRESSION_RATIO", 200),
        max_analyzed_files=_env_int("CLEANUP_MAX_ANALYZED_FILES", 5000),
        max_analyzed_file_bytes=_env_int("CLEANUP_MAX_ANALYZED_FILE_KB", 1024) * 1024,
        long_function_lines=_env_int("CLEANUP_LONG_FUNCTION_LINES", 50),
        complexity_warn=_env_int("CLEANUP_COMPLEXITY_WARN", 10),
        complexity_high=_env_int("CLEANUP_COMPLEXITY_HIGH", 20),
        nesting_warn=_env_int("CLEANUP_NESTING_WARN", 4),
        max_params=_env_int("CLEANUP_MAX_PARAMS", 5),
        duplicate_min_lines=_env_int("CLEANUP_DUPLICATE_MIN_LINES", 6),
        ai_provider_pref=os.environ.get("CLEANUP_AI_PROVIDER", "auto"),
        ai_model=os.environ.get("CLEANUP_AI_MODEL", "claude-opus-5-5"),
        groq_model=os.environ.get("CLEANUP_GROQ_MODEL", "openai/gpt-oss-120b"),
        together_model=os.environ.get("CLEANUP_TOGETHER_MODEL", "zai-org/GLM-5.3"),
        ai_effort=os.environ.get("CLEANUP_AI_EFFORT", "high"),
        ai_max_functions=_env_int("CLEANUP_AI_MAX_FUNCTIONS", 12),
        ai_concurrency=_env_int("CLEANUP_AI_CONCURRENCY", 4),
        ai_use_fallbacks=_env_bool("CLEANUP_AI_FALLBACKS", True),
        allow_test_execution=_env_bool("CLEANUP_ALLOW_TEST_EXECUTION", False),
        test_timeout_seconds=_env_int("CLEANUP_TEST_TIMEOUT_SECONDS", 180),
        session_ttl_hours=_env_int("CLEANUP_SESSION_TTL_HOURS", 24),
        engine_token=os.environ.get("CLEANUP_ENGINE_TOKEN", "").strip(),
        allowed_origins=tuple(
            o.strip().rstrip("/") for o in
            os.environ.get("CLEANUP_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
            if o.strip()),
        ai_requests_per_minute=_env_int("CLEANUP_AI_REQUESTS_PER_MIN", 12),
        uploads_per_minute=_env_int("CLEANUP_UPLOADS_PER_MIN", 6),
        analysis_concurrency=max(1, _env_int("CLEANUP_ANALYSIS_CONCURRENCY", 2)),
    )


settings = load_settings()
