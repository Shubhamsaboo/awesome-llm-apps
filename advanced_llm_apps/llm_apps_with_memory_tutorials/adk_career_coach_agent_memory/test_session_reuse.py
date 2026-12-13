import asyncio
from types import ModuleType
from unittest.mock import patch

from google.adk.events import Event
from google.adk.sessions import InMemorySessionService
from google.genai import types
import streamlit

# This test exercises real ADK session storage; the unrelated optional Mem0
# backend is not initialized when the interactive API-key field is empty.
memory_backend = ModuleType("mem0")
memory_backend.Memory = object
with patch.dict("sys.modules", {"mem0": memory_backend}), \
        patch.object(streamlit, "text_input", return_value=""):
    import adk_career_coach_agent_memory as app


def test_ensure_existing_session_preserves_history_and_state():
    async def scenario():
        service = InMemorySessionService()
        session = await service.create_session(
            app_name=app.APP_NAME, user_id="candidate", session_id="session-candidate",
            state={"target_role": "engineer"})
        event = Event(
            author="user", invocation_id="turn-1",
            content=types.Content(role="user", parts=[types.Part(text="Interview practice")]))
        await service.append_event(session, event)
        await app.ensure_session(service, "candidate", "session-candidate")
        restored = await service.get_session(
            app_name=app.APP_NAME, user_id="candidate", session_id="session-candidate")
        assert restored.state["target_role"] == "engineer"
        assert len(restored.events) == 1
        assert restored.events[0].content.parts[0].text == "Interview practice"
    asyncio.run(scenario())


def test_returning_after_switching_candidates_reuses_the_original_session():
    async def scenario():
        service = InMemorySessionService()
        await app.ensure_session(service, "first", "session-first")
        await app.ensure_session(service, "second", "session-second")
        await app.ensure_session(service, "first", "session-first")
        for user in ("first", "second"):
            result = await service.list_sessions(app_name=app.APP_NAME, user_id=user)
            assert len(result.sessions) == 1
    asyncio.run(scenario())


def test_missing_session_is_created_for_its_own_user():
    async def scenario():
        service = InMemorySessionService()
        await app.ensure_session(service, "first", "same-id")
        await app.ensure_session(service, "second", "same-id")
        first = await service.get_session(app_name=app.APP_NAME, user_id="first", session_id="same-id")
        second = await service.get_session(app_name=app.APP_NAME, user_id="second", session_id="same-id")
        assert first.user_id == "first"
        assert second.user_id == "second"
    asyncio.run(scenario())
