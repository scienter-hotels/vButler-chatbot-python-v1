"""
Mock agent for local development without Azure credentials.

Replaces agent.agent.chat_async when USE_MOCK_AGENT=true in .env.
Uses the real static_tools (markdown files) so hotel information is real.
Simulates the approval gate flow for write tools so you can test
the full ChatService / SessionStore / ReplyNormalizer stack locally.

This file is for learning and testing only — never used in production.
"""

import json
import re
from pathlib import Path
import sys

# Make sure project root is on the path so static_tools imports work.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mcp_server.static_tools import (
    get_hotel_info,
    get_group_info,
    search_all_hotels,
    list_all_properties,
)

GREETING_WORDS = {"hello", "hi", "hey", "good morning", "good afternoon", "good evening", "start"}

PROPERTY_KEYWORDS = {
    "eden beruwala":       "theedenberuwala",
    "paradise dambulla":   "theparadisedambulla",
    "sigiriya":            "hotelsigiriya",
    "thaala bentota":      "thaalabentota",
    "thaala":              "thaalabentota",
    "club hotel dolphin":  "clubhoteldolphin",
    "dolphin":             "clubhoteldolphin",
    "dickwella":           "dickwella",
    "calm pasikuda":       "calmpasikuda",
    "pasikuda":            "calmpasikuda",
    "ayugiri":             "ayugiriwellness",
    "newburgh ella":       "newburghella",
    "newburgh":            "newburghella",
    "ayr castle":          "ayrcastle",
    "lantern":             "lanternboutiquehotel",
    "lavender house":      "thelavenderhouse",
}

WRITE_KEYWORDS = {
    "towel": ("submit_room_request", "extra towels"),
    "towels": ("submit_room_request", "extra towels"),
    "pillow": ("submit_room_request", "extra pillows"),
    "pillows": ("submit_room_request", "extra pillows"),
    "cot": ("submit_room_request", "a cot in the room"),
    "laundry": ("submit_laundry_request", "laundry pickup"),
    "dry clean": ("submit_laundry_request", "dry cleaning"),
    "wake up": ("submit_wake_up_call", "a wake-up call"),
    "wake-up": ("submit_wake_up_call", "a wake-up call"),
    "wakeup": ("submit_wake_up_call", "a wake-up call"),
    "alarm": ("submit_wake_up_call", "a wake-up call"),
}


def _lower(text: str) -> str:
    return text.lower()


def _is_greeting(msg: str) -> bool:
    words = set(re.findall(r"\w+", _lower(msg)))
    return bool(words & GREETING_WORDS) and len(msg.strip()) < 30


def _find_property(msg: str):
    low = _lower(msg)
    for kw, pid in PROPERTY_KEYWORDS.items():
        if kw in low:
            return pid
    return None


def _find_write_tool(msg: str):
    low = _lower(msg)
    for kw, (tool, description) in WRITE_KEYWORDS.items():
        if kw in low:
            return tool, description
    return None, None


def _make(status, intent, source, hotel, message, highlights=None,
          data=None, missing=None, confirms=False, replies=None) -> str:
    return json.dumps({
        "status":               status,
        "intent":               intent,
        "source":               source,
        "hotel":                hotel,
        "message":              message,
        "highlights":           highlights or [],
        "data":                 data,
        "missing_fields":       missing or [],
        "requires_confirmation": confirms,
        "suggested_replies":    replies or [],
    }, ensure_ascii=False)


async def mock_chat_async(
    user_message: str,
    conversation_history: list | None = None,
    canonical_property_id: str | None = None,
) -> tuple[str, list]:
    """Drop-in replacement for agent.agent.chat_async — no Azure needed."""

    if conversation_history is None:
        conversation_history = []

    msg = user_message.strip()
    # Strip the injected current_date prefix so it doesn't confuse matching.
    if msg.startswith("current_date:"):
        msg = msg.split("\n", 1)[-1].strip()

    response = _handle(msg, conversation_history, canonical_property_id)

    conversation_history = list(conversation_history)
    conversation_history.append({"role": "user",      "content": user_message})
    conversation_history.append({"role": "assistant",  "content": response})

    return response, conversation_history


