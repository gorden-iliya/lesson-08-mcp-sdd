# CLAUDE.md — build conventions

- The provided eval scorers — `eval/checks.py` and `eval/judges.py` — are a fixed dependency: import and call them; never edit or reimplement them.
- Load all configuration from the environment via `load_dotenv(find_dotenv())`; never hard-code a value. Before running, confirm every required variable is set, and if one is missing, STOP and ask rather than guess or default. Required: `AWS_REGION`, `BEDROCK_MODEL_ID`, `BEDROCK_EMBEDDING_MODEL_ID`, `MCP_SERVER_URL`. AWS credentials come from the local `~/.aws` profile (optionally chosen with `AWS_PROFILE`), not from `.env`; startup checks that boto3 finds some. (No `.env.example` ships here — bring the `.env` you used elsewhere in this course.)
- Make every LLM call through boto3 Bedrock Converse, and keep each call in one small function so the provider stays swappable.
- When you need structured output from a model, force a tool call instead of parsing prose.
- Comment only non-obvious AI/SDK decisions; leave self-evident code uncommented.
- The spec is `DEV_PRD.md` (GitHub issue #1); work is sliced into issues #2–#11, one branch each (`issue-N-...`).

## MCP Python SDK v2 (installed: mcp 2.3.0) — verified facts

- Server: `from mcp.server.mcpserver import MCPServer`; register with `@mcp.tool()`; serve with `mcp.run("streamable-http", host=..., port=..., streamable_http_path="/mcp")`. `mcp.server.fastmcp` no longer exists.
- Tool name = function name, description = docstring, input schema = generated from the signature and type hints (defaults are reflected, e.g. `top_k: int = 3` → optional).
- Client: `from mcp import Client`; `async with Client("http://host:port/mcp") as c:` then `await c.list_tools()` (→ `.tools`, each with `name`, `description`, `input_schema`) and `await c.call_tool(name, args)`.
- `CallToolResult` fields are snake_case: `content`, `structured_content`, `is_error`.
- A missing or wrongly typed argument is rejected before the function runs and comes back as `is_error=True` with the validation message — no exception on the client.
- Raise `mcp.server.mcpserver.exceptions.ToolError(msg)` for tool-level failures: the client sees `is_error=True` and `msg`. A plain `ValueError` is also `is_error=True`, but its message is hidden ("Error executing tool X"), so the model can't recover from it.
- A tool returning a **list** yields one `TextContent` block per item (an empty list → no blocks) plus `structured_content={"result": [...]}`. A dict yields one JSON text block. The seam must join all text blocks, and treat no blocks as an empty result.
- An unreachable server makes `Client.__aenter__` raise an `ExceptionGroup`, not a plain `ConnectionError`: catch it and exit with a clear message.
