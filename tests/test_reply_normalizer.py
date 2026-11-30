"""
Unit tests for chat/reply_normalizer.py
Run: pytest tests/test_reply_normalizer.py -v
"""

import json
import pytest
from chat.reply_normalizer import normalize, clean_text, fallback, refusal, ReplyKind

FALLBACK_MSG = "Something went wrong."

# ── Helper ────────────────────────────────────────────────────────────────────

def _valid_json(**overrides) -> str:
    base = {
        "status": "success",
        "intent": "static_info",
        "source": "static_content",
        "hotel": "The Eden Beruwala",
        "message": "Here is the hotel information.",
        "highlights": ["Pool", "Spa"],
        "data": None,
        "missing_fields": [],
        "requires_confirmation": False,
        "suggested_replies": ["Check availability"],
    }
    base.update(overrides)
    return json.dumps(base)


# ── clean_text ────────────────────────────────────────────────────────────────

class TestCleanText:
    def test_removes_foundry_citation_markers(self):
        assert clean_text("Hello 【4:0†source】 world") == "Hello world"

    def test_removes_bracket_citation_markers(self):
        assert clean_text("Hello [[4]] world") == "Hello world"

    def test_removes_square_bracket_citation(self):
        assert clean_text("Fact [1:2†file.txt] here") == "Fact here"

    def test_collapses_extra_spaces_after_removal(self):
        assert clean_text("Hello   world") == "Hello world"

    def test_trims_whitespace(self):
        assert clean_text("  hello  ") == "hello"

    def test_clean_text_unchanged_when_no_citations(self):
        assert clean_text("Clean text.") == "Clean text."


# ── normalize: valid JSON ─────────────────────────────────────────────────────

class TestNormalizeValid:
    def test_valid_json_returns_valid_kind(self):
        _, kind = normalize(_valid_json(), FALLBACK_MSG)
        assert kind == ReplyKind.VALID

    def test_valid_json_fields_pass_through(self):
        reply, _ = normalize(_valid_json(), FALLBACK_MSG)
        assert reply["status"] == "success"
        assert reply["intent"] == "static_info"
        assert reply["hotel"] == "The Eden Beruwala"
        assert reply["message"] == "Here is the hotel information."

    def test_all_required_fields_present(self):
        reply, _ = normalize(_valid_json(), FALLBACK_MSG)
        for field in ("status","intent","source","hotel","message",
                      "highlights","data","missing_fields",
                      "requires_confirmation","suggested_replies"):
            assert field in reply


# ── normalize: citation stripping ────────────────────────────────────────────

class TestNormalizeCitations:
    def test_strips_citations_from_message(self):
        raw = _valid_json(message="Great pool 【4:0†source】 and spa.")
        reply, kind = normalize(raw, FALLBACK_MSG)
        assert "【" not in reply["message"]
        assert kind == ReplyKind.REPAIRED

    def test_strips_citations_from_highlights(self):
        raw = _valid_json(highlights=["Pool [[1]]", "Spa"])
        reply, _ = normalize(raw, FALLBACK_MSG)
        assert "[[" not in reply["highlights"][0]


# ── normalize: code fence stripping ──────────────────────────────────────────

class TestNormalizeCodeFence:
    def test_strips_json_code_fence(self):
        wrapped = "```json\n" + _valid_json() + "\n```"
        reply, kind = normalize(wrapped, FALLBACK_MSG)
        assert reply["status"] == "success"
        assert kind == ReplyKind.REPAIRED

    def test_strips_plain_code_fence(self):
        wrapped = "```\n" + _valid_json() + "\n```"
        reply, kind = normalize(wrapped, FALLBACK_MSG)
        assert reply["status"] == "success"


# ── normalize: JSON embedded in surrounding text ──────────────────────────────

class TestNormalizeEmbedded:
    def test_extracts_json_from_surrounding_text(self):
        text = "Sure! Here is the reply: " + _valid_json() + " Hope that helps."
        reply, kind = normalize(text, FALLBACK_MSG)
        assert reply["status"] == "success"
        assert kind == ReplyKind.REPAIRED


# ── normalize: invalid / empty input ─────────────────────────────────────────

class TestNormalizeInvalid:
    def test_empty_string_returns_fallback(self):
        reply, kind = normalize("", FALLBACK_MSG)
        assert reply["message"] == FALLBACK_MSG
        assert kind == ReplyKind.INVALID

    def test_none_returns_fallback(self):
        reply, kind = normalize(None, FALLBACK_MSG)
        assert kind == ReplyKind.INVALID

    def test_plain_text_returns_fallback(self):
        reply, kind = normalize("This is not JSON.", FALLBACK_MSG)
        assert kind == ReplyKind.INVALID

    def test_missing_message_field_returns_fallback(self):
        data = json.loads(_valid_json())
        del data["message"]
        reply, kind = normalize(json.dumps(data), FALLBACK_MSG)
        assert kind == ReplyKind.INVALID

    def test_empty_message_returns_fallback(self):
        raw = _valid_json(message="")
        reply, kind = normalize(raw, FALLBACK_MSG)
        assert kind == ReplyKind.INVALID


# ── normalize: guardrail detection ───────────────────────────────────────────

class TestNormalizeGuardrail:
    def test_cannot_assist_triggers_refusal(self):
        reply, kind = normalize("I cannot assist with that request.", FALLBACK_MSG)
        assert kind == ReplyKind.GUARDRAIL
        assert reply["status"] == "refused"

    def test_long_plain_text_is_not_guardrail(self):
        long_text = "cannot assist " + "x " * 200
        _, kind = normalize(long_text, FALLBACK_MSG)
        assert kind == ReplyKind.INVALID  # too long for guardrail heuristic


# ── normalize: enum coercion ──────────────────────────────────────────────────

class TestNormalizeEnumCoercion:
    def test_unknown_status_becomes_error(self):
        raw = _valid_json(status="unknown_status")
        reply, _ = normalize(raw, FALLBACK_MSG)
        assert reply["status"] == "error"

    def test_unknown_intent_becomes_clarification(self):
        raw = _valid_json(intent="bad_intent")
        reply, _ = normalize(raw, FALLBACK_MSG)
        assert reply["intent"] == "clarification"

    def test_unknown_source_becomes_none(self):
        raw = _valid_json(source="bad_source")
        reply, _ = normalize(raw, FALLBACK_MSG)
        assert reply["source"] == "none"


# ── normalize: extra keys are stripped ───────────────────────────────────────

class TestNormalizeExtraKeys:
    def test_extra_keys_are_removed_and_kind_is_repaired(self):
        data = json.loads(_valid_json())
        data["citations"] = "some leaked citation"
        reply, kind = normalize(json.dumps(data), FALLBACK_MSG)
        assert "citations" not in reply
        assert kind == ReplyKind.REPAIRED


# ── fallback / refusal helpers ────────────────────────────────────────────────

class TestHelpers:
    def test_fallback_has_all_required_keys(self):
        result = fallback("Oops.")
        for key in ("status","intent","source","hotel","message","highlights",
                    "data","missing_fields","requires_confirmation","suggested_replies"):
            assert key in result

    def test_refusal_status_is_refused(self):
        result = refusal()
        assert result["status"] == "refused"
        assert result["intent"] == "out_of_scope"
