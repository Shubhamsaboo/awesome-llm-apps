import os

from agno.agent import Agent
from agno.models.xai import xAI
from agno.os import AgentOS
from agno.tools.duckduckgo import DuckDuckGoTools
from agno.tools.yfinance import YFinanceTools

DEFAULT_XAI_MODEL = "grok-4.7"


def get_xai_model() -> str:
    return (os.getenv("XAI_MODEL") or "").strip() or DEFAULT_XAI_MODEL


agent = Agent(
    name="xAI Finance Agent",
    model=xAI(id=get_xai_model()),
    tools=[DuckDuckGoTools(), YFinanceTools(all=True)],
    instructions=[
        "Always use tables to display financial/numerical data. For text data use bullet points and small paragraphs."
    ],
    debug_mode=True,
    markdown=True,
)

agent_os = AgentOS(agents=[agent])
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app="xai_finance_agent:app", reload=True)
