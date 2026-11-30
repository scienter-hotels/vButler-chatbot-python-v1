"""
Chat service: orchestrates one guest turn.
Python equivalent of ChatService.cs in the C# thin-api.

Owns what the agent prompt cannot enforce on its own:
  - the confirm gate on write tools (a service request only executes after
    the guest sends action="confirm" for the exact pending item)
  - session loading and saving around every turn
  - per-session daily message limit
  - per-session write-operation counter
  - current_date injection on the first turn of a new conversation

Request shape:
  session_id : 8–64 alphanumeric / dash / underscore
  message    : guest's text (required when action is "")
  action     : "" | "confirm" | "cancel"
"""

import asyncio
import json
import os
import re
from datetime import datetime, timezone
from typing import Callable, Optional

from sessions.session_store import Session, SessionStore
from chat.reply_normalizer import normalize, fallback, ReplyKind

# The names of write tools that require guest confirmation before executing.
WRITE_TOOLS = frozenset({
    "submit_room_request",
    "submit_laundry_request",
    "submit_wake_up_call",
    "create_reservation",
    "request_cancellation",
})

BOOKING_TOOLS      = frozenset({"create_reservation"})
CANCELLATION_TOOLS = frozenset({"request_cancellation"})

MAX_MESSAGES_PER_DAY = int(os.getenv("MAX_MESSAGES_PER_DAY", "50"))
MAX_BOOKINGS         = int(os.getenv("MAX_BOOKINGS", "3"))
MAX_CANCELLATIONS    = int(os.getenv("MAX_CANCELLATIONS", "3"))
FALLBACK_MESSAGE     = os.getenv(
    "FALLBACK_MESSAGE",
    "I'm sorry, something went wrong. Please contact our team for assistance.",
)
_TZ = os.getenv("TZ", "Asia/Colombo")

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")


def _today() -> str:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(tz=ZoneInfo(_TZ)).strftime("%Y-%m-%d")
    except Exception:
        return datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")


class ChatOutcome:
    def __init__(
        self,
        http: int,
        session_id: Optional[str],
        reply: dict,
        retry_after: Optional[int] = None,
    ):
        self.http = http
        self.session_id = session_id
        self.reply = reply
        self.retry_after = retry_after


