"""Exercise the real planning, research and report tools without external requests."""

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

import agent


class ScriptedModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def call(name, **args):
    return AIMessage(content="", tool_calls=[{"id": name, "name": name, "args": args}])


def test_domain_research_writes_downloadable_report(monkeypatch):
    query = "Can utility batteries shift peak demand?"
    source = "https://example.org/storage"
    report = f"# Storage\n[Peak demand study]({source})"
    searches = []

    @tool
    def research(query: str) -> dict:
        """Look up one research question."""
        searches.append(query)
        return {"summary": "Demand shifted.", "sources": [{"url": source}]}

    model = ScriptedModel(responses=[
        call("write_todos", todos=[{"content": query, "status": "in_progress"}]),
        call("research", query=query),
        call("write_file", file_path="/reports/final_report.md", content=report),
        AIMessage(content="Report ready."),
    ])
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    monkeypatch.setenv("TAVILY_API_KEY", "offline")
    monkeypatch.setattr(agent, "ChatOpenAI", lambda **kwargs: model)
    monkeypatch.setattr(agent, "research", research)
    result = agent.build_agent().invoke(
        {"messages": [("user", "Research battery storage for utilities in one question.")]},
        config={"configurable": {"thread_id": "domain-report"}},
    )
    assert searches == [query]
    assert result["todos"][0]["content"] == query
    assert [m.name for m in result["messages"] if isinstance(m, ToolMessage)] == [
        "write_todos", "research", "write_file"
    ]
    assert source in str(result["files"]["/reports/final_report.md"])
