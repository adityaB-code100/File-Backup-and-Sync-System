"""
Centralized configuration loader for the VaultCloud Desktop Sync Agent.

Environment loading order (already-set OS environment variables always win):
  1. OS / shell environment variables
  2. app/.env (recommended for standalone PC 3 desktop-agent deployment)
  3. <repo_root>/.env (fallback for single-machine monorepo development)
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from urllib.parse import urlparse

import requests

logger = logging.getLogger("vaultcloud.config")

APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent
AGENT_ENV_PATH = APP_DIR / ".env"
ROOT_ENV_PATH = PROJECT_ROOT / ".env"

DEFAULT_BACKEND_URL = "http://localhost:8000/api"
DEFAULT_WEB_URL = "http://localhost:5173"
DEFAULT_REQUEST_TIMEOUT = 30.0
DEFAULT_UPLOAD_TIMEOUT = 120.0

_ENV_LOADED = False


def load_agent_env() -> None:
    """
    Loads environment variables from app/.env and root .env once without
    overriding existing process environment variables.
    """
    global _ENV_LOADED
    if _ENV_LOADED:
        return

    try:
        from dotenv import load_dotenv
    except ImportError:
        logger.debug("python-dotenv not installed; reading OS environment variables only.")
        _ENV_LOADED = True
        return

    # Load agent-local .env first (override=False keeps shell vars highest priority),
    # then fallback to repo-root .env for any variables not defined in app/.env.
    if AGENT_ENV_PATH.exists():
        load_dotenv(dotenv_path=AGENT_ENV_PATH, override=False)
    if ROOT_ENV_PATH.exists():
        load_dotenv(dotenv_path=ROOT_ENV_PATH, override=False)

    _ENV_LOADED = True


# Load .env immediately when config module is imported
load_agent_env()


def _parse_timeout(env_name: str, default: float) -> float:
    raw = os.getenv(env_name, "").strip()
    if not raw:
        return default
    try:
        val = float(raw)
        return val if val > 0 else default
    except ValueError:
        logger.warning(f"Invalid {env_name}='{raw}'; using default {default}s.")
        return default


REQUEST_TIMEOUT: float = _parse_timeout("VAULTCLOUD_REQUEST_TIMEOUT", DEFAULT_REQUEST_TIMEOUT)
UPLOAD_TIMEOUT: float = _parse_timeout("VAULTCLOUD_UPLOAD_TIMEOUT", DEFAULT_UPLOAD_TIMEOUT)


def validate_http_url(raw_url: str, var_name: str) -> str:
    """Validates an http(s) URL and returns it without trailing slashes."""
    if not raw_url or not isinstance(raw_url, str) or not raw_url.strip():
        raise ValueError(f"{var_name} is not configured or empty.")
    cleaned = raw_url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(
            f"Invalid {var_name}: '{raw_url}'. Must begin with http:// or https:// and include a valid host."
        )
    return cleaned.rstrip("/")


def get_backend_url(override: str | None = None) -> str:
    """
    Returns the normalized VaultCloud backend API base URL.
    Reads VAULTCLOUD_BACKEND_URL dynamically so runtime/test env overrides apply.
    """
    load_agent_env()
    raw = override if override is not None else os.getenv("VAULTCLOUD_BACKEND_URL", DEFAULT_BACKEND_URL)
    return validate_http_url(raw, "VAULTCLOUD_BACKEND_URL")


def get_web_url(override: str | None = None) -> str:
    """
    Returns the VaultCloud web dashboard base URL (for Forgot Password redirects).
    Reads VAULTCLOUD_WEB_URL dynamically so runtime/test env overrides apply.
    """
    load_agent_env()
    raw = override if override is not None else os.getenv("VAULTCLOUD_WEB_URL", DEFAULT_WEB_URL)
    if not raw or not isinstance(raw, str) or not raw.strip():
        raise ValueError("VAULTCLOUD_WEB_URL is not configured or empty.")
    return raw.strip()


def resolve_auth_backend_url(auth=None) -> str:
    """
    Resolves the backend API base URL consistently from an auth instance if
    available, falling back to the centralized VAULTCLOUD_BACKEND_URL setting.
    """
    if auth is not None:
        auth_url = getattr(auth, "backend_url", None)
        if isinstance(auth_url, str) and auth_url.strip():
            return auth_url.strip().rstrip("/")
    return get_backend_url()


def is_ngrok_url(url: str | None) -> bool:
    """Returns True if the URL host looks like an ngrok tunnel endpoint."""
    if not url:
        return False
    try:
        host = (urlparse(url).hostname or "").lower()
        return "ngrok" in host
    except Exception:
        return False


def build_request_headers(headers: dict | None = None, backend_url: str | None = None) -> dict:
    """
    Merges caller headers with optional ngrok interstitial bypass header
    only when targeting an ngrok tunnel (avoiding unnecessary headers locally).
    """
    merged = dict(headers) if headers else {}
    target = backend_url or get_backend_url()
    if is_ngrok_url(target) or os.getenv("VAULTCLOUD_NGROK_SKIP_WARNING", "").lower() in ("true", "1", "yes"):
        merged.setdefault("ngrok-skip-browser-warning", "true")
    return merged


def format_connection_error(exc: Exception, url: str) -> str:
    """Produces a clear, actionable connectivity error message."""
    if isinstance(exc, requests.Timeout):
        return (
            f"Request to VaultCloud backend timed out ({url}). "
            "Check internet connectivity and verify PC 1's Django server and ngrok tunnel are running."
        )
    if isinstance(exc, requests.ConnectionError):
        return (
            f"Could not connect to VaultCloud backend at '{url}'. "
            "Verify VAULTCLOUD_BACKEND_URL matches PC 1's active ngrok HTTPS URL and that ngrok is running."
        )
    return f"Network request error communicating with '{url}': {exc}"


BACKEND_URL: str = get_backend_url()
VAULTCLOUD_WEB_URL: str = get_web_url()
