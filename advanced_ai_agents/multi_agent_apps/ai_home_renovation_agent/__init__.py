"""AI Home Renovation Planner - Multi-Agent Pattern Demo with Multimodal Vision"""

from google.adk.apps import App

from .agent import root_agent
from .session_turns import RenovationSessionTurns

app = App(name="ai_home_renovation_agent", root_agent=root_agent, plugins=[RenovationSessionTurns()])

__all__ = ["app", "root_agent"]
