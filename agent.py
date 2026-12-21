"""NovaOps agent: discovers the server's tools over MCP and runs a Bedrock Converse loop.

It imports nothing from the server and hard-codes no tool list: point MCP_SERVER_URL at
another MCP server and it uses whatever tools that server offers.

    python agent.py "How do I work from home securely?"   # one-shot, fresh conversation
    python agent.py                                         # REPL that remembers earlier turns
"""
import asyncio
import json
import sys
from dataclasses import dataclass, field
from typing import Callable

from mcp.types import CallToolResult, TextContent

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from client import connect, mcp_result_to_bedrock, mcp_tools_to_bedrock, result_text, state_changing_tools
from config import load_settings

MAX_TOOL_ROUNDS = 8
LIMIT_MESSAGE = (
    "I couldn't finish answering within the allowed number of tool calls. "
    "Please try rephrasing or narrowing the question."
)

SYSTEM_PROMPT = """You are the NovaOps internal assistant for IT, policy and people questions.
- Answer facts only from the tool results. Never use outside knowledge, and never invent IDs, names or numbers.
- If the tools return nothing relevant, reply: "I was unable to find information related to the question: <the question>".
- For small talk (greetings, thanks), reply politely and briefly without calling any tool.
- For a login, access or troubleshooting problem, search the knowledge base first and answer from what it returns, even when the request is vague. Ask for details (which tool, which error) only after giving those steps.
- If a lookup matches more than one person, ask the user which one they mean. Don't guess, and don't act for any of them.
- File an access request only when the user explicitly asks you to file one. A question about the process is answered, not filed.
- After filing, say the request is pending approval and give its ID. Never say access was granted.
- For a question about company rules or requirements, call list_policies first, then get_policy with the matching name.
- If a tool returns an error, read the message and recover (for example, list the valid names and retry)."""


class ModelCallFailed(SystemExit):
    """A Bedrock call failed (bad credentials, model access, throttling); exits with a readable message."""


Confirm = Callable[[str, dict], bool]  # (tool name, arguments) -> did the person allow it?

DECLINED = (
    "The user declined this action, so nothing was done. Do not retry it. "
    "Tell the user it was not done and that you can do it if they ask."
)


def deny_all(name: str, args: dict) -> bool:
    return False


def approve_all(name: str, args: dict) -> bool:
    """For the eval: the trajectory still records every attempted write."""
    return True


def ask_on_terminal(name: str, args: dict) -> bool:
    """Show the exact call and ask the person at the terminal. Anything but y/yes declines."""
    if not sys.stdin.isatty():
        return False
    details = "\n".join(f"    {key}: {value}" for key, value in args.items())
    print(f"\nThe assistant wants to run {name}, which changes company records:\n{details}", file=sys.stderr)
    try:
        return input("Allow it? [y/N] ").strip().lower() in {"y", "yes"}
    except (EOFError, KeyboardInterrupt):
        return False


@dataclass
class AgentResult:
    answer: str
    trajectory: list[dict] = field(default_factory=list)   # every tool call as {name, input}, in order
    tool_results: list[str] = field(default_factory=list)  # each call's result text, aligned with trajectory
    messages: list[dict] = field(default_factory=list)     # the full conversation, for follow-up turns


def make_converse(settings: dict[str, str]) -> Callable[[list[dict], dict], dict]:
    """The one Bedrock Converse call, bound to the configured model and region."""
    bedrock = boto3.client("bedrock-runtime", region_name=settings["AWS_REGION"])

    def converse(messages: list[dict], tool_config: dict) -> dict:
        return bedrock.converse(
            modelId=settings["BEDROCK_MODEL_ID"],
            system=[{"text": SYSTEM_PROMPT}],
            messages=messages,
            toolConfig=tool_config,
            inferenceConfig={"temperature": 0.0},
        )

    return converse


