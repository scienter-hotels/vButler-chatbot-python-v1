"""Foundry hosted-agent entrypoint: serves the vButler agent on port 8088."""
import asyncio

from agent_framework import Agent
from agent_framework_foundry_hosting import ResponsesHostServer

from agent.agent import client, get_all_tools
from agent.prompts import SYSTEM_PROMPT


async def main():
    tools = await get_all_tools()
    tool_names = [getattr(t, "name", getattr(t, "__name__", str(t))) for t in tools]
    print(f"[STARTUP] Loaded {len(tools)} tools: {tool_names}", flush=True)

    agent = Agent(
        client=client,
        instructions=SYSTEM_PROMPT,
        tools=tools,
        # Conversation history is managed by the hosting infrastructure.
        default_options={"store": False},
    )

    await ResponsesHostServer(agent).run_async()


if __name__ == "__main__":
    asyncio.run(main())
