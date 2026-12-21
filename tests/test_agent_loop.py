"""The Converse loop with a fake model and a fake MCP client: no Bedrock, no server."""
import asyncio

from mcp.types import CallToolResult, TextContent

import agent


class FakeMCP:
    def __init__(self, results):
        self.results, self.calls = results, []

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        return self.results[name]


def tool_use(name, args, use_id="u1"):
    return {"output": {"message": {"role": "assistant", "content": [{"toolUse": {"toolUseId": use_id, "name": name, "input": args}}]}}}


def text(answer):
    return {"output": {"message": {"role": "assistant", "content": [{"text": answer}]}}}


def scripted(*replies):
    seen = []

    def converse(messages, tool_config):
        seen.append([m for m in messages])
        return replies[len(seen) - 1]

    converse.seen = seen
    return converse


def run(mcp, converse, question="q"):
    return asyncio.run(agent.run_turn(mcp, {"tools": []}, converse, question))


def test_tool_call_goes_over_mcp_and_is_recorded():
    mcp = FakeMCP({"list_policies": CallToolResult(content=[], structured_content={"result": ["remote_work_policy"]})})
    result = run(mcp, scripted(tool_use("list_policies", {}), text("Use the remote work policy.")))
    assert mcp.calls == [("list_policies", {})]
    assert result.trajectory == [{"name": "list_policies", "input": {}}]
    assert "remote_work_policy" in result.tool_results[0]
    assert result.answer == "Use the remote work policy."


def test_tool_error_goes_back_to_the_model_as_an_error_result():
    error = CallToolResult(content=[TextContent(type="text", text="No policy named 'x'.")], is_error=True)
    converse = scripted(tool_use("get_policy", {"name": "x"}), text("Sorry, no such policy."))
    result = run(FakeMCP({"get_policy": error}), converse)
    tool_result = converse.seen[1][-1]["content"][0]["toolResult"]
    assert tool_result["status"] == "error"
    assert result.answer == "Sorry, no such policy."


def test_loop_stops_at_the_round_limit_and_keeps_the_trajectory():
    mcp = FakeMCP({"list_policies": CallToolResult(content=[], structured_content={"result": []})})
    converse = scripted(*[tool_use("list_policies", {}) for _ in range(agent.MAX_TOOL_ROUNDS)])
    result = run(mcp, converse)
    assert result.answer == agent.LIMIT_MESSAGE
    assert len(result.trajectory) == agent.MAX_TOOL_ROUNDS


def test_no_tool_call_means_a_direct_answer():
    result = run(FakeMCP({}), scripted(text("You're welcome!")))
    assert result.trajectory == [] and result.answer == "You're welcome!"


def test_round_limit_ends_on_an_assistant_turn_so_follow_ups_work():
    mcp = FakeMCP({"list_policies": CallToolResult(content=[], structured_content={"result": []})})
    converse = scripted(*[tool_use("list_policies", {}) for _ in range(agent.MAX_TOOL_ROUNDS)])
    result = run(mcp, converse)
    assert result.messages[-1] == {"role": "assistant", "content": [{"text": agent.LIMIT_MESSAGE}]}