async def run_turn(
    mcp, tool_config: dict, converse, question: str, history: list[dict] | None = None,
    gated: set[str] = frozenset(), confirm: Confirm = deny_all,
) -> AgentResult:
    """One user turn: loop model -> MCP tool calls -> model until it answers or hits the round limit.

    A call to a gated (state-changing) tool runs only if `confirm` allows it; otherwise the
    model gets a declined result. The attempt is recorded in the trajectory either way.
    """
    messages = list(history or []) + [{"role": "user", "content": [{"text": question}]}]
    result = AgentResult(answer="", messages=messages)
    for _ in range(MAX_TOOL_ROUNDS):
        reply = converse(messages, tool_config)["output"]["message"]
        messages.append(reply)
        tool_uses = [block["toolUse"] for block in reply["content"] if "toolUse" in block]
        if not tool_uses:
            result.answer = "\n".join(block["text"] for block in reply["content"] if "text" in block).strip()
            return result
        tool_results = []
        for use in tool_uses:
            result.trajectory.append({"name": use["name"], "input": use["input"]})
            if use["name"] in gated and not confirm(use["name"], use["input"]):
                call = CallToolResult(content=[TextContent(type="text", text=DECLINED)], is_error=True)
            else:
                call = await mcp.call_tool(use["name"], use["input"])
            result.tool_results.append(f"{use['name']}({json.dumps(use['input'])}):\n{result_text(call)}")
            tool_results.append(mcp_result_to_bedrock(use["toolUseId"], call))
        messages.append({"role": "user", "content": tool_results})
    # End on an assistant turn, so a follow-up question doesn't send two user messages in a row.
    messages.append({"role": "assistant", "content": [{"text": LIMIT_MESSAGE}]})
    result.answer = LIMIT_MESSAGE
    return result


async def ask(
    question: str, history: list[dict] | None = None, settings: dict[str, str] | None = None,
    confirm: Confirm = deny_all,
) -> AgentResult:
    """Connect, discover the tools, and answer one question. The CLI and the eval both call this.

    State-changing tools need `confirm` to allow each call; by default every one is declined.
    """
    settings = settings or load_settings()
    async with connect(settings["MCP_SERVER_URL"]) as mcp:
        tools = (await mcp.list_tools()).tools
        tool_config = mcp_tools_to_bedrock(tools)
        try:
            return await run_turn(
                mcp, tool_config, make_converse(settings), question, history, state_changing_tools(tools), confirm
            )
        except (ClientError, BotoCoreError) as exc:
            # Raised outside the MCP client block below: inside it, the SDK's task group
            # would wrap the error in an ExceptionGroup traceback.
            failure = exc
    raise ModelCallFailed(f"Bedrock call failed: {failure}\nCheck the AWS_* values and BEDROCK_MODEL_ID in .env.")


def print_result(result: AgentResult, out=sys.stdout) -> None:
    for step in result.trajectory:
        print(f"  -> {step['name']}({json.dumps(step['input'])})", file=sys.stderr)
    print(result.answer, file=out)


EXIT_WORDS = {"exit", "quit"}


async def _ask_with_terminal_confirm(question: str, history: list[dict]) -> AgentResult:
    return await ask(question, history, confirm=ask_on_terminal)


async def repl(answer=_ask_with_terminal_confirm, read=input, out=sys.stdout) -> None:
    """Chat until 'exit', 'quit', Ctrl-D or Ctrl-C; each turn sees the whole conversation."""
    print("NovaOps assistant. Ask a question, or type 'exit' to leave.", file=out)
    history: list[dict] = []
    while True:
        try:
            question = read("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print(file=out)
            return
        if question.lower() in EXIT_WORDS:
            return
        if not question:
            continue
        result = await answer(question, history)
        history = result.messages
        print_result(result, out)


def main() -> None:
    if len(sys.argv) > 1:
        print_result(asyncio.run(ask(" ".join(sys.argv[1:]), confirm=ask_on_terminal)))
    else:
        load_settings()  # fail fast on missing configuration, before the first prompt
        asyncio.run(repl())


if __name__ == "__main__":
    main()