def _handle(msg: str, history: list, canonical_property_id: str | None = None) -> str:

    # ── Greeting ──────────────────────────────────────────────────────────────
    if _is_greeting(msg):
        return _make(
            "success", "greeting", "none", None,
            "Hello! Welcome to Browns Hotels & Resorts! I'm vButler, your personal assistant.\n"
            "I can help you with hotel details, in-stay services (room requests, laundry, "
            "wake-up calls), and stay-change queries.\nHow may I assist you today?",
            replies=["Hotel information", "Room service", "Laundry request", "Wake-up call"],
        )

    # ── Write-tool confirmation flow ──────────────────────────────────────────
    # Check if the agent is being asked to confirm a pending action.
    last_assistant = next(
        (h["content"] for h in reversed(history) if h.get("role") == "assistant"), ""
    )
    if "confirmed" in msg.lower() or "please proceed" in msg.lower():
        # This is the ChatService telling us the guest confirmed — execute the tool.
        # In the mock we just return a success.
        return _make(
            "success", "booking", "dynamic_mcp", None,
            "Your request has been submitted to the hotel team. "
            "They will attend to it shortly. Is there anything else I can help you with?",
            highlights=["Request submitted", "Hotel team notified"],
            replies=["More requests", "Hotel information"],
        )

    tool, description = _find_write_tool(msg)
    if tool:
        return _make(
            "confirmation_required", "booking", "dynamic_mcp", None,
            f"I'll arrange {description} for your room. Shall I go ahead?",
            highlights=[f"Request: {description}", "Tap Confirm to proceed"],
            data={
                "pending_action": {
                    "type": tool,
                    "arguments": {
                        "propertyId": canonical_property_id or "",
                        "reservationHeaderId": "",
                        "userMessage": msg,
                    },
                }
            },
            confirms=True,
            replies=["Confirm", "Cancel"],
        )

    # ── List all hotels ───────────────────────────────────────────────────────
    low = _lower(msg)
    if any(w in low for w in ("list", "all hotel", "all propert", "what hotel")):
        result = list_all_properties()
        props = result.get("properties", [])
        names = [p["name"] for p in props]
        return _make(
            "success", "static_info", "static_content", None,
            "Here are all Browns Hotels & Resorts properties:\n" +
            "\n".join(f"- {n}" for n in names),
            highlights=names[:4],
            data={"properties": props},
            replies=["Tell me about one hotel", "Check availability"],
        )

    # ── Group-level question ──────────────────────────────────────────────────
    if any(w in low for w in ("browns hotel", "group", "offer", "promotion", "all resort")):
        result = get_group_info(msg)
        content = result.get("content", "")[:800]
        return _make(
            "success", "static_info", "static_content", "Browns Hotels & Resorts",
            f"Here is what I found about Browns Hotels & Resorts:\n\n{content}",
            highlights=["Group overview", "Multiple properties", "Sri Lanka"],
            replies=["List all hotels", "Check specific hotel"],
        )

    # ── Specific hotel question ───────────────────────────────────────────────
    pid = _find_property(msg) or canonical_property_id
    if pid:
        result = get_hotel_info(pid, msg)
        if result.get("status") == "success":
            content = result["content"]
            # Extract hotel name from first non-empty line (markdown heading)
            hotel_name = next(
                (ln.strip("# ").strip() for ln in content.splitlines() if ln.strip()),
                pid,
            )
            excerpt = content[:600]
            return _make(
                "success", "static_info", "static_content", hotel_name,
                f"Here is what I found about {hotel_name}:\n\n{excerpt}",
                highlights=[hotel_name, "See data field for full details"],
                data={"content": content},
                replies=["Check availability", "Room types", "Dining options"],
            )

    # ── Search across all hotels ──────────────────────────────────────────────
    if any(w in low for w in ("spa", "pool", "beach", "nearest", "closest", "compare", "which hotel")):
        result = search_all_hotels(msg)
        return _make(
            "success", "static_info", "static_content", None,
            f"I searched across all our properties for: \"{msg}\". "
            "Please see the data field for full results from each hotel.",
            highlights=["Multi-property search", f"{result.get('total_properties', 0)} properties checked"],
            data={"query": msg, "total": result.get("total_properties", 0)},
            replies=["Tell me about one hotel", "List all hotels"],
        )

    # ── Fallback ──────────────────────────────────────────────────────────────
    return _make(
        "handoff", "clarification", "none", None,
        "I'm sorry, I wasn't able to answer that from the available information. "
        "Please contact our reservations team, or try asking about a specific hotel.",
        replies=["List all hotels", "Hotel information", "Room service"],
    )
