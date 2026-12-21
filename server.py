"""NovaOps MCP server: declares the tools and delegates to the backends.

Each tool's name, description and input schema come from the function itself
(name, docstring, signature), so there is no hand-written JSON to drift. The
docstrings are routing instructions: the model picks tools from these words alone.
"""
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import boto3

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from backends import db, policies, rag
from config import load_settings, server_address

DATA_DIR = Path(__file__).resolve().parent / "data"
POLICY_DIR = DATA_DIR / "policies"
DB_DIR = DATA_DIR / "database"
KB_DIR = DATA_DIR / "it_kb"

# Both built by build_backends() on every server start.
database = None
knowledge_base = None

mcp = MCPServer("novaops")

# Standard MCP hints. Clients gate any tool not marked read-only (the spec's default for a
# tool without annotations), so the write needs the requester's confirmation before it runs.
READ_ONLY = ToolAnnotations(read_only_hint=True)
STATE_CHANGING = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False)


@contextmanager
def tool_errors():
    # A plain exception reaches the client as a bare "Error executing tool X";
    # ToolError carries our message, so the model can read it and recover.
    try:
        yield
    except (LookupError, ValueError) as exc:
        raise ToolError(str(exc).strip("'\"")) from exc


@mcp.tool(annotations=READ_ONLY)
def search_knowledge_base(
    query: Annotated[str, Field(description="The problem or task in plain words, e.g. 'reset my MFA' or 'Webex says not licensed'.")],
    top_k: Annotated[int, Field(ge=1, le=10, description="How many chunks to return.")] = 3,
) -> list[dict]:
    """Search the NovaOps IT knowledge base for how-to and troubleshooting steps.

    Use for "how do I ..." questions, resets (password, MFA), can't log in or access a tool,
    setup and onboarding of a system, and error messages. Call it even when the problem is
    vague ("I can't get into one of my tools"): search with the user's own words first, and
    pass top_k=8 when no tool or error is named, so the results cover several systems. Returns the most relevant article
    chunks, best first, each with its source file, title, section, text and similarity score.
    Cite the source. For company rules and requirements, use the policy tools instead.
    """
    with tool_errors():
        return knowledge_base.search(query, top_k)


@mcp.tool(annotations=READ_ONLY)
def list_policies() -> list[str]:
    """List the names of all NovaOps company policies (HR, IT and security, procurement).

    Call this first for any question about company rules or requirements, then pass the
    matching name to get_policy. Not for how-to or troubleshooting steps.
    """
    return policies.list_policies(POLICY_DIR)


@mcp.tool(annotations=READ_ONLY)
def get_policy(
    name: Annotated[str, Field(description="A policy name from list_policies, e.g. 'remote_work_policy'.")],
) -> dict:
    """Return the full text of one NovaOps company policy: its rules, requirements and what is allowed.

    Use for "what is the rule / policy on ..." questions. Call list_policies first to get the
    exact name. An unknown name returns an error listing what to do next.
    """
    with tool_errors():
        return policies.get_policy(POLICY_DIR, name)


@mcp.tool(annotations=READ_ONLY)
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


@mcp.tool(annotations=READ_ONLY)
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


@mcp.tool(annotations=STATE_CHANGING)
def create_access_request(
    employee_id: Annotated[str, Field(description="The employee's ID like 'E010', resolved with get_employee. Not a name.")],
    software: Annotated[str, Field(description="The product's system name, e.g. 'Webex'.")],
    justification: Annotated[str, Field(description="The business reason for the access, in the user's words.")],
    access_level: Annotated[str, Field(description="Requested access level; leave as 'standard' unless the user names one.")] = "standard",
) -> dict:
    """File an access request for an employee. It is recorded as pending_approval: access is NOT granted.

    Use ONLY when the user's own message explicitly asks you to file or submit a request.
    Never file on your own initiative: when the user describes a problem, asks for help or
    asks about the access process, explain and OFFER to file instead, even if the seat check
    or the policies suggest a request is needed. Resolve employee_id with get_employee first;
    if more than one person matches the name, ask the user which one and do not file. After
    filing, tell the user the request ID and that it is pending approval.
    """
    with tool_errors():
        return db.create_access_request(database, employee_id, software, justification, access_level)


def build_backends(embed: rag.Embedder) -> None:
    """Fresh database and knowledge-base index. Tests pass a fake embedder."""
    global database, knowledge_base
    database = db.build_database(DB_DIR / "schema.sql", DB_DIR / "seed.sql")
    knowledge_base = rag.KnowledgeBase.from_folder(KB_DIR, embed)


def main() -> None:
    settings = load_settings()
    bedrock = boto3.client("bedrock-runtime", region_name=settings["AWS_REGION"])
    try:
        build_backends(rag.make_titan_embedder(bedrock, settings["BEDROCK_EMBEDDING_MODEL_ID"]))
    except Exception as exc:  # botocore errors: bad credentials, no model access, wrong region
        raise SystemExit(
            f"Couldn't build the knowledge-base index with Titan: {exc}\n"
            "Check the AWS_* values and BEDROCK_EMBEDDING_MODEL_ID in .env."
        ) from exc
    print(f"Knowledge base ready: {len(knowledge_base)} chunks indexed.")
    host, port, path = server_address(settings["MCP_SERVER_URL"])
    mcp.run("streamable-http", host=host, port=port, streamable_http_path=path)


if __name__ == "__main__":
    main()
