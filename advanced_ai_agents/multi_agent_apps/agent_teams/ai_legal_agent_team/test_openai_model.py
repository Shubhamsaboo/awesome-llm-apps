"""Offline checks that the legal team calls a supported OpenAI model the right way.

gpt-5 shuts down on Dec 11, 2026. Its replacement, gpt-6.2-sol, only calls tools
through the Responses API, so these tests run the real agno Team against a fake
HTTP transport and check every request: endpoint, model id and tools.
No network access and no API key are needed.
"""

import io
import json
import socket
import threading

import httpx
import pytest
from agno.knowledge.knowledge import Knowledge
from agno.models.openai import OpenAIChat, OpenAIResponses
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import legal_agent_team as app


class FakeResponsesAPI:
    """Answers POST /v1/responses with scripted outputs and records each request."""

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.requests = []
        self._lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        with self._lock:
            self.requests.append({"method": request.method, "path": request.url.path, "body": body})
            output = self.outputs.pop(0) if self.outputs else text_output("done")
        if request.method != "POST" or request.url.path != "/v1/responses":
            return httpx.Response(404, json={"error": {"message": "unexpected endpoint", "type": "invalid_request_error"}})
        return httpx.Response(
            200,
            json={
                "id": f"resp_{len(self.requests)}",
                "object": "response",
                "created_at": 0,
                "status": "completed",
                "model": body.get("model"),
                "output": [output],
                "parallel_tool_calls": True,
                "tool_choice": "auto",
                "tools": [],
                "usage": {
                    "input_tokens": 1,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 1,
                    "output_tokens_details": {"reasoning_tokens": 0},
                    "total_tokens": 2,
                },
            },
        )


def text_output(text):
    return {
        "type": "message",
        "id": "msg_1",
        "status": "completed",
        "role": "assistant",
        "content": [{"type": "output_text", "text": text, "annotations": []}],
    }


def function_call_output(name, arguments):
    return {
        "type": "function_call",
        "id": "fc_1",
        "call_id": "call_1",
        "name": name,
        "arguments": json.dumps(arguments),
        "status": "completed",
    }


def tool_names(body):
    return {tool.get("name") for tool in body.get("tools", [])}


