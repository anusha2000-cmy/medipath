"""Load MediPath environment variables from the project ``.env`` file."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"
_loaded = False


def load_project_env(*, override: bool = True) -> Path:
    """Load ``medipath/.env`` regardless of the process working directory.

    Args:
        override: When True, values from ``.env`` replace existing environment
            variables. This prevents a stale shell ``export ANTHROPIC_API_KEY``
            from shadowing an updated ``.env`` file.

    Returns:
        Path to the ``.env`` file that was loaded (or attempted).
    """
    global _loaded

    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=override)
    else:
        load_dotenv(override=override)

    _loaded = True
    return ENV_FILE


def ensure_project_env_loaded() -> None:
    """Load project env once if it has not been loaded yet."""
    if not _loaded:
        load_project_env()


def mask_secret(value: str | None) -> str:
    """Return a safe fingerprint for logging API keys."""
    if not value:
        return "<not set>"

    cleaned = value.strip()
    if len(cleaned) <= 8:
        return "<set>"

    return f"...{cleaned[-4:]} (len={len(cleaned)})"


def llm_env_status() -> dict[str, str]:
    """Return non-sensitive LLM configuration for diagnostics."""
    ensure_project_env_loaded()

    provider = os.environ.get("LLM_PROVIDER", "anthropic").strip().lower()

    if provider == "gemini":
        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
        key_name = "GEMINI_API_KEY/GOOGLE_API_KEY"
    else:
        key = os.environ.get("ANTHROPIC_API_KEY")
        model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")
        key_name = "ANTHROPIC_API_KEY"

    return {
        "provider": provider,
        "model": model,
        "key_name": key_name,
        "key_fingerprint": mask_secret(key),
        "env_file": str(ENV_FILE),
        "env_file_exists": str(ENV_FILE.exists()),
    }
