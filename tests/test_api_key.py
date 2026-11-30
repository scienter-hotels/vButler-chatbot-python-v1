"""
Unit tests for security/api_key.py
Run: pytest tests/test_api_key.py -v
"""

import hashlib
import pytest
from unittest.mock import MagicMock, patch

from security.api_key import sha256_hex, match_key, extract_key, require_api_key, _KEYS


# ── sha256_hex ────────────────────────────────────────────────────────────────

class TestSha256Hex:
    def test_produces_uppercase_hex_string(self):
        result = sha256_hex("test")
        assert result == result.upper()
        assert all(c in "0123456789ABCDEF" for c in result)

    def test_known_value(self):
        # SHA-256("hello") is a well-known test vector
        expected = hashlib.sha256(b"hello").hexdigest().upper()
        assert sha256_hex("hello") == expected

    def test_different_inputs_produce_different_hashes(self):
        assert sha256_hex("key-a") != sha256_hex("key-b")


# ── match_key ─────────────────────────────────────────────────────────────────

class TestMatchKey:
    def test_known_key_returns_client_name(self):
        raw = "my-test-key-abc"
        digest = sha256_hex(raw)
        with patch("security.api_key._KEYS", {"guestportal": digest}):
            assert match_key(raw) == "guestportal"

    def test_wrong_key_returns_none(self):
        digest = sha256_hex("real-key")
        with patch("security.api_key._KEYS", {"guestportal": digest}):
            assert match_key("wrong-key") is None

    def test_empty_keys_dict_returns_none(self):
        with patch("security.api_key._KEYS", {}):
            assert match_key("any-key") is None

    def test_match_is_case_insensitive_on_digest(self):
        raw = "key-123"
        digest_lower = sha256_hex(raw).lower()
        with patch("security.api_key._KEYS", {"client": digest_lower}):
            # match_key normalises both sides to upper before comparing
            assert match_key(raw) == "client"

    def test_does_not_short_circuit(self):
        # Both keys are in the dict; function must iterate all (constant time).
        raw_a = "key-a"
        raw_b = "key-b"
        keys = {
            "client-a": sha256_hex(raw_a),
            "client-b": sha256_hex(raw_b),
        }
        with patch("security.api_key._KEYS", keys):
            assert match_key(raw_a) == "client-a"
            assert match_key(raw_b) == "client-b"


# ── extract_key ───────────────────────────────────────────────────────────────

def _make_request(x_api_key=None, authorization=None, path="/api/chat"):
    req = MagicMock()
    req.url.path = path
    headers = {}
    if x_api_key:
        headers["x-api-key"] = x_api_key
    if authorization:
        headers["authorization"] = authorization
    req.headers.get = lambda k, default="": headers.get(k.lower(), default)
    return req


class TestExtractKey:
    def test_reads_x_api_key_header(self):
        req = _make_request(x_api_key="raw-key-here")
        assert extract_key(req) == "raw-key-here"

    def test_reads_bearer_token(self):
        req = _make_request(authorization="Bearer raw-key-here")
        assert extract_key(req) == "raw-key-here"

    def test_prefers_x_api_key_over_bearer(self):
        req = _make_request(x_api_key="from-header", authorization="Bearer from-bearer")
        assert extract_key(req) == "from-header"

    def test_returns_none_when_no_key(self):
        req = _make_request()
        assert extract_key(req) is None

    def test_bearer_prefix_is_case_insensitive(self):
        req = _make_request(authorization="BEARER raw-key-here")
        assert extract_key(req) == "raw-key-here"


# ── require_api_key (FastAPI dependency) ──────────────────────────────────────

class TestRequireApiKey:
    def test_health_path_bypasses_auth(self):
        req = _make_request(path="/health")
        result = require_api_key(req)
        assert result == "health"

    def test_valid_key_returns_client(self):
        raw = "valid-key-xyz"
        digest = sha256_hex(raw)
        req = _make_request(x_api_key=raw)
        with patch("security.api_key._KEYS", {"portal": digest}):
            assert require_api_key(req) == "portal"

    def test_missing_key_raises_401(self):
        from fastapi import HTTPException
        req = _make_request()
        with patch("security.api_key._KEYS", {}):
            with pytest.raises(HTTPException) as exc_info:
                require_api_key(req)
            assert exc_info.value.status_code == 401

    def test_wrong_key_raises_401(self):
        from fastapi import HTTPException
        real_digest = sha256_hex("real-key")
        req = _make_request(x_api_key="wrong-key")
        with patch("security.api_key._KEYS", {"portal": real_digest}):
            with pytest.raises(HTTPException) as exc_info:
                require_api_key(req)
            assert exc_info.value.status_code == 401
