"""The real server's tools over the MCP protocol, in-process: no HTTP, no Bedrock.

A fake embedder stands in for Titan, so these run without credentials. The HTTP
integration tests (test_server_integration.py) cover the transport and Titan.
"""
import asyncio

import pytest
from mcp import Client

import agent
import server
from client import mcp_tools_to_bedrock, result_text, state_changing_tools
from fakes import fake_embed

TOOLS = {"list_policies", "get_policy", "search_knowledge_base", "get_employee", "check_software_subscription", "create_access_request"}


@pytest.fixture(autouse=True)
def fresh_backends():
    server.build_backends(fake_embed)


def with_client(fn):
    async def go():
        async with Client(server.mcp) as client:
            return await fn(client)
    return asyncio.run(go())


def call(name, args):
    return with_client(lambda c: c.call_tool(name, args))


def test_discovery_lists_six_tools_with_descriptions_and_schemas():
    tools = with_client(lambda c: c.list_tools()).tools
    assert {tool.name for tool in tools} == TOOLS
    for tool in tools:
        assert len(tool.description) > 80, f"{tool.name} needs a routing description"
        assert tool.input_schema["type"] == "object"
        assert all("description" in prop for prop in tool.input_schema.get("properties", {}).values())


@pytest.mark.parametrize(
    "name, args",
    [
        ("get_policy", {}),
        ("get_policy", {"name": 42}),
        ("get_employee", {"query": ["Daniel"]}),
        ("search_knowledge_base", {"query": "vpn", "top_k": "many"}),
        ("create_access_request", {"employee_id": "E010", "software": "Webex"}),
    ],
    ids=["missing", "wrong-type", "list-not-string", "bad-top-k", "missing-justification"],
)
def test_schema_violations_are_error_results(name, args):
    assert call(name, args).is_error


@pytest.mark.parametrize(
    "name, args, hint",
    [
        ("get_policy", {"name": "vacation_policy"}, "list_policies"),
        ("check_software_subscription", {"software": "Zoom"}, "Known systems"),
        ("create_access_request", {"employee_id": "E999", "software": "Webex", "justification": "x"}, "get_employee"),
        ("no_such_tool", {}, "Unknown tool"),
    ],
    ids=["unknown-policy", "unknown-software", "unknown-employee", "unknown-tool"],
)
def test_tool_failures_are_error_results_with_a_hint(name, args, hint):
    result = call(name, args)
    assert result.is_error
    assert hint in result_text(result)


def test_duplicate_first_name_returns_both_employees():
    text = result_text(call("get_employee", {"query": "Daniel"}))
    assert "E002" in text and "E017" in text


def test_write_returns_pending_status():
    result = call("create_access_request", {"employee_id": "E010", "software": "Webex", "justification": "Customer calls."})
    assert '"status": "pending_approval"' in result_text(result)


def test_search_returns_cited_chunks():
    text = result_text(call("search_knowledge_base", {"query": "reset my mfa in okta"}))
    assert '"source"' in text and '"score"' in text


# --- the agent loop against the real server, with only the model faked -------------

def scripted(*replies):
    seen = []

    def converse(messages, tool_config):
        seen.append({"messages": list(messages), "tool_config": tool_config})
        return {"output": {"message": {"role": "assistant", "content": replies[len(seen) - 1]}}}

    converse.seen = seen
    return converse


def use(name, args, use_id):
    return [{"toolUse": {"toolUseId": use_id, "name": name, "input": args}}]


def run_agent(converse, question):
    async def go():
        async with Client(server.mcp) as mcp:
            tool_config = mcp_tools_to_bedrock((await mcp.list_tools()).tools)
            return await agent.run_turn(mcp, tool_config, converse, question)
    return asyncio.run(go())


def test_agent_recovers_from_a_tool_error_over_mcp():
    converse = scripted(
        use("get_policy", {"name": "remote work"}, "u1"),
        use("list_policies", {}, "u2"),
        use("get_policy", {"name": "remote_work_policy"}, "u3"),
        [{"text": "Use MFA and the VPN on public Wi-Fi."}],
    )
    result = run_agent(converse, "How do I work from home securely?")

    first_result = converse.seen[1]["messages"][-1]["content"][0]["toolResult"]
    assert first_result["status"] == "error"
    assert [step["name"] for step in result.trajectory] == ["get_policy", "list_policies", "get_policy"]
    assert "Working securely from home" in result.tool_results[2]
    assert result.answer == "Use MFA and the VPN on public Wi-Fi."


def test_agent_sends_the_discovered_tools_to_the_model():
    converse = scripted([{"text": "You're welcome!"}])
    result = run_agent(converse, "thanks!")
    sent = {spec["toolSpec"]["name"] for spec in converse.seen[0]["tool_config"]["tools"]}
    assert sent == TOOLS
    assert result.trajectory == []


# --- the confirmation gate, end to end against the real server ----------------------

def test_server_marks_only_the_write_as_state_changing():
    tools = with_client(lambda c: c.list_tools()).tools
    assert state_changing_tools(tools) == {"create_access_request"}


def run_gated_agent(converse, question, confirm):
    async def go():
        async with Client(server.mcp) as mcp:
            tools = (await mcp.list_tools()).tools
            return await agent.run_turn(mcp, mcp_tools_to_bedrock(tools), converse, question,
                                        gated=state_changing_tools(tools), confirm=confirm)
    return asyncio.run(go())


def pending_requests():
    return server.database.execute("SELECT COUNT(*) FROM access_requests WHERE status = 'pending_approval'").fetchone()[0]


WRITE = {"employee_id": "E010", "software": "Webex", "justification": "Customer calls."}


def test_declined_write_inserts_nothing():
    before = pending_requests()
    converse = scripted(use("create_access_request", WRITE, "u1"), [{"text": "Not filed. I can file it if you ask."}])
    result = run_gated_agent(converse, "Webex says I'm not licensed", confirm=lambda n, a: False)
    assert pending_requests() == before
    assert "declined" in result.tool_results[0]


def test_approved_write_inserts_one_pending_request():
    before = pending_requests()
    converse = scripted(use("create_access_request", WRITE, "u1"), [{"text": "Filed AR005, pending approval."}])
    run_gated_agent(converse, "Please file a Webex request for E010", confirm=lambda n, a: True)
    assert pending_requests() == before + 1
