"""Bridge remote MCP tools into a raw OpenAI function-calling loop."""

import argparse
import asyncio
import builtins
import json
import os
import re
from datetime import timedelta
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from openai import AsyncOpenAI


DEFAULT_MCP_SERVER_URL = "https://search.parallel.ai/mcp"
DEFAULT_MODEL = "gpt-6-luna"
DEFAULT_MAX_TOOL_CALLS = 6
READ_TIMEOUT_SECONDS = 120
MAX_TOOL_RESULT_CHARS = 12_000
MAX_TRACE_CHARS = 500
MAX_TOOL_DISCOVERY_PAGES = 100
OPENAI_FUNCTION_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def chat_reasoning_options(model: str) -> dict[str, str]:
    """Return the reasoning override a model needs to call tools on Chat Completions.

    GPT-6 Luna reasons at ``medium`` by default and only accepts function calling
    on Chat Completions with reasoning disabled. Other models are left untouched:
    some (for example ``gpt-6.2-sol``) reject ``none`` and older ones reject the
    parameter entirely.
    """
    if model.strip().lower().startswith("gpt-6-luna"):
        return {"reasoning_effort": "none"}
    return {}


def limit_text(text: str, max_chars: int = MAX_TOOL_RESULT_CHARS) -> str:
    """Bound text before it enters model context or the terminal trace."""
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"{text[:max_chars]}\n[truncated {omitted} characters]"


def explain_error(exc: BaseException) -> str:
    """Flatten nested task-group errors into a readable message."""
    group_type = getattr(builtins, "BaseExceptionGroup", None)
    if group_type and isinstance(exc, group_type):
        messages = [explain_error(child) for child in exc.exceptions]
        return "; ".join(message for message in messages if message)
    return str(exc) or exc.__class__.__name__


async def list_all_tools(session: ClientSession) -> list[Any]:
    """Collect every page returned by MCP tool discovery.

    Pagination is bounded and a repeated cursor is treated as an error, so a
    misbehaving server cannot make the bridge loop forever.
    """
    tools: list[Any] = []
    cursor = None
    seen_cursors: set[str] = set()
    for _ in range(MAX_TOOL_DISCOVERY_PAGES):
        page = await session.list_tools(cursor=cursor)
        tools.extend(page.tools)
        cursor = getattr(page, "nextCursor", None)
        if not cursor:
            return tools
        if cursor in seen_cursors:
            raise ValueError("MCP tool discovery repeated a cursor; aborting.")
        seen_cursors.add(cursor)
    raise ValueError(
        f"MCP tool discovery exceeded {MAX_TOOL_DISCOVERY_PAGES} pages; aborting."
    )


def mcp_tool_to_openai(tool: Any) -> dict[str, Any]:
    """Convert one compatible MCP tool definition to OpenAI's format."""
    name = getattr(tool, "name", "")
    if not OPENAI_FUNCTION_NAME.fullmatch(name):
        raise ValueError(
            f"MCP tool name {name!r} is not a valid OpenAI function name "
            "(use 1-64 letters, numbers, underscores, or hyphens)."
        )

    input_schema = getattr(tool, "inputSchema", None)
    if input_schema is None:
        input_schema = {}
    if not isinstance(input_schema, dict) or input_schema.get("type", "object") != "object":
        raise ValueError(f"MCP tool {name!r} must have an object input schema.")

    parameters = dict(input_schema)
    parameters.setdefault("type", "object")
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": getattr(tool, "description", "") or "",
            "parameters": parameters,
        },
    }


def tool_result_text(result: Any) -> str:
    """Extract bounded model-safe text without copying binary payloads."""
    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        return limit_text(json.dumps(structured, ensure_ascii=False, default=str))

    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        block_type = getattr(block, "type", block.__class__.__name__)
        text = getattr(block, "text", None)
        if block_type == "text" and isinstance(text, str):
            parts.append(text)
        else:
            parts.append(f"[{block_type} content omitted]")
    return limit_text("\n\n".join(parts) or "(no text result)")


