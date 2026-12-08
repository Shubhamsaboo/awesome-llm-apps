import asyncio
import json
from types import SimpleNamespace

import pytest

from tivrin_career_mcp_agent import (
    MAX_TOOL_DISCOVERY_PAGES,
    assistant_message_for_replay,
    build_direct_tool_call,
    build_parser,
    limit_text,
    list_all_tools,
    mcp_tool_to_openai,
    run_agent_loop,
    run_direct_command,
    tool_result_text,
    unique_tool_calls,
    validate_tool_arguments,
)


SEARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string"},
        "country": {"type": "string"},
        "visa_sponsored": {"type": "boolean"},
        "limit": {"type": "integer"},
        "experience_years": {"type": ["number", "null"]},
    },
    "required": ["query"],
    "additionalProperties": False,
}


def test_mcp_tool_to_openai_maps_valid_schema():
    tool = SimpleNamespace(
        name="search_jobs",
        description="Search open jobs across 21 global markets.",
        inputSchema=SEARCH_SCHEMA,
    )
    converted = mcp_tool_to_openai(tool)
    assert converted["type"] == "function"
    assert converted["function"]["name"] == "search_jobs"
    assert converted["function"]["parameters"]["properties"]["country"]["type"] == "string"


def test_mcp_tool_to_openai_rejects_bad_name_or_schema():
    with pytest.raises(ValueError, match="valid OpenAI function name"):
        mcp_tool_to_openai(SimpleNamespace(name="bad name!", description="", inputSchema={}))

    with pytest.raises(ValueError, match="object inputSchema"):
        mcp_tool_to_openai(SimpleNamespace(name="ok", description="", inputSchema={"type": "array"}))


def test_validate_tool_arguments_checks_required_closed_and_types():
    assert validate_tool_arguments("search_jobs", {"query": "python", "limit": 5}, SEARCH_SCHEMA) is None
    assert "query" in validate_tool_arguments("search_jobs", {"limit": 5}, SEARCH_SCHEMA)
    assert "extra" in validate_tool_arguments("search_jobs", {"query": "go", "extra": 1}, SEARCH_SCHEMA)
    assert validate_tool_arguments("search_jobs", {"query": "go", "limit": True}, SEARCH_SCHEMA) is not None
    assert validate_tool_arguments("search_jobs", {"query": "go", "experience_years": None}, SEARCH_SCHEMA) is None


def test_limit_text_truncates_safely():
    assert limit_text("hello", max_chars=10) == "hello"
    truncated = limit_text("a" * 25, max_chars=10)
    assert truncated.startswith("a" * 10)
    assert "15 characters" in truncated


def test_tool_result_text_prefers_structured_content():
    structured = SimpleNamespace(structuredContent={"total": 42, "jobs": [{"title": "ML Engineer"}]}, content=[])
    text = tool_result_text(structured)
    assert '"total": 42' in text
    assert "ML Engineer" in text

    blocks = SimpleNamespace(
        structuredContent=None,
        content=[SimpleNamespace(type="text", text="line one"), SimpleNamespace(type="image")],
    )
    assert tool_result_text(blocks) == "line one\n\n[image content omitted]"


def test_build_direct_tool_call_routes_cli_flags():
    parser = build_parser()

    search_args = parser.parse_args(
        ["--search", "backend engineer", "--country", "DE", "--visa-sponsored", "--limit", "5"]
    )
    name, payload = build_direct_tool_call(search_args)
    assert name == "search_jobs"
    assert payload == {
        "query": "backend engineer",
        "country": "DE",
        "visa_sponsored": True,
        "limit": 5,
    }

    salary_args = parser.parse_args(["--salary", "Data Engineer", "--country", "SG", "--currency", "SGD"])
    assert build_direct_tool_call(salary_args) == (
        "salary_for_role",
        {"role": "Data Engineer", "country": "SG", "currency": "SGD"},
    )

    job_args = parser.parse_args(["--job-id", "12345"])
    assert build_direct_tool_call(job_args) == ("get_job", {"job_id": 12345})

    fields_args = parser.parse_args(["--fields", "software"])
    assert build_direct_tool_call(fields_args) == ("list_fields", {"query": "software"})