def attach_fake_api(model, api):
    model.api_key = "sk-test"
    model.client = None
    model.http_client = httpx.Client(transport=httpx.MockTransport(api))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Fail the test on any real network connection, and keep agno telemetry off."""

    def refuse(*args, **kwargs):
        raise RuntimeError("network access attempted in an offline test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)


class SessionState(dict):
    """Stands in for st.session_state, which also allows attribute access."""

    __getattr__ = dict.__getitem__


def pdf(*pages, encrypt=False):
    """A real PDF with one page per string. An empty string makes a blank page."""
    writer = PdfWriter()
    for text in pages:
        page = writer.add_blank_page(200, 200)
        if text:
            font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                     NameObject("/Subtype"): NameObject("/Type1"),
                                     NameObject("/BaseFont"): NameObject("/Helvetica")})
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode())
            page[NameObject("/Contents")] = writer._add_object(stream)
    if encrypt:
        writer.encrypt("", owner_password="owner", algorithm="RC4-128")
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


class FakeUpload:
    name = "contract.pdf"

    def __init__(self, content=None):
        self.content = pdf("Agreement") if content is None else content

    def getvalue(self):
        return self.content


def test_process_document_inserts_the_pdf_with_the_agno3_api(monkeypatch):
    """agno 3.x removed Knowledge.add_content; the upload path must call insert()."""
    calls = []

    def fake_insert(self, *args, **kwargs):
        with open(kwargs["path"], "rb") as handle:
            calls.append((kwargs, handle.read()))

    # raising=True (the default) also proves insert exists on the real class.
    monkeypatch.setattr(Knowledge, "insert", fake_insert)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-old")
    monkeypatch.setattr(app.st, "session_state", SessionState(openai_api_key="sk-test"))
    upload = FakeUpload()
    knowledge = app.process_document(upload, vector_db=None)

    assert isinstance(knowledge, Knowledge)
    assert len(calls) == 1
    kwargs, content = calls[0]
    assert set(kwargs) == {"path"}
    assert kwargs["path"].endswith(".pdf")
    assert content == upload.getvalue()


@pytest.mark.parametrize("content, accepted", [
    (pdf("Agreement"), True),
    (pdf("", "Agreement"), True),
    (pdf("Agreement", encrypt=True), True),
    (pdf(""), False),
    (pdf("   ", ""), False),
    (pdf(), False),
    (b"", False),
    (b"not a pdf", False),
])
def test_only_pdfs_with_text_are_indexed(monkeypatch, content, accepted):
    inserted = []
    monkeypatch.setattr(Knowledge, "insert", lambda self, path: inserted.append(path))
    monkeypatch.setattr(app.st, "session_state", SessionState(openai_api_key="sk-test"))
    if accepted:
        app.process_document(FakeUpload(content), vector_db=None)
    else:
        with pytest.raises(Exception, match="Error processing document"):
            app.process_document(FakeUpload(content), vector_db=None)
    assert len(inserted) == accepted


def test_process_document_without_a_key_raises(monkeypatch):
    monkeypatch.setattr(app.st, "session_state", SessionState(openai_api_key=None))
    with pytest.raises(ValueError):
        app.process_document(FakeUpload(), vector_db=None)


def all_models(team):
    return [team.model] + [member.model for member in team.members]


@pytest.mark.parametrize("value", [None, "", "   ", "\t\n"])
def test_unset_or_blank_env_falls_back_to_the_replacement_model(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("OPENAI_MODEL", value)
    assert app.get_openai_model_id() == "gpt-6.2-sol"


def test_env_override_is_used_and_trimmed(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "  gpt-6.1-terra \n")
    assert app.get_openai_model_id() == "gpt-6.1-terra"
    team = app.build_legal_team(Knowledge())
    assert {model.id for model in all_models(team)} == {"gpt-6.1-terra"}


def test_explicit_model_id_wins_over_env(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "gpt-6.1-terra")
    team = app.build_legal_team(Knowledge(), model_id="gpt-6-luna")
    assert {model.id for model in all_models(team)} == {"gpt-6-luna"}


def test_every_model_uses_the_responses_api_and_no_retired_id():
    team = app.build_legal_team(Knowledge())
    models = all_models(team)
    assert len(models) == 4
    for model in models:
        assert isinstance(model, OpenAIResponses)
        assert not isinstance(model, OpenAIChat)
        assert model.id == "gpt-6.2-sol"
        # agno only treats gpt-6* as a reasoning model from 3.1.2 on.
        assert model._using_reasoning_model()
        assert model.temperature is None


def test_delegation_round_trip_sends_tools_to_the_responses_endpoint():
    team = app.build_legal_team(Knowledge())
    researcher = team.members[0]
    assert researcher.name == "Legal Researcher"

    leader_api = FakeResponsesAPI(
        [
            function_call_output(
                "delegate_task_to_member",
                {"member_id": researcher.id or "legal-researcher", "task": "Find precedents for clause 4."},
            ),
            text_output("Final answer from the team lead."),
        ]
    )
    member_api = FakeResponsesAPI([text_output("Precedent summary from the researcher.")])
    attach_fake_api(team.model, leader_api)
    for member in team.members:
        attach_fake_api(member.model, member_api)

    result = team.run("Research relevant cases for this contract.")

    assert result.content == "Final answer from the team lead."
    assert len(leader_api.requests) == 2
    assert len(member_api.requests) == 1

    for request in leader_api.requests + member_api.requests:
        assert request["method"] == "POST"
        assert request["path"] == "/v1/responses"
        body = request["body"]
        assert body["model"] == "gpt-6.2-sol"
        assert "temperature" not in body
        assert (body.get("reasoning") or {}).get("effort") != "none"

    leader_tools = tool_names(leader_api.requests[0]["body"])
    assert "delegate_task_to_member" in leader_tools
    assert "search_knowledge_base" in leader_tools

    researcher_tools = tool_names(member_api.requests[0]["body"])
    assert "search_knowledge_base" in researcher_tools
    # DuckDuckGoTools registers these two functions in agno 3.x.
    assert {"web_search", "search_news"} <= researcher_tools, researcher_tools

    # The member's answer went back to the lead as the tool result.
    second_leader_input = json.dumps(leader_api.requests[1]["body"].get("input", []))
    assert "Precedent summary from the researcher." in second_leader_input
