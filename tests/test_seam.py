from mcp.types import CallToolResult, TextContent, Tool, ToolAnnotations

from client import mcp_result_to_bedrock, mcp_tools_to_bedrock, result_text, state_changing_tools

SCHEMA = {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}


def test_tool_becomes_exact_bedrock_toolspec_envelope():
    tool = Tool(name="get_policy", description="Full text of one policy.", input_schema=SCHEMA)
    assert mcp_tools_to_bedrock([tool]) == {
        "tools": [{"toolSpec": {"name": "get_policy", "description": "Full text of one policy.", "inputSchema": {"json": SCHEMA}}}]
    }


def test_error_result_becomes_error_tool_result():
    result = CallToolResult(content=[TextContent(type="text", text="No policy named 'x'.")], is_error=True)
    assert mcp_result_to_bedrock("t1", result) == {
        "toolResult": {"toolUseId": "t1", "content": [{"text": "No policy named 'x'."}], "status": "error"}
    }


def test_success_result_becomes_success_tool_result():
    result = CallToolResult(content=[TextContent(type="text", text='{"name": "a"}')])
    assert mcp_result_to_bedrock("t2", result)["toolResult"]["status"] == "success"


def test_list_result_is_kept_whole_even_when_empty():
    many = CallToolResult(
        content=[TextContent(type="text", text='{"id": "E002"}'), TextContent(type="text", text='{"id": "E017"}')],
        structured_content={"result": [{"id": "E002"}, {"id": "E017"}]},
    )
    assert '"E002"' in result_text(many) and '"E017"' in result_text(many)
    assert result_text(many).lstrip().startswith("[")
    assert result_text(CallToolResult(content=[], structured_content={"result": []})) == "[]"


def test_string_result_is_returned_raw():
    result = CallToolResult(content=[TextContent(type="text", text="line one\nline two")], structured_content={"result": "line one\nline two"})
    assert result_text(result) == "line one\nline two"


def test_only_tools_marked_read_only_are_ungated():
    tools = [
        Tool(name="lookup", input_schema=SCHEMA, annotations=ToolAnnotations(read_only_hint=True)),
        Tool(name="write", input_schema=SCHEMA, annotations=ToolAnnotations(read_only_hint=False)),
        Tool(name="unannotated", input_schema=SCHEMA),
    ]
    assert state_changing_tools(tools) == {"write", "unannotated"}