class ChatService:
    """
    One instance handles all sessions.
    Per-session asyncio locks prevent two simultaneous turns for the same session.
    """

    def __init__(self, store: SessionStore, chat_fn: Optional[Callable] = None):
        """
        store   : the session store to load/save sessions
        chat_fn : injectable for testing; defaults to agent.agent.chat_async
        """
        self._store = store
        self._chat_fn = chat_fn
        self._locks: dict[str, asyncio.Semaphore] = {}

    def _get_chat(self) -> Callable:
        if self._chat_fn is not None:
            return self._chat_fn
        from agent.agent import chat_async  # deferred to avoid circular imports at load time
        return chat_async

    async def handle(
        self,
        client: str,
        session_id: str,
        message: str,
        action: str,
        context: Optional[dict] = None,
    ) -> ChatOutcome:

        # ── Input validation ─────────────────────────────────────────────────
        if not _SESSION_ID_RE.match(session_id):
            return ChatOutcome(
                400, None,
                fallback("sessionId must be 8–64 letters, digits, '-' or '_'.", "error"),
            )
        action = action.strip().lower()
        if action not in ("", "confirm", "cancel"):
            return ChatOutcome(
                400, session_id,
                fallback("action must be '', 'confirm' or 'cancel'.", "error"),
            )
        message = message.strip()
        if len(message) > 2000:
            return ChatOutcome(
                400, session_id,
                fallback("message exceeds 2000 characters.", "error"),
            )
        if action == "" and not message:
            return ChatOutcome(
                400, session_id,
                fallback("message is required.", "error"),
            )

        # ── One turn at a time per session ────────────────────────────────────
        lock_key = f"{client}|{session_id}"
        if lock_key not in self._locks:
            self._locks[lock_key] = asyncio.Semaphore(1)

        async with self._locks[lock_key]:
            today = _today()
            session = self._store.load(client, session_id, today)
            try:
                outcome = await self._turn(session, action, message, today, context)
            except Exception as exc:
                print(
                    f"[ChatService] session {session_id[:8]}: "
                    f"{type(exc).__name__}: {exc}"
                )
                return ChatOutcome(502, session_id, fallback(FALLBACK_MESSAGE))
            self._store.save(session)
            return outcome

    # ── Core turn logic ───────────────────────────────────────────────────────

    async def _turn(
        self,
        s: Session,
        action: str,
        message: str,
        today: str,
        context: Optional[dict] = None,
    ) -> ChatOutcome:
        chat_async = self._get_chat()

        # ── Branch A: a write-tool is waiting for confirmation ───────────────
        if s.pending_tool is not None:
            pending_tool = s.pending_tool
            s.pending_tool = None
            s.pending_args = None

            if action == "confirm":
                # Check and increment the correct counter based on tool type.
                if pending_tool in BOOKING_TOOLS:
                    if s.bookings >= MAX_BOOKINGS:
                        return ChatOutcome(
                            429, s.session_id,
                            fallback(
                                "You have reached the booking limit for this session. "
                                "Please contact our reservations team directly.",
                                "handoff",
                            ),
                            retry_after=86400,
                        )
                    s.bookings += 1
                elif pending_tool in CANCELLATION_TOOLS:
                    if s.cancellations >= MAX_CANCELLATIONS:
                        return ChatOutcome(
                            429, s.session_id,
                            fallback(
                                "You have reached the cancellation limit for this session. "
                                "Please contact our reservations team directly.",
                                "handoff",
                            ),
                            retry_after=86400,
                        )
                    s.cancellations += 1
                else:
                    s.bookings += 1
                # Tell the agent the guest confirmed so it calls the write tool.
                confirm_msg = (
                    f"The guest confirmed the request. "
                    f"Please now call the {pending_tool} tool to complete it."
                )
                raw, s.conversation_history = await chat_async(
                    user_message=confirm_msg,
                    conversation_history=s.conversation_history,
                )
                reply, kind = normalize(raw, FALLBACK_MESSAGE)
                self._log(s, kind, reply)
                return ChatOutcome(200, s.session_id, reply)

            if action == "cancel" or not message:
                # Guest cancelled or sent nothing — drop the pending action.
                return ChatOutcome(
                    200, s.session_id,
                    fallback(
                        "No problem, I have not submitted that request. "
                        "Is there anything else I can help you with?",
                        "success",
                        "clarification",
                    ),
                )
            # Guest sent a new message instead of confirming — the pending
            # action is already cleared above; fall through to process the message.

        # ── Branch B: confirm/cancel arrived but nothing is waiting ──────────
        elif action == "confirm":
            return ChatOutcome(
                200, s.session_id,
                fallback("There is nothing waiting for your confirmation.", "error"),
            )
        elif action == "cancel":
            return ChatOutcome(
                200, s.session_id,
                fallback(
                    "There is nothing to cancel here. "
                    "Is there anything else I can help you with?",
                    "success",
                ),
            )

        # ── Branch C: normal new guest message ────────────────────────────────
        if s.messages_today >= MAX_MESSAGES_PER_DAY:
            return ChatOutcome(
                429,
                s.session_id,
                fallback(
                    "You have reached the message limit for today. "
                    "Please contact our reservations team directly.",
                    "handoff",
                ),
                retry_after=3600,
            )

        s.messages_today += 1

        # Inject current_date and guest-portal context on the first turn.
        first_turn = not s.conversation_history
        if first_turn:
            context_note = (
                f"\nguest_portal_context: {json.dumps(context)}" if context else ""
            )
            send_message = f"current_date: {today}{context_note}\n{message}"
        else:
            send_message = message

        raw, s.conversation_history = await chat_async(
            user_message=send_message,
            conversation_history=s.conversation_history,
            context=context,
        )

        reply, kind = normalize(raw, FALLBACK_MESSAGE)
        self._log(s, kind, reply)

        # ── Approval gate ─────────────────────────────────────────────────────
        # The agent prompt instructs the agent to return requires_confirmation=true
        # and populate data.pending_action BEFORE calling any write tool.
        # We intercept that here and store the pending state.  The tool is NOT
        # executed until the guest sends action="confirm" on the next turn.
        if reply.get("requires_confirmation") and reply.get("status") == "confirmation_required":
            data = reply.get("data") or {}
            pending = data.get("pending_action", {}) if isinstance(data, dict) else {}
            s.pending_tool = str(pending.get("type") or "write_operation")
            s.pending_args = json.dumps(pending.get("arguments", {}))
            s.last_summary = reply.get("message")

        return ChatOutcome(200, s.session_id, reply)

    @staticmethod
    def _log(s: Session, kind: str, reply: dict):
        if kind not in (ReplyKind.VALID, ReplyKind.REPAIRED):
            print(
                f"[ChatService] session {s.session_id[:8]}: "
                f"reply_kind={kind} status={reply.get('status')}"
            )
