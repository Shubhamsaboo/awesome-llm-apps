"""Normal ADK App invocations with overlapping turns and tool calls."""
import asyncio
from types import SimpleNamespace

import anyio

import pytest
from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.artifacts import InMemoryArtifactService
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from . import tools
from .agent import rendering_editor
from .session_turns import RenovationSessionTurns


class ScriptedModel(BaseLlm):
    async def generate_content_async(self, llm_request, stream=False):
        for content in reversed(llm_request.contents):
            if any(part.function_response for part in content.parts or []):
                parts = [types.Part.from_text(text="Finished.")]
                break
            if content.role == "user":
                prompt = content.parts[0].text
                if prompt in {"Two designs", "Two versions"}:
                    generating = prompt == "Two designs"
                    targets = ("cream", "blue") if generating else ("kitchen", "kitchen")
                    parts = [
                        types.Part.from_function_call(
                            name="generate_renovation_rendering" if generating else "edit_renovation_rendering",
                            args={"inputs": {"prompt": f"{prompt} {index}", "asset_name": name,
                                               **({} if generating else {"artifact_filename": "kitchen_v1.png"})}},
                        )
                        for index, name in enumerate(targets, 1)
                    ]
                else:
                    parts = [types.Part.from_function_call(
                        name="edit_renovation_rendering",
                        args={"inputs": {"prompt": prompt, "asset_name": "kitchen",
                                         "artifact_filename": "kitchen_v1.png"}},
                    )]
                break
        yield LlmResponse(content=types.Content(role="model", parts=parts))


class VariantModel(BaseLlm):
    async def generate_content_async(self, llm_request, stream=False):
        for index in range(len(llm_request.contents) - 1, -1, -1):
            content = llm_request.contents[index]
            prompts = [part.text for part in content.parts or [] if content.role == "user" and part.text]
            if prompts:
                break
        responses = sum(
            bool(part.function_response)
            for content in llm_request.contents[index + 1:]
            for part in content.parts or []
        )
        if prompts[0] == "Two alternatives" and responses == 0:
            edits = [
                {"prompt": "Cream variant", "asset_name": "cream"},
                {"prompt": "Navy variant", "asset_name": "navy", "artifact_filename": None},
            ]
        elif prompts[0] == "Two alternatives" and responses == 2:
            edits = [{"prompt": "Brighter variant", "artifact_filename": " "}]
        elif responses == 0:
            edits = [{"prompt": "Later variant"}]
        else:
            edits = []
        parts = [
            types.Part.from_function_call(name="edit_renovation_rendering", args={"inputs": edit})
            for edit in edits
        ] or [types.Part.from_text(text="Finished.")]
        yield LlmResponse(content=types.Content(role="model", parts=parts))


class SessionTest:
    def __init__(self, monkeypatch, model_type=ScriptedModel):
        self.sessions = InMemorySessionService()
        self.artifacts = InMemoryArtifactService()
        self.started = asyncio.Event()
        self.finish = asyncio.Event()
        self.model_calls = []
        self.image_sources = []
        self.closed = []
        app = App(
            name="renovation",
            root_agent=Agent(name="Fixture", model=model_type(model="offline"),
                             after_model_callback=rendering_editor.after_model_callback,
                             tools=[tools.generate_renovation_rendering, tools.edit_renovation_rendering]),
            plugins=[RenovationSessionTurns()],
        )
        self.runner = Runner(app=app, session_service=self.sessions, artifact_service=self.artifacts)
        monkeypatch.setenv("GOOGLE_API_KEY", "offline-test-key")
        monkeypatch.setattr(tools, "genai", SimpleNamespace(Client=self.client))

    def client(self):
        def image(data):
            return types.Part.from_bytes(data=data, mime_type="image/png")

        async def stream(**kw):
            parts = kw["contents"][0].parts
            prompt = next(part.text for part in parts if part.text)
            self.model_calls.append(prompt)
            self.image_sources.append([part.inline_data.data for part in parts if part.inline_data])
            if prompt in {"Hold", "Two designs 1", "Two versions 1"}:
                self.started.set()
                await self.finish.wait()

            async def chunks():
                yield types.GenerateContentResponse(candidates=[types.Candidate(
                    content=types.Content(parts=[image(prompt.encode())])
                )])
            return chunks()

        async def rewrite(*, contents, **kwargs):
            prompt = contents.split("Original description: ", 1)[1].splitlines()[0]
            return SimpleNamespace(text=prompt)

        async def close_async():
            await asyncio.sleep(0)
            self.closed.append("async")

        return SimpleNamespace(
            aio=SimpleNamespace(aclose=close_async, models=SimpleNamespace(generate_content=rewrite, generate_content_stream=stream)),
            close=lambda: self.closed.append("sync"),
        )

    @staticmethod
    def keys(user="phone"):
        return {"app_name": "renovation", "user_id": user, "session_id": "same"}

    async def seed(self, user="phone", state=None):
        await self.sessions.create_session(**self.keys(user), state=state)
        await self.artifacts.save_artifact(
            **self.keys(user), filename="kitchen_v1.png",
            artifact=types.Part.from_bytes(data=b"before", mime_type="image/png"),
        )

    async def run(self, prompt, user="phone"):
        message = types.Content(role="user", parts=[types.Part.from_text(text=prompt)])
        return [event async for event in self.runner.run_async(user_id=user, session_id="same",
                                                                new_message=message)]

    async def files(self, user="phone"):
        return set(await self.artifacts.list_artifact_keys(**self.keys(user)))