JSON_TYPE_CHECKS: dict[str, Any] = {
    "string": lambda value: isinstance(value, str),
    "number": lambda value: isinstance(value, (int, float)) and not isinstance(value, bool),
    "integer": lambda value: (
        (isinstance(value, int) and not isinstance(value, bool))
        or (isinstance(value, float) and value.is_integer())
    ),
    "boolean": lambda value: isinstance(value, bool),
}


def _json_type_matches(value: Any, expected: str) -> bool | None:
    """Match one JSON Schema type name, or None when the name is not understood."""
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "null":
        return value is None
    check = JSON_TYPE_CHECKS.get(expected)
    return check(value) if check else None


def validate_tool_arguments(
    name: str, arguments: dict[str, Any], schema: dict[str, Any]
) -> str | None:
    """Best-effort check of arguments against the tool's inputSchema.

    Returns an error message when the arguments do not satisfy the subset of
    JSON Schema this bridge understands, or None when they are safe to send to
    the MCP server.

    Supported: ``required``, declared ``type`` (scalar, object, array, null
    and unions of those), and ``additionalProperties: false``. Numeric
    values with a zero fractional part (``3.0``) satisfy ``integer``.

    Not validated: ``anyOf`` / ``oneOf`` / ``allOf``, ``$ref``, ``enum``,
    ``const``, nested schemas, formats and numeric bounds - those are left to
    the MCP server. Boolean schemas (a property set to ``true`` or ``false``)
    carry no type information and are treated as "no check".

    Malformed schema fragments are ignored rather than raising: a schema
    surprise must never terminate the bridge.
    """
    if not isinstance(schema, dict):
        return None
    if not isinstance(arguments, dict):
        return f"tool {name!r} arguments must be a JSON object"

    raw_properties = schema.get("properties")
    properties = raw_properties if isinstance(raw_properties, dict) else {}

    raw_required = schema.get("required")
    required = (
        [key for key in raw_required if isinstance(key, str)]
        if isinstance(raw_required, (list, tuple))
        else []
    )

    missing = [key for key in required if key not in arguments]
    if missing:
        return f"tool {name!r} is missing required argument(s): {', '.join(missing)}"

    if schema.get("additionalProperties") is False:
        unknown = [key for key in arguments if key not in properties]
        if unknown:
            return f"tool {name!r} does not accept argument(s): {', '.join(unknown)}"

    for key, value in arguments.items():
        property_schema = properties.get(key)
        # A boolean schema (`{"x": true}`) or a non-object fragment is valid
        # JSON Schema in some drafts but gives us nothing to type-check.
        if not isinstance(property_schema, dict):
            continue
        declared = property_schema.get("type")
        if isinstance(declared, str):
            types = [declared]
        elif isinstance(declared, list):
            types = [entry for entry in declared if isinstance(entry, str)]
        else:
            types = []
        if not types:
            continue
        if "null" in types and value is None:
            continue

        checks = [entry for entry in types if entry != "null"] or types
        results = [_json_type_matches(value, entry) for entry in checks]
        if any(matched is True for matched in results):
            continue
        if all(matched is None for matched in results):
            continue
        return (
            f"argument {key!r} of tool {name!r} must be of type {' or '.join(checks)}"
        )
    return None


def select_tools(tools: list[Any], selected_names: list[str] | None) -> list[Any]:
    """Return all discovered tools or a validated caller-selected subset."""
    if not selected_names:
        return tools
    if len(selected_names) != len(set(selected_names)):
        raise ValueError("--tools contains duplicate names.")

    by_name = {tool.name: tool for tool in tools}
    missing = [name for name in selected_names if name not in by_name]
    if missing:
        raise ValueError("Unknown MCP tool(s): " + ", ".join(missing))
    return [by_name[name] for name in selected_names]


