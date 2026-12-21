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

from backends import db, policies
from config import load_settings, server_address

DATA_DIR = Path(__file__).resolve().parent / "data"
POLICY_DIR = DATA_DIR / "policies"
DB_DIR = DATA_DIR / "database"

# Built in main(), on every server start.
database = None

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


@mcp.tool()
def get_employee(
    query: Annotated[str, Field(description="An employee ID like 'E010', or a full or partial name like 'Rachel Green'.")],
) -> list[dict]:
    """Look up NovaOps employees by ID or name: role, department, location, manager, status, systems.

    Use for questions about a person, and to resolve an employee_id before acting for someone.
    Returns a list of EVERY match; an empty list means no such employee. If more than one
    person matches, do not guess: ask the user which one they mean.
    """
    with tool_errors():
        return db.get_employee(database, query)


@mcp.tool()
def check_software_subscription(
    software: Annotated[str, Field(description="The product's system name, e.g. 'Webex', 'Salesforce', 'GitHub'.")],
) -> dict:
    """Seat limit and current usage for one NovaOps software subscription.

    Use for license and seat questions, e.g. "is Webex over its seat limit?" or "why can't
    someone get a license?". Returns seat_limit, active_seats, remaining_seats, over_limit
    (true when more seats are in use than the contract allows), renewal_date and status.
    An unknown product returns an error listing the known system names.
    """
    with tool_errors():
        return db.check_software_subscription(database, software)


@mcp.tool()
def create_access_request(
    employee_id: Annotated[str, Field(description="The employee's ID like 'E010', resolved with get_employee. Not a name.")],
    software: Annotated[str, Field(description="The product's system name, e.g. 'Webex'.")],
    justification: Annotated[str, Field(description="The business reason for the access, in the user's words.")],
    access_level: Annotated[str, Field(description="Requested access level; leave as 'standard' unless the user names one.")] = "standard",
) -> dict:
    """File an access request for an employee. It is recorded as pending_approval: access is NOT granted.

    Use ONLY when the user explicitly asks you to file or submit a request, never when they
    ask about the access process. Resolve employee_id with get_employee first; if more than
    one person matches the name, ask the user which one and do not file. After filing, tell
    the user the request ID and that it is pending approval.
    """
    with tool_errors():
        return db.create_access_request(database, employee_id, software, justification, access_level)


def main() -> None:
    global database
    settings = load_settings()
    database = db.build_database(DB_DIR / "schema.sql", DB_DIR / "seed.sql")
    host, port, path = server_address(settings["MCP_SERVER_URL"])
    mcp.run("streamable-http", host=host, port=port, streamable_http_path=path)


if __name__ == "__main__":
    main()
