import os

from ag_ui_adk import add_adk_fastapi_endpoint
from fastapi import FastAPI
from google.adk.apps import App, ResumabilityConfig
from google.adk.apps.app import EventsCompactionConfig
from google.adk.sessions import InMemorySessionService

from pr_review.agents import build
from pr_review.openbot import OpenBotADKAgent
from pr_review.security import openbot_is_caller

ROLES = ("product-manager", "engineer", "reporter")
# Old paths, still served so Bots set up before the rename keep working.
ALIASES = {"chief": "product-manager", "tester": "engineer"}
CONTEXT_TOKENS = int(os.environ.get("MODEL_CONTEXT_TOKENS", "400000"))


def create_app(llm=None, session_service=None) -> FastAPI:
    if not os.environ.get("OPENBOT_AGENT_KEY", "").strip():
        raise RuntimeError("OPENBOT_AGENT_KEY is not set: refusing to start an open endpoint.")
    # One instance on Cloud Run (--max-instances 1), so in-memory sessions are shared by every run.
    sessions = session_service or InMemorySessionService()
    app = FastAPI(title="PR review team (Google ADK) for OpenBot")

    @app.get("/health")
    async def health():
        return {"ok": True, "bots": [f"/{r}" for r in ROLES], "aliases": {f"/{a}": f"/{r}" for a, r in ALIASES.items()}}

    for role in ROLES:
        adk_app = App(
            name=f"pr_review_{role.replace('-', '_')}",
            root_agent=build(role, llm=llm),
            resumability_config=ResumabilityConfig(is_resumable=True),
            events_compaction_config=EventsCompactionConfig(token_threshold=100_000, event_retention_size=20),
        )
        agent = OpenBotADKAgent.from_app(
            adk_app,
            user_id="openbot",
            session_service=sessions,
            use_thread_id_as_session_id=True,
            session_timeout_seconds=None,
            track_sessions=False,
            save_session_to_memory_on_cleanup=False,
            enable_run_guidance=True,
            capabilities={"custom": {"openbot.contextWindow": {"tokens": CONTEXT_TOKENS}}},
            execution_timeout_seconds=3300,
        )
        for path in (role, *[a for a, r in ALIASES.items() if r == role]):
            # An alias serves the same agent, so a thread keeps its session whichever path it uses.
            add_adk_fastapi_endpoint(app, agent, path=f"/{path}", authorize_guidance=openbot_is_caller)
    return app


app = create_app()