def _unique_tool_calls(message: Any) -> list[Any]:
    """Return the assistant's tool calls with missing or duplicate ids removed.

    Repeating a tool_call id in one reply makes the next OpenAI request invalid,
    so only the first occurrence is kept - and only it gets a tool result.
    """
    calls = []
    seen_ids: set[str] = set()
    for call in getattr(message, "tool_calls", None) or []:
        call_id = getattr(call, "id", None)
        if not isinstance(call_id, str) or not call_id or call_id in seen_ids:
            print(f"[skip] tool call with missing or duplicate id: {call_id!r}")
            continue
        seen_ids.add(call_id)
        calls.append(call)
    return calls


def assistant_message_for_replay(message: Any, tool_calls: list[Any]) -> dict[str, Any]:
    """Build the minimal assistant message accepted by the next chat request.

    ``model_dump()`` replays every non-null field the SDK parsed, including
    output-only ones the API rejects on input. Keep only the fields the chat
    API accepts, using the already-deduplicated tool calls.
    """
    replay: dict[str, Any] = {
        "role": "assistant",
        "content": getattr(message, "content", None) or "",
    }
    if not tool_calls:
        return replay

    replay["tool_calls"] = []
    for call in tool_calls:
        function = getattr(call, "function", None)
        replay["tool_calls"].append(
            {
                "id": call.id,
                "type": getattr(call, "type", None) or "function",
                "function": {
                    "name": getattr(function, "name", None) or "",
                    "arguments": getattr(function, "arguments", None) or "{}",
                },
            }
        )
    return replay