def test_overlapping_turn_is_rejected_without_blocking_another_user_or_retry(monkeypatch):
    async def run():
        test = SessionTest(monkeypatch)
        await test.seed()
        await test.seed("tablet")
        ongoing = asyncio.create_task(test.run("Hold"))
        try:
            await asyncio.wait_for(test.started.wait(), 4)
            with pytest.raises(RuntimeError, match="A request is already in progress"):
                await test.run("Overlapping")
            assert "Overlapping" not in test.model_calls
            assert await test.files() == {"kitchen_v1.png"}

            await asyncio.wait_for(test.run("Other session", user="tablet"), 4)
            assert await test.files("tablet") == {"kitchen_v1.png", "kitchen_v2.png"}
        finally:
            test.finish.set()
            await asyncio.wait_for(ongoing, 4)

        await test.run("Retry")
        assert await test.files() == {"kitchen_v1.png", "kitchen_v2.png", "kitchen_v3.png"}
        persisted = await test.sessions.get_session(**test.keys())
        assert [row["version"] for row in persisted.state["kitchen_history"]] == [2, 3]

    asyncio.run(run())


def test_cancelling_a_turn_releases_the_session(monkeypatch):
    async def run():
        test = SessionTest(monkeypatch)
        await test.seed()
        ongoing = asyncio.create_task(test.run("Hold"))
        await asyncio.wait_for(test.started.wait(), 4)
        ongoing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await ongoing
        assert await test.files() == {"kitchen_v1.png"}
        await test.run("Retry after cancellation")
        assert await test.files() == {"kitchen_v1.png", "kitchen_v2.png"}

    asyncio.run(run())


def test_asgi_style_cancellation_closes_image_client_and_allows_retry(monkeypatch):
    async def run():
        test = SessionTest(monkeypatch)
        await test.seed()
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(test.run, "Hold")
            await asyncio.wait_for(test.started.wait(), 4)
            tasks.cancel_scope.cancel()
        assert test.closed == ["async", "sync"]
        assert await test.files() == {"kitchen_v1.png"}
        await test.run("Retry after disconnect")
        assert await test.files() == {"kitchen_v1.png", "kitchen_v2.png"}

    asyncio.run(run())


@pytest.mark.parametrize("prompt, outputs, versions", [
    ("Two designs", ("cream_v1.png", "blue_v1.png"), {"cream": 1, "blue": 1}),
    ("Two versions", ("kitchen_v2.png", "kitchen_v3.png"), {"kitchen": 3}),
])
def test_one_turn_can_save_two_renderings_in_order(monkeypatch, prompt, outputs, versions):
    async def run():
        test = SessionTest(monkeypatch)
        await test.seed()
        ongoing = asyncio.create_task(test.run(prompt))
        await asyncio.wait_for(test.started.wait(), 4)
        try:
            # Give the fast second model call an opportunity to overtake the first.
            await asyncio.sleep(0)
            assert test.model_calls == [f"{prompt} 1"]
        finally:
            test.finish.set()
        events = await asyncio.wait_for(ongoing, 4)
        results = [part.function_response.response for event in events
                   for part in (event.content.parts if event.content else [])
                   if part.function_response]
        assert len(results) == 2 and all("successfully" in str(result) for result in results)
        assert test.model_calls == [f"{prompt} 1", f"{prompt} 2"]
        assert await test.files() == {"kitchen_v1.png", *outputs}
        state = (await test.sessions.get_session(**test.keys())).state
        assert state["asset_versions"] == versions
        assert state["last_generated_rendering"] == outputs[-1]
        for index, filename in enumerate(outputs, 1):
            design, number = filename.removesuffix(".png").rsplit("_v", 1)
            assert {"filename": filename, "version": int(number)} in state[f"{design}_history"]
            artifact = await test.artifacts.load_artifact(**test.keys(), filename=filename)
            assert artifact.inline_data.data == f"{prompt} {index}".encode()

    asyncio.run(run())


def test_alternatives_share_a_source_and_later_edits_use_the_latest_image(monkeypatch):
    async def run():
        test = SessionTest(monkeypatch, VariantModel)
        await test.seed(state={
            "last_generated_rendering": "kitchen_v1.png", "current_asset_name": "kitchen",
        })

        await test.run("Two alternatives")
        assert test.model_calls == ["Cream variant", "Navy variant", "Brighter variant"]
        assert test.image_sources == [[b"before"], [b"before"], [b"Navy variant"]]

        await test.run("Refine the latest")
        assert test.model_calls[-1] == "Later variant"
        assert test.image_sources[-1] == [b"Brighter variant"]
        assert await test.files() == {
            "kitchen_v1.png", "cream_v1.png", "navy_v1.png", "navy_v2.png", "navy_v3.png",
        }
        original = await test.artifacts.load_artifact(**test.keys(), filename="kitchen_v1.png")
        assert original.inline_data.data == b"before"
        session = await test.sessions.get_session(**test.keys())
        assert session.state["last_generated_rendering"] == "navy_v3.png"
        assert not any(key.startswith("temp:") for key in session.state)

    asyncio.run(run())


def test_cancelling_a_turn_discards_queued_render_calls(monkeypatch):
    async def run():
        test = SessionTest(monkeypatch)
        await test.seed()
        ongoing = asyncio.create_task(test.run("Two versions"))
        await asyncio.wait_for(test.started.wait(), 4)
        ongoing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await ongoing
        assert test.model_calls == ["Two versions 1"]
        assert await test.files() == {"kitchen_v1.png"}
        await test.run("Retry")
        assert await test.files() == {"kitchen_v1.png", "kitchen_v2.png"}

    asyncio.run(run())
