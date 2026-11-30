"""
FastAPI thin API — the HTTP layer between the guest portal and the agent.
Python equivalent of Program.cs in the C# thin-api.

Endpoints:
  GET  /health     health check, no auth required
  POST /api/chat   guest message, requires x-api-key header

Run locally:
  uvicorn api:app --reload --port 8088

Docker:
  CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8088"]
"""

import os
import time
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from chat.chat_service import ChatService
from security.api_key import require_api_key
from sessions.session_store import SessionStore

_PROD_API_URL = os.getenv("PROD_API_URL", "https://vbutler-api-kq6xjl.azurewebsites.net/api/chat")
_PROD_API_KEY = os.getenv("PROD_API_KEY", "")
_STATIC_DIR   = Path(__file__).parent / "static"


# ── In-memory rate limiter ────────────────────────────────────────────────────
# One fixed window per API-key client.
# Replace with a Redis-backed counter if you run multiple workers.

class _RateLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self._limit  = limit
        self._window = window_seconds
        self._counts: dict[str, tuple[int, float]] = {}  # client -> (count, window_start)
        self._lock   = threading.Lock()

    def is_allowed(self, client: str) -> bool:
        now = time.monotonic()
        with self._lock:
            count, start = self._counts.get(client, (0, now))
            if now - start >= self._window:
                self._counts[client] = (1, now)
                return True
            if count >= self._limit:
                return False
            self._counts[client] = (count + 1, start)
            return True


_MAX_RPM = int(os.getenv("MAX_REQUESTS_PER_MINUTE", "20"))
_limiter = _RateLimiter(limit=_MAX_RPM, window_seconds=60)


# ── App lifecycle ─────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load tools and open the session store once at startup."""
    use_mock = os.getenv("USE_MOCK_AGENT", "false").lower() in ("1", "true", "yes")

    if use_mock:
        # No Azure credentials needed — mock agent serves local dev.
        from dev.mock_agent import mock_chat_async
        chat_fn = mock_chat_async
        print("[API] Mock agent active — Azure credentials not required.", flush=True)
    else:
        # Production path: discover MCP tools once, then use Foundry model.
        from agent.agent import get_all_tools
        tools = await get_all_tools()
        print(f"[API] {len(tools)} tools loaded at startup.", flush=True)
        chat_fn = None  # ChatService imports the real chat_async lazily

    db_path = os.getenv("DB_PATH", "vbutler_sessions.db")
    store   = SessionStore(db_path)
    app.state.chat = ChatService(store, chat_fn=chat_fn)
    print(f"[API] Session store ready at {db_path}", flush=True)
    yield


app = FastAPI(title="vButler Hotel Chat API", lifespan=lifespan)

from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# Serve widget assets (JS, CSS, PNGs) at /widget/...
app.mount("/widget", StaticFiles(directory=str(_STATIC_DIR / "widget")), name="widget")


# ── Request / response models ─────────────────────────────────────────────────

class ChatRequest(BaseModel):
    session_id: str            = Field(..., min_length=8, max_length=64)
    message:    Optional[str]  = Field(default="", max_length=2000)
    action:     Optional[str]  = Field(default="")
    context:    Optional[dict] = Field(default=None)  # guest-portal login/reservation payload


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
async def home():
    """Serve the Browns Hotels demo page."""
    return FileResponse(str(_STATIC_DIR / "index.html"))


@app.get("/health")
async def health():
    """Azure App Service health probe — no API key required."""
    return {"status": "ok"}


@app.post("/proxy/chat")
async def proxy_chat(request: Request):
    """
    Proxy the widget's request to the Browns Hotels production API.
    The x-api-key stays on the server — the browser never sees it.
    Accepts camelCase { sessionId, message, action } from the widget.

    Falls back to the local ChatService (mock agent) when PROD_API_KEY
    is not set, so the widget works fully during local development.
    """
    body = await request.json()

    # ── Production path ──────────────────────────────────────────────────────
    if _PROD_API_KEY:
        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                resp = await client.post(
                    _PROD_API_URL,
                    json=body,
                    headers={"x-api-key": _PROD_API_KEY, "Content-Type": "application/json"},
                )
            return Response(
                content=resp.content,
                status_code=resp.status_code,
                media_type=resp.headers.get("content-type", "application/json"),
            )
        except httpx.TimeoutException:
            return JSONResponse(
                status_code=504,
                content={"reply": {
                    "status": "error",
                    "intent": "clarification",
                    "source": "none",
                    "hotel": None,
                    "message": "The request timed out. The server may be starting up — please try again in a moment.",
                    "highlights": [],
                    "data": None,
                    "missing_fields": [],
                    "requires_confirmation": False,
                    "suggested_replies": ["Try again"],
                }},
            )

    # ── Local mock fallback ──────────────────────────────────────────────────
    # Widget sends camelCase; ChatService uses snake_case.
    session_id = body.get("sessionId") or body.get("session_id", "widget-default")
    message    = body.get("message") or ""
    action     = body.get("action") or ""
    context    = body.get("context")

    chat_svc: ChatService = request.app.state.chat
    outcome = await chat_svc.handle(
        client="widget",
        session_id=session_id,
        message=message,
        action=action,
        context=context,
    )
    return JSONResponse(
        status_code=outcome.http,
        content={"sessionId": session_id, "reply": outcome.reply},
    )


@app.post("/api/chat")
async def chat(
    body:    ChatRequest,
    request: Request,
    client:  str = Depends(require_api_key),
):
    """
    One guest turn.
    Body: { session_id, message, action }
    Returns: { session_id, reply }
    """
    if not _limiter.is_allowed(client):
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Too many requests. Please slow down."},
            headers={"Retry-After": "60"},
        )

    chat_svc: ChatService = request.app.state.chat
    outcome = await chat_svc.handle(
        client=client,
        session_id=body.session_id,
        message=body.message or "",
        action=body.action or "",
        context=body.context,
    )

    headers = {"Retry-After": str(outcome.retry_after)} if outcome.retry_after else {}
    return JSONResponse(
        status_code=outcome.http,
        content={"session_id": outcome.session_id, "reply": outcome.reply},
        headers=headers,
    )