def test_unique_tool_calls_and_replay_format():
    msg = SimpleNamespace(
        content=None,
        tool_calls=[
            SimpleNamespace(id="c1", type="function", function=SimpleNamespace(name="list_fields", arguments="{}")),
            SimpleNamespace(id="c1", type="function", function=SimpleNamespace(name="list_fields", arguments="{}")),
            SimpleNamespace(id="", type="function", function=SimpleNamespace(name="search_jobs", arguments="{}")),
        ],
    )
    unique = unique_tool_calls(msg)
    assert len(unique) == 1
    assert unique[0].id == "c1"
    replayed = assistant_message_for_replay(msg, unique)
    assert replayed["role"] == "assistant"
    assert replayed["tool_calls"][0]["function"]["name"] == "list_fields"


class _FakeSession:
    def __init__(self, tools, results_by_name):
        self._tools = tools
        self._results_by_name = results_by_name
        self.calls = []

    async def list_tools(self, cursor=None):
        if cursor == "page2":
            return SimpleNamespace(tools=[], nextCursor=None)
        return SimpleNamespace(tools=self._tools, nextCursor=None)

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return self._results_by_name[name]


def test_run_direct_command_list_and_search():
    tools = [
        SimpleNamespace(name="search_jobs", description="Search open jobs.\nMore details.", inputSchema=SEARCH_SCHEMA),
        SimpleNamespace(name="get_job", description="Get job details.", inputSchema={"type": "object", "properties": {"job_id": {"type": "integer"}}, "required": ["job_id"]}),
    ]
    fake_result = SimpleNamespace(
        structuredContent={"total": 2, "jobs": [{"job_id": 7, "title": "Python Engineer"}]},
        content=[],
        isError=False,
    )
    session = _FakeSession(tools, {"search_jobs": fake_result})

    listed = asyncio.run(run_direct_command("https://example.test/mcp", list_tools_flag=True, session=session))
    assert "[discover] 2 tool(s)" in listed
    assert "- search_jobs: Search open jobs." in listed

    searched = asyncio.run(
        run_direct_command(
            "https://example.test/mcp",
            direct_call=("search_jobs", {"query": "Python Engineer", "country": "GB"}),
            session=session,
        )
    )
    assert session.calls == [("search_jobs", {"query": "Python Engineer", "country": "GB"})]
    assert "Python Engineer" in searched


def test_list_all_tools_guards_repeated_cursor():
    class _LoopSession:
        async def list_tools(self, cursor=None):
            return SimpleNamespace(tools=[], nextCursor="same")

    with pytest.raises(ValueError, match="repeated a cursor"):
        asyncio.run(list_all_tools(_LoopSession()))


def test_list_all_tools_guards_max_pages():
    class _InfiniteSession:
        def __init__(self):
            self.n = 0

        async def list_tools(self, cursor=None):
            self.n += 1
            return SimpleNamespace(tools=[], nextCursor=f"p{self.n}")

    with pytest.raises(ValueError, match=f"exceeded {MAX_TOOL_DISCOVERY_PAGES}"):
        asyncio.run(list_all_tools(_InfiniteSession()))


def test_run_agent_loop_dispatches_tool_and_returns_final_answer():
    tools = [
        SimpleNamespace(name="search_jobs", description="Search jobs.", inputSchema=SEARCH_SCHEMA),
    ]
    session = _FakeSession(
        tools,
        {"search_jobs": SimpleNamespace(structuredContent={"total": 1, "jobs": [{"job_id": 99, "title": "Staff Go Engineer"}]}, isError=False)},
    )

    responses = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="",
                        tool_calls=[
                            SimpleNamespace(
                                id="call_1",
                                type="function",
                                function=SimpleNamespace(
                                    name="search_jobs",
                                    arguments=json.dumps({"query": "Staff Go Engineer", "country": "DE"}),
                                ),
                            )
                        ],
                    )
                )
            ]
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="Found 1 matching role: Staff Go Engineer (job_id 99).",
                        tool_calls=None,
                    )
                )
            ]
        ),
    ]

    class _FakeCompletions:
        def __init__(self, queue):
            self._queue = queue
            self.requests = []

        async def create(self, **kwargs):
            self.requests.append(kwargs)
            return self._queue.pop(0)

    completions = _FakeCompletions(responses)
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

    answer = asyncio.run(
        run_agent_loop(
            task="Find Staff Go Engineer roles in Germany",
            api_key="test-key",
            model="gpt-4o-mini",
            server_url="https://example.test/mcp",
            max_tool_calls=3,
            session=session,
            client=client,
        )
    )
    assert "Staff Go Engineer" in answer
    assert session.calls == [("search_jobs", {"query": "Staff Go Engineer", "country": "DE"})]
    assert len(completions.requests) == 2