async def run_bridge(
    task: str | None,
    api_key: str | None,
    model: str,
    server_url: str,
    selected_names: list[str] | None,
    max_tool_calls: int,
) -> str | None:
    """Own the remote MCP lifecycle and OpenAI-to-MCP dispatch loop."""
    print(f"[connect] {server_url}")
    async with streamable_http_client(server_url) as (read_stream, write_stream, _):
        async with ClientSession(
            read_stream,
            write_stream,
            read_timeout_seconds=timedelta(seconds=READ_TIMEOUT_SECONDS),
        ) as session:
            await session.initialize()
            discovered = await list_all_tools(session)
            print(f"[discover] {len(discovered)} tool(s)")

            if task is None:
                for tool in discovered:
                    description = (tool.description or "No description").splitlines()[0]
                    print(f"- {tool.name}: {description}")
                return None

            exposed = select_tools(discovered, selected_names)
            openai_tools = [mcp_tool_to_openai(tool) for tool in exposed]
            if not openai_tools:
                raise ValueError("The MCP server did not expose any selected tools.")

            tool_names = {tool.name for tool in exposed}
            tool_schemas = {
                tool.name: (getattr(tool, "inputSchema", None) or {}) for tool in exposed
            }
            print("[tools] " + ", ".join(sorted(tool_names)))
            print("[convert] MCP inputSchema -> OpenAI function parameters")
            messages: list[dict[str, Any]] = [
                {
                    "role": "system",
                    "content": (
                        "Use the available tools when needed to complete the task. "
                        "Ground factual claims in tool results and never invent tool output."
                    ),
                },
                {"role": "user", "content": task},
            ]
            requested_calls = 0

            async with AsyncOpenAI(
                api_key=api_key, timeout=READ_TIMEOUT_SECONDS
            ) as client:
                while True:
                    request: dict[str, Any] = {
                        "model": model,
                        "messages": messages,
                        **chat_reasoning_options(model),
                    }
                    if requested_calls < max_tool_calls:
                        request.update(
                            tools=openai_tools,
                            tool_choice="auto",
                            parallel_tool_calls=False,
                        )
                    response = await client.chat.completions.create(**request)
                    message = response.choices[0].message
                    tool_calls = _unique_tool_calls(message)
                    if tool_calls and requested_calls >= max_tool_calls:
                        raise RuntimeError(
                            "The model requested more tools after the tool-call budget was exhausted."
                        )
                    messages.append(assistant_message_for_replay(message, tool_calls))
                    if not tool_calls:
                        answer = message.content or "No final answer was returned."
                        print(f"[final] {answer}")
                        return answer

                    for tool_call in tool_calls:
                        requested_calls += 1
                        name = tool_call.function.name
                        raw_arguments = (tool_call.function.arguments or "").strip()
                        print(
                            f"[openai -> mcp] {name} {limit_text(raw_arguments, MAX_TRACE_CHARS)}"
                        )

                        if requested_calls > max_tool_calls:
                            result_text = "Skipped: the MCP tool-call budget is exhausted."
                        elif name not in tool_names:
                            result_text = f"Error: unknown MCP tool {name!r}."
                        else:
                            try:
                                arguments = json.loads(raw_arguments) if raw_arguments else {}
                                if not isinstance(arguments, dict):
                                    raise ValueError("tool arguments must be a JSON object")
                            except (json.JSONDecodeError, ValueError) as exc:
                                result_text = f"Error: invalid tool arguments: {exc}"
                            else:
                                try:
                                    schema_error = validate_tool_arguments(
                                        name, arguments, tool_schemas[name]
                                    )
                                except Exception as exc:
                                    # A malformed provider schema must not take
                                    # down the whole bridge; report it as a tool
                                    # error so the model can continue.
                                    result_text = (
                                        "Error: could not validate tool arguments: "
                                        f"{explain_error(exc)}"
                                    )
                                else:
                                    if schema_error:
                                        result_text = f"Error: {schema_error}"
                                    else:
                                        try:
                                            result = await session.call_tool(name, arguments)
                                            result_text = tool_result_text(result)
                                            if getattr(result, "isError", False) or getattr(
                                                result, "is_error", False
                                            ):
                                                result_text = "MCP tool error: " + result_text
                                        except Exception as exc:
                                            result_text = (
                                                f"Error calling MCP tool: {explain_error(exc)}"
                                            )

                        print(f"[mcp -> openai] {limit_text(result_text, MAX_TRACE_CHARS)}")
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tool_call.id,
                                "content": result_text,
                            }
                        )

                    if requested_calls >= max_tool_calls:
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "The tool-call budget is exhausted. Answer using only "
                                    "the results already returned."
                                ),
                            }
                        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Bridge a trusted remote MCP server into raw OpenAI tool calling."
    )
    parser.add_argument("task", nargs="?", help="Task for the model; omit with --list-tools")
    parser.add_argument("--list-tools", action="store_true", help="Discover tools without OpenAI")
    parser.add_argument("--server-url", default=os.getenv("MCP_SERVER_URL", DEFAULT_MCP_SERVER_URL))
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL", "").strip() or DEFAULT_MODEL,
    )
    parser.add_argument("--tools", help="Optional comma-separated discovered tool names")
    parser.add_argument("--max-tool-calls", type=int, default=DEFAULT_MAX_TOOL_CALLS)
    args = parser.parse_args()
    if args.list_tools:
        args.task = None
    elif not args.task:
        parser.error("provide a task or use --list-tools")
    if args.max_tool_calls < 1:
        parser.error("--max-tool-calls must be at least 1")

    api_key = os.getenv("OPENAI_API_KEY")
    if args.task and not api_key:
        raise SystemExit("OPENAI_API_KEY is required when running a task.")
    selected_names = [name.strip() for name in args.tools.split(",")] if args.tools else None
    if selected_names and any(not name for name in selected_names):
        raise SystemExit("--tools must be a comma-separated list of non-empty names.")

    try:
        asyncio.run(
            run_bridge(
                args.task,
                api_key,
                args.model,
                args.server_url,
                selected_names,
                args.max_tool_calls,
            )
        )
    except Exception as exc:
        raise SystemExit(f"Bridge failed: {explain_error(exc)}") from None


if __name__ == "__main__":
    main()
