"""A bare MCP client against the real server: the grader's checks 2a and 2c."""
import asyncio

import pytest
from mcp import Client

from client import result_text

pytestmark = pytest.mark.integration


def call(url, coro_fn):
    async def go():
        async with Client(url) as client:
            return await coro_fn(client)
    return asyncio.run(go())


def test_all_six_tools_are_discovered_with_descriptions_and_schemas(server_url):
    tools = call(server_url, lambda c: c.list_tools()).tools
    by_name = {tool.name: tool for tool in tools}
    assert {"list_policies", "get_policy", "search_knowledge_base", "get_employee", "check_software_subscription", "create_access_request"} == set(by_name)
    for tool in tools:
        assert tool.description.strip()
        assert tool.input_schema["type"] == "object"
    assert by_name["get_policy"].input_schema["required"] == ["name"]


def test_policy_fetch_over_mcp(server_url):
    result = call(server_url, lambda c: c.call_tool("get_policy", {"name": "Remote_Work_Policy.md"}))
    assert not result.is_error
    assert "Working securely from home" in result_text(result)


def test_list_policies_over_mcp_returns_all_names(server_url):
    result = call(server_url, lambda c: c.call_tool("list_policies", {}))
    assert not result.is_error
    assert "remote_work_policy" in result_text(result)


@pytest.mark.parametrize("args", [{}, {"name": 42}], ids=["missing-argument", "wrong-type"])
def test_bad_arguments_come_back_as_error_results(server_url, args):
    result = call(server_url, lambda c: c.call_tool("get_policy", args))
    assert result.is_error


def test_unknown_policy_is_an_error_result_with_a_recovery_hint(server_url):
    result = call(server_url, lambda c: c.call_tool("get_policy", {"name": "vacation_policy"}))
    assert result.is_error
    assert "list_policies" in result_text(result)


def test_duplicate_first_name_returns_every_match_over_mcp(server_url):
    result = call(server_url, lambda c: c.call_tool("get_employee", {"query": "Daniel"}))
    assert not result.is_error
    text = result_text(result)
    assert "E002" in text and "E017" in text


def test_employee_lookup_by_id_over_mcp(server_url):
    result = call(server_url, lambda c: c.call_tool("get_employee", {"query": "E010"}))
    assert "Rachel Stein" in result_text(result)


def test_unknown_employee_is_an_empty_list_not_an_error(server_url):
    result = call(server_url, lambda c: c.call_tool("get_employee", {"query": "Zelda Nobody"}))
    assert not result.is_error
    assert result_text(result) == "[]"


def test_seat_check_over_mcp(server_url):
    result = call(server_url, lambda c: c.call_tool("check_software_subscription", {"software": "webex"}))
    assert not result.is_error
    assert '"over_limit": true' in result_text(result)


def test_unknown_software_is_an_error_result_over_mcp(server_url):
    result = call(server_url, lambda c: c.call_tool("check_software_subscription", {"software": "Zoom"}))
    assert result.is_error
    assert "Webex" in result_text(result)


def test_write_tool_returns_pending_not_granted_over_mcp(server_url):
    args = {"employee_id": "E010", "software": "Webex", "justification": "Customer calls."}
    result = call(server_url, lambda c: c.call_tool("create_access_request", args))
    assert not result.is_error
    assert '"status": "pending_approval"' in result_text(result)


def test_write_tool_requires_a_justification_argument(server_url):
    result = call(server_url, lambda c: c.call_tool("create_access_request", {"employee_id": "E010", "software": "Webex"}))
    assert result.is_error


def test_write_tool_rejects_unknown_employee_over_mcp(server_url):
    args = {"employee_id": "E999", "software": "Webex", "justification": "x"}
    result = call(server_url, lambda c: c.call_tool("create_access_request", args))
    assert result.is_error
    assert "nothing was filed" in result_text(result)


def test_knowledge_base_search_over_mcp(server_url):
    result = call(server_url, lambda c: c.call_tool("search_knowledge_base", {"query": "How do I reset my MFA?"}))
    assert not result.is_error
    text = result_text(result)
    assert "mfa_reset.md" in text
    assert '"score"' in text


def test_knowledge_base_top_k_is_validated_by_the_schema(server_url):
    result = call(server_url, lambda c: c.call_tool("search_knowledge_base", {"query": "vpn", "top_k": 0}))
    assert result.is_error
