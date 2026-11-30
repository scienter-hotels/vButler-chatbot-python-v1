import os
import httpx
from pathlib import Path
from dotenv import load_dotenv
from typing import Dict, Any, List

load_dotenv(Path(__file__).parent.parent / ".env")

class AzureMCPClient:
    def __init__(self):
        base = os.getenv("MCP_SERVER_URL", "https://login.inspire.destinity.lk/vbutler-mcp").rstrip("/")
        self.base_url = base
        # FastMCP Streamable HTTP endpoint sits at /mcp within the base path.
        # When the server is proxied at /mcp, the actual POST target is base/mcp.
        self.endpoint = f"{base}/mcp"
        self.api_key = os.getenv("MCP_API_KEY", "LQ7gHPFSTJuQsulfuRwQPajyPF2xO8ZdlAI5dBOmUhHp")
        self.protocol_version = "2025-06-18"
        self.initialized = False

    def _get_headers(self, include_protocol: bool = False) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "X-API-Key": self.api_key
        }
        if include_protocol:
            headers["MCP-Protocol-Version"] = self.protocol_version
        return headers

    async def initialize(self):
        """Step 1: Initialize MCP Session"""
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": self.protocol_version,
                "capabilities": {},
                "clientInfo": {
                    "name": "vbutler-guest-agent",
                    "version": "1.0.0"
                }
            }
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(self.endpoint, json=payload, headers=self._get_headers(include_protocol=False))
            response.raise_for_status()

            data = response.json() if "application/json" in response.headers.get("content-type", "") else self._parse_sse(response.text)
            if "result" in data and "protocolVersion" in data["result"]:
                self.protocol_version = data["result"]["protocolVersion"]

            self.initialized = True

        # Step 2: Send Initialized Notification (returns HTTP 202 Accepted)
        notif_payload = {
            "jsonrpc": "2.0",
            "method": "notifications/initialized"
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            await client.post(self.endpoint, json=notif_payload, headers=self._get_headers(include_protocol=True))

    def _parse_sse(self, text: str) -> dict:
        import json
        for line in text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        return json.loads(text)

    async def list_tools(self) -> List[Dict[str, Any]]:
        """Step 3: Discover Tools via tools/list"""
        if not self.initialized:
            await self.initialize()

        payload = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {}
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(self.endpoint, json=payload, headers=self._get_headers(include_protocol=True))
            response.raise_for_status()
            data = response.json() if "application/json" in response.headers.get("content-type", "") else self._parse_sse(response.text)
            return data.get("result", {}).get("tools", [])

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        """Step 4: Call a Tool via tools/call (accepts propertyId, reservationHeaderId, userMessage)"""
        if not self.initialized:
            await self.initialize()

        payload = {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments
            }
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(self.endpoint, json=payload, headers=self._get_headers(include_protocol=True))
            response.raise_for_status()
            data = response.json() if "application/json" in response.headers.get("content-type", "") else self._parse_sse(response.text)
            
            # Extract shared JSON response envelope text from content block
            content_blocks = data.get("result", {}).get("content", [])
            for block in content_blocks:
                if block.get("type") == "text":
                    return block.get("text")
            return str(data)