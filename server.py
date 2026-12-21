"""NovaOps MCP server: declares the tools and delegates to the backends.

Each tool's name, description and input schema come from the function itself
(name, docstring, signature), so there is no hand-written JSON to drift. The
docstrings are routing instructions: the model picks tools from these words alone.
"""
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backends import policies
from config import load_settings, server_address

DATA_DIR = Path(__file__).resolve().parent / "data"
POLICY_DIR = DATA_DIR / "policies"

mcp = MCPServer("novaops")


@contextmanager
def tool_errors():
    # A plain exception reaches the client as a bare "Error executing tool X";
    # ToolError carries our message, so the model can read it and recover.
    try:
        yield
    except (LookupError, ValueError) as exc:
        raise ToolError(str(exc).strip("'\"")) from exc


@mcp.tool()
def list_policies() -> list[str]:
    """List the names of all NovaOps company policies (HR, IT and security, procurement).

    Call this first for any question about company rules or requirements, then pass the
    matching name to get_policy. Not for how-to or troubleshooting steps.
    """
    return policies.list_policies(POLICY_DIR)


@mcp.tool()
def get_policy(
    name: Annotated[str, Field(description="A policy name from list_policies, e.g. 'remote_work_policy'.")],
) -> dict:
    """Return the full text of one NovaOps company policy: its rules, requirements and what is allowed.

    Use for "what is the rule / policy on ..." questions. Call list_policies first to get the
    exact name. An unknown name returns an error listing what to do next.
    """
    with tool_errors():
        return policies.get_policy(POLICY_DIR, name)


def main() -> None:
    settings = load_settings()
    host, port, path = server_address(settings["MCP_SERVER_URL"])
    mcp.run("streamable-http", host=host, port=port, streamable_http_path=path)


if __name__ == "__main__":
    main()
