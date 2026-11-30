"""
API key authentication for the FastAPI thin API.
Python equivalent of ApiKeyMiddleware.cs in the C# thin-api.

How it works:
  Raw API keys are never stored — only their SHA-256 hex digests.
  The environment variables tell the server which clients are allowed:

    API_KEY_GUESTPORTAL=<sha256_hex_of_raw_key>   (named key, digest stored)
    API_KEY=<raw_key>                              (single key shortcut for dev)

  Comparison uses hmac.compare_digest (constant-time) so an attacker cannot
  learn anything useful from how long a rejection takes.

  /health is always exempt from auth (Azure App Service needs it).
"""

import hashlib
import hmac
import os
from typing import Optional

from fastapi import HTTPException, Request, status
from dotenv import load_dotenv

load_dotenv()


def sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest().upper()


def _constant_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.upper().encode(), b.upper().encode())


def _load_keys() -> dict[str, str]:
    """Return {client_name: sha256_digest} from environment variables."""
    keys: dict[str, str] = {}

    # Named keys: API_KEY_<NAME>=<sha256_digest>
    for var, value in os.environ.items():
        if var.startswith("API_KEY_"):
            name = var[len("API_KEY_"):].lower()
            keys[name] = value.strip().upper()

    # Single-key shortcut: API_KEY=<raw_key> (digest is computed here)
    single = os.getenv("API_KEY")
    if single and "default" not in keys:
        keys["default"] = sha256_hex(single.strip())

    return keys


# Loaded once at import time — the dict is read-only after startup.
_KEYS: dict[str, str] = _load_keys()


def match_key(raw_key: str) -> Optional[str]:
    """
    Return the client name whose stored digest matches raw_key.
    Returns None if no match.
    Iterates every entry without early exit so timing is constant regardless
    of which key matches (prevents timing-based enumeration attacks).
    """
    digest = sha256_hex(raw_key)
    found: Optional[str] = None
    for name, expected in _KEYS.items():
        if _constant_equal(digest, expected):
            found = name  # no break — keep looping for constant time
    return found


def extract_key(request: Request) -> Optional[str]:
    """Read the raw key from x-api-key header or Authorization: Bearer token."""
    key = request.headers.get("x-api-key")
    if not key:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            key = auth[7:].strip()
    return key or None


def require_api_key(request: Request) -> str:
    """
    FastAPI dependency.
    Returns the client name on success.
    Raises HTTP 401 for a missing or invalid key.
    /health is always allowed without a key.
    """
    if request.url.path == "/health":
        return "health"

    raw = extract_key(request)
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required (x-api-key header or Bearer token).",
        )

    client = match_key(raw)
    if not client:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key.",
        )

    return client
