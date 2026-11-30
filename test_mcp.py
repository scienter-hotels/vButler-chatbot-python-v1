"""Quick test: verify MCP endpoint connection and tool discovery."""
import asyncio
import sys
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

sys.path.insert(0, str(Path(__file__).parent))
from mcp_server.mcp_client import AzureMCPClient


async def main():
    client = AzureMCPClient()
    print(f"MCP endpoint : {client.endpoint}")
    print(f"API key      : {client.api_key[:8]}...{client.api_key[-4:] if client.api_key else '(empty!)'}\n")

    print("Step 1: Initializing...")
    try:
        await client.initialize()
        print("  OK — session initialized\n")
    except Exception as e:
        print(f"  FAILED: {type(e).__name__}: {e}\n")
        return

    print("Step 2: Listing tools...")
    try:
        tools = await client.list_tools()
        if tools:
            print(f"  OK — {len(tools)} tools found:")
            for t in tools:
                name = t.get("name") if isinstance(t, dict) else getattr(t, "name", t)
                print(f"    • {name}")
        else:
            print("  WARNING: No tools returned (empty list)")
    except Exception as e:
        print(f"  FAILED: {type(e).__name__}: {e}")


if __name__ == "__main__":
    asyncio.run(main())
