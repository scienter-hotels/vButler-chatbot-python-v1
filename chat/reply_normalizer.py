"""
Reply normalizer: turns whatever the agent returned into the one reply
shape the guest portal depends on.
Python equivalent of ReplyNormalizer.cs in the C# thin-api.

Why this exists:
  The agent prompt asks for exact JSON, but three things can go wrong:
  1. The model wraps the JSON in a markdown code fence (```json ... ```)
  2. Foundry's safety guardrail intercepts a message and replies in plain English
  3. The model adds citation markers (e.g. 【4:0†source】) to the message text

  The API must never forward raw model text to the guest portal.
  normalize() fixes all three cases before the reply leaves the server.
"""

import json
import re
from typing import Optional

STATUSES = {"success", "needs_info", "confirmation_required", "refused", "handoff", "error"}
INTENTS  = {
    "greeting", "static_info", "availability", "rate_quote", "booking",
    "cancellation", "reservation_status", "stay_change", "clarification", "out_of_scope",
}
SOURCES  = {"static_content", "dynamic_mcp", "both", "none"}

# Foundry file-search citation markers in three formats:
#   [[4]]   |   【4:0†source】   |   [4:0†source]
_CITATION_RE   = re.compile(r'\s*(\[\[\d+\]\]|【[^】]*】|\[\d+:\d+†[^\]]*\])')
_MULTI_SPACE   = re.compile(r'[ \t]{2,}')
_CODE_FENCE    = re.compile(r'^```[a-zA-Z]*\s*|\s*```$', re.MULTILINE)


class ReplyKind:
    VALID    = "valid"     # JSON was correct and clean
    REPAIRED = "repaired"  # parsed OK but needed cleanup (extra keys, citation removal…)
    GUARDRAIL = "guardrail"  # Foundry's safety filter answered in plain text → refusal
    INVALID  = "invalid"   # could not produce valid JSON at all → fallback


# ── Public helpers ────────────────────────────────────────────────────────────

def clean_text(s: str) -> str:
    """Strip citation markers and collapse whitespace."""
    s = _CITATION_RE.sub("", s)
    s = _MULTI_SPACE.sub(" ", s)
    return s.strip()


def fallback(message: str, status: str = "error", intent: str = "clarification") -> dict:
    """Return a safe fallback reply with all required fields present."""
    return {
        "status":               status,
        "intent":               intent,
        "source":               "none",
        "hotel":                None,
        "message":              message,
        "highlights":           [],
        "data":                 None,
        "missing_fields":       [],
        "requires_confirmation": False,
        "suggested_replies":    [],
    }


def refusal() -> dict:
    """Return the standard out-of-scope refusal reply."""
    return {
        "status":               "refused",
        "intent":               "out_of_scope",
        "source":               "none",
        "hotel":                None,
        "message": (
            "I'm sorry, I can only help with Browns Hotels & Resorts, "
            "including hotel information, offers, room availability and bookings. "
            "Is there anything about our hotels I can help you with?"
        ),
        "highlights":           [],
        "data":                 None,
        "missing_fields":       [],
        "requires_confirmation": False,
        "suggested_replies":    ["Hotel information", "Current offers", "Check availability"],
    }


# ── Main entry point ──────────────────────────────────────────────────────────

def normalize(text: Optional[str], fallback_message: str) -> tuple[dict, str]:
    """
    Parse and clean the agent's raw text reply.

    Returns (reply_dict, kind).
    reply_dict is always valid and safe to send to the guest portal.
    kind is one of the ReplyKind constants so callers can log anomalies.
    """
    if not text or not text.strip():
        return fallback(fallback_message), ReplyKind.INVALID

    obj, repaired = _try_parse(text)
    if obj is None:
        if _looks_like_guardrail(text):
            return refusal(), ReplyKind.GUARDRAIL
        return fallback(fallback_message), ReplyKind.INVALID

    raw_message = obj.get("message", "")
    if not isinstance(raw_message, str):
        raw_message = ""
    message = clean_text(raw_message)
    if not message:
        return fallback(fallback_message), ReplyKind.INVALID

    hotel_raw = obj.get("hotel")
    hotel = (
        clean_text(hotel_raw)
        if isinstance(hotel_raw, str) and hotel_raw.strip()
        else None
    )

    reply = {
        "status":               _pick(obj.get("status"), STATUSES, "error"),
        "intent":               _pick(obj.get("intent"), INTENTS, "clarification"),
        "source":               _pick(obj.get("source"), SOURCES, "none"),
        "hotel":                hotel,
        "message":              message,
        "highlights":           _strings(obj.get("highlights"), max_count=4),
        "data":                 obj.get("data"),
        "missing_fields":       _strings(obj.get("missing_fields"), max_count=20, clean=False),
        "requires_confirmation": bool(obj.get("requires_confirmation", False)),
        "suggested_replies":    _strings(obj.get("suggested_replies"), max_count=3),
    }

    extra_keys     = set(obj.keys()) - set(reply.keys())
    message_changed = message != raw_message
    kind = (
        ReplyKind.REPAIRED
        if (repaired or extra_keys or message_changed)
        else ReplyKind.VALID
    )

    return reply, kind


# ── Private helpers ───────────────────────────────────────────────────────────

def _try_parse(text: str) -> tuple[Optional[dict], bool]:
    """
    Attempt to extract a JSON object from text.
    Returns (dict_or_None, was_repaired).
    """
    t = text.strip()
    repaired = False

    if t.startswith("```"):
        repaired = True
        t = _CODE_FENCE.sub("", t).strip()

    try:
        obj = json.loads(t)
        if isinstance(obj, dict):
            return obj, repaired
    except json.JSONDecodeError:
        pass

    # Try extracting the first { … } block from surrounding text
    first = t.find("{")
    last  = t.rfind("}")
    if first >= 0 and last > first:
        try:
            obj = json.loads(t[first : last + 1])
            if isinstance(obj, dict):
                return obj, True
        except json.JSONDecodeError:
            pass

    return None, repaired


def _looks_like_guardrail(text: str) -> bool:
    """Foundry's content filter typically returns a short plain-text refusal."""
    return len(text) < 300 and "cannot assist" in text.lower()


def _pick(value, allowed: set, default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def _strings(value, max_count: int, clean: bool = True) -> list:
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if len(result) >= max_count:
            break
        if isinstance(item, str) and item.strip():
            result.append(clean_text(item) if clean else item.strip())
    return result
