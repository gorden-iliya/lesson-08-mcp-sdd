"""MCP client side: connect to the server, and the ONE MCP -> Bedrock seam.

mcp_tools_to_bedrock and mcp_result_to_bedrock are the only Bedrock-specific code in
the agent. Swapping model providers means rewriting these two functions.
"""
import json
from contextlib import AsyncExitStack, asynccontextmanager
from typing import AsyncIterator

from mcp import Client
from mcp.types import CallToolResult, Tool


class ServerUnreachable(SystemExit):
    """Raised when the MCP server can't be reached; exits with a readable message."""


@asynccontextmanager
async def connect(url: str) -> AsyncIterator[Client]:
    async with AsyncExitStack() as stack:
        try:
            client = await stack.enter_async_context(Client(url))
        except Exception as exc:  # the SDK raises an ExceptionGroup, not a ConnectionError
            raise ServerUnreachable(
                f"Can't reach the MCP server at {url}. Start it first: python server.py"
            ) from exc
        yield client


def result_text(result: CallToolResult) -> str:
    """The tool result as one text, for the model and for the eval's judges."""
    # A list result arrives as one content block per item (none at all when empty),
    # so prefer the structured value, which keeps the list whole.
    structured = result.structured_content
    if structured is not None:
        value = structured["result"] if set(structured) == {"result"} else structured
        return value if isinstance(value, str) else json.dumps(value, indent=2)
    return "\n".join(block.text for block in result.content if block.type == "text")


def state_changing_tools(tools: list[Tool]) -> set[str]:
    """Tools the server did NOT mark read-only. Per the MCP spec, a tool without annotations
    may change state, so it is gated too. Hints come from the server, not a hard-coded list."""
    return {tool.name for tool in tools if not (tool.annotations and tool.annotations.read_only_hint)}


def mcp_tools_to_bedrock(tools: list[Tool]) -> dict:
    """Discovered MCP tools -> Bedrock Converse toolConfig."""
    return {
        "tools": [
            {
                "toolSpec": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "inputSchema": {"json": tool.input_schema},
                }
            }
            for tool in tools
        ]
    }


def mcp_result_to_bedrock(tool_use_id: str, result: CallToolResult) -> dict:
    """An MCP call result -> a Bedrock toolResult block; errors stay results, never exceptions."""
    return {
        "toolResult": {
            "toolUseId": tool_use_id,
            "content": [{"text": result_text(result)}],
            "status": "error" if result.is_error else "success",
        }
    }
