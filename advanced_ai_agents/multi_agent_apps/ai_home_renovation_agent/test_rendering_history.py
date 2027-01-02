"""Offline edit scenarios using ADK's actual tools, sessions and artifact storage."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from google.adk.agents import Agent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.artifacts import InMemoryArtifactService
from google.adk.events import Event
from google.adk.sessions import InMemorySessionService
from google.adk.tools import FunctionTool, ToolContext
from google.genai import types

from . import tools


class RenderingSession:
    keys = {"app_name": "renovation", "user_id": "test", "session_id": "local"}

    def __init__(self):
        self.sessions = InMemorySessionService()
        self.artifacts = InMemoryArtifactService()

    async def create(self, state=None, filenames=()):
        await self.sessions.create_session(**self.keys, state=state)
        for filename in filenames:
            await self.artifacts.save_artifact(
                **self.keys, filename=filename, artifact=self.image(filename.encode())
            )

    @staticmethod
    def image(data):
        return types.Part.from_bytes(data=data, mime_type="image/png")

    async def session(self):
        return await self.sessions.get_session(**self.keys)

    async def files(self):
        return {
            name: (await self.artifacts.load_artifact(**self.keys, filename=name)).inline_data.data
            for name in await self.artifacts.list_artifact_keys(**self.keys)
        }

    async def call(self, tool, **inputs):
        session = await self.session()
        invocation = InvocationContext(
            invocation_id=f"turn-{len(session.events)}",
            agent=Agent(name="Renovation"),
            artifact_service=self.artifacts,
            session_service=self.sessions,
            session=session,
        )
        context = ToolContext(invocation)
        args = {"inputs": {"prompt": "Make the cabinets cream", **inputs}} if inputs else {}
        result = await FunctionTool(tool).run_async(args=args, tool_context=context)
        await self.sessions.append_event(
            session, Event(invocation_id=invocation.invocation_id, author="Renovation",
                           actions=context.actions)
        )
        return result

    async def generate(self, name):
        return await self.call(tools.generate_renovation_rendering, asset_name=name)

    async def edit(self, **inputs):
        return await self.call(tools.edit_renovation_rendering, prompt="Make the cabinets cream", **inputs)


@pytest.fixture
def model_inputs(monkeypatch):
    received = []

    async def stream(**kwargs):
        parts = kwargs["contents"][0].parts
        received.append(tuple(p.inline_data.data for p in parts if p.inline_data))

        async def chunks():
            image = RenderingSession.image(f"synthetic-result-{len(received)}".encode())
            yield types.GenerateContentResponse(candidates=[
                types.Candidate(content=types.Content(parts=[image])),
            ])

        return chunks()

    def client():
        return SimpleNamespace(
            aio=SimpleNamespace(
                models=SimpleNamespace(
                    generate_content=AsyncMock(return_value=SimpleNamespace(text="Cream cabinets")),
                    generate_content_stream=stream,
                ),
                aclose=AsyncMock(),
            ),
            close=lambda: None,
        )

    monkeypatch.setattr(tools, "genai", SimpleNamespace(Client=client))
    monkeypatch.setenv("GOOGLE_API_KEY", "offline-test-key")
    return received


def test_revisit_older_version_after_room_switch_and_save_a_copy(model_inputs):
    async def run():
        session = RenderingSession()
        await session.create()
        assert "successfully" in await session.generate("plan")
        assert "successfully" in await session.edit(artifact_filename="")
        assert "successfully" in await session.generate("plan_v2")
        before = await session.files()

        for source, output in [("plan_V2.JPG", {"asset_name": "alternative"}),
                               ("plan_v1.png", {}), ("plan_v2_v1.png", {})]:
            assert "successfully" in await session.edit(artifact_filename=source, **output)

        assert model_inputs[-3:] == [(before[name],) for name in
                                     ("plan_v2.png", "plan_v1.png", "plan_v2_v1.png")]
        assert set(await session.files()) - set(before) == {
            "alternative_v1.png", "plan_v3.png", "plan_v2_v2.png",
        }
        state = (await session.session()).state
        assert state["asset_versions"] == {"plan": 3, "plan_v2": 2, "alternative": 1}
        assert [x["filename"] for x in state["plan_history"]] == [
            "plan_v1.png", "plan_v2.png", "plan_v3.png",
        ]

    asyncio.run(run())


def test_legacy_file_outside_history_is_editable_and_reserves_its_version(model_inputs):
    async def run():
        session = RenderingSession()
        # This is the state ADK 1.x persisted after v2 and a subsequent room switch.
        await session.create({
            "asset_versions": {"kitchen": 1},
            "asset_filenames": {"kitchen": "kitchen_v1.png"},
            "kitchen_history": [{"filename": "kitchen_v1.png", "version": 1}],
            "bathroom_history": [{"filename": "bathroom_v1.png", "version": 1}],
            "current_asset_name": "bathroom", "last_generated_rendering": "bathroom_v1.png",
        }, ("kitchen_v1.png", "kitchen_v2.png", "bathroom_v1.png"))

        visible = await session.call(tools.list_renovation_renderings)
        assert "kitchen_v2.png" in visible
        old = await session.files()
        assert "successfully" in await session.edit(
            artifact_filename="kitchen_v2.png", asset_name="alternative"
        )
        assert model_inputs[-1] == (old["kitchen_v2.png"],)
        assert "successfully" in await session.edit(artifact_filename="kitchen_v1.png")
        assert model_inputs[-1] == (old["kitchen_v1.png"],)
        after = await session.files()
        assert set(after) - set(old) == {"alternative_v1.png", "kitchen_v3.png"}
        assert all(after[name] == data for name, data in old.items())

    asyncio.run(run())


def test_incomplete_history_and_unrelated_text_counter_survive_edit_and_generate(model_inputs):
    async def run():
        session = RenderingSession()
        initial = {
            "asset_versions": {"kitchen": 1, "bathroom": "2"},
            "kitchen_history": [{"version": 1}],
            "bathroom_history": [{"filename": "bathroom_v2.png", "version": "2"}],
            "last_generated_rendering": "kitchen_v1.png", "current_asset_name": "kitchen",
        }
        await session.create(initial, ("kitchen_v1.png", "bathroom_v2.png"))
        assert "successfully" in await session.edit(artifact_filename="kitchen_v1.png")
        assert model_inputs[-1] == (b"kitchen_v1.png",)
        assert "successfully" in await session.generate("kitchen")
        state = (await session.session()).state
        assert state["asset_versions"] == {"kitchen": 3, "bathroom": "2"}
        assert state["bathroom_history"] == initial["bathroom_history"]
        assert state["last_generated_rendering"] == "kitchen_v3.png"
        assert state["kitchen_history"][-2:] == [
            {"filename": "kitchen_v2.png", "version": 2},
            {"filename": "kitchen_v3.png", "version": 3},
        ]

    asyncio.run(run())


@pytest.mark.parametrize("filename", ["kitchen_v2_final.png", "kitchen_v4.png", "plan_v2.png", "kitchen_v2.png"])
def test_unclear_selection_leaves_files_and_state_unchanged(model_inputs, filename):
    async def run():
        session = RenderingSession()
        await session.create({
            "last_generated_rendering": "bathroom_v1.png", "current_asset_name": "bathroom",
            "plan_history": [{"filename": "plan_v2.png", "version": 2}],
            "other_history": [{"filename": "plan_v2.png", "version": 1},
                              {"filename": "kitchen_v2.png", "version": 2}],
        }, ("bathroom_v1.png", "kitchen_v2.png", "plan_v2.png"))
        old, files = deepcopy((await session.session()).state), await session.files()

        response = await session.edit(artifact_filename=filename, asset_name="kitchen")

        assert "select" in response.lower()
        assert not model_inputs
        assert await session.files() == files
        assert (await session.session()).state == old

    asyncio.run(run())


def test_rewound_artifact_does_not_appear_as_an_available_image(model_inputs):
    async def run():
        session = RenderingSession()
        await session.create({}, ("kitchen_v1.png",))
        # ADK writes an empty artifact revision when rewinding past creation.
        await session.artifacts.save_artifact(
            **session.keys, filename="kitchen_v2.png",
            artifact=types.Part.from_bytes(data=b"", mime_type="application/octet-stream"),
        )
        result = await session.call(tools.list_renovation_renderings)
        assert "kitchen_v1.png" in result and "kitchen_v2.png" not in result
        response = await session.edit(artifact_filename="kitchen_v2.png")
        assert "Could not load" in response
        assert not model_inputs and (await session.session()).state == {}

    asyncio.run(run())


def test_one_unreadable_rendering_keeps_other_choices_available(monkeypatch, model_inputs):
    async def run():
        session = RenderingSession()
        initial = {
            "asset_filenames": {"kitchen": "kitchen_v2.png", "bathroom": "bathroom_v1.png"},
            "current_asset_name": "bathroom",
            "last_generated_rendering": "bathroom_v1.png",
        }
        await session.create(initial, ("kitchen_v1.png", "kitchen_v2.png", "bathroom_v1.png"))
        files = await session.files()
        load = type(session.artifacts).load_artifact

        async def load_with_one_error(service, *, filename, **kwargs):
            if filename == "kitchen_v1.png":
                raise OSError("historical rendering is unreadable")
            return await load(service, filename=filename, **kwargs)

        with monkeypatch.context() as failing:
            failing.setattr(type(session.artifacts), "load_artifact", load_with_one_error)
            available = await session.call(tools.list_renovation_renderings)
            assert "kitchen_v2.png" in available and "bathroom_v1.png" in available
            assert "kitchen_v1.png" not in available

            clarification = await session.edit(artifact_filename="kitchen_v22.png")
            assert "select an exact rendering filename" in clarification
            assert available in clarification

            unreadable = await session.edit(artifact_filename="kitchen_v1.png")
            assert "Could not load kitchen_v1.png" in unreadable
            assert not model_inputs and (await session.session()).state == initial

            assert "successfully" in await session.edit(
                artifact_filename="kitchen_v2.png", asset_name="alternative"
            )
            assert model_inputs == [(files["kitchen_v2.png"],)]

        assert await session.files() == {**files, "alternative_v1.png": b"synthetic-result-1"}

    asyncio.run(run())


def test_failed_save_keeps_last_version_and_allows_retry(monkeypatch, model_inputs):
    async def run():
        session = RenderingSession()
        await session.create()
        assert "successfully" in await session.generate("kitchen")
        save = type(session.artifacts).save_artifact

        with monkeypatch.context() as failing:
            failing.setattr(type(session.artifacts), "save_artifact",
                            AsyncMock(side_effect=OSError("test storage unavailable")))
            old, files = deepcopy((await session.session()).state), await session.files()
            response = await session.edit()
            assert "test storage unavailable" in response
            assert (await session.session()).state == old
            assert await session.files() == files

        assert type(session.artifacts).save_artifact is save
        assert "successfully" in await session.edit()
        assert (await session.session()).state["last_generated_rendering"] == "kitchen_v2.png"

    asyncio.run(run())


def test_pasted_name_and_null_fallback_keep_the_correct_source(model_inputs):
    async def run():
        session = RenderingSession()
        await session.create({}, ("kitchen_v1.png",))
        result = await session.edit()
        assert "select" in result.lower() and "kitchen_v1.png" in result
        assert not model_inputs
        assert "successfully" in await session.edit(artifact_filename=" kitchen_v1.png ")
        assert model_inputs[-1] == (b"kitchen_v1.png",)
        assert "successfully" in await session.edit(artifact_filename=None)
        assert (await session.session()).state["last_generated_rendering"] == "kitchen_v3.png"

    asyncio.run(run())


@pytest.mark.parametrize("generate", [True, False], ids=["generate", "edit"])
def test_missing_explicit_reference_stops_and_valid_reference_is_kept(model_inputs, generate):
    async def run():
        session = RenderingSession()
        await session.create({
            "last_generated_rendering": "kitchen_v1.png", "current_asset_name": "kitchen",
            "latest_reference_image": "sample.png",
        }, ("kitchen_v1.png", "sample.png"))
        old, files = deepcopy((await session.session()).state), await session.files()
        if generate:
            tool = tools.generate_renovation_rendering
            args = {"asset_name": "kitchen", "inspiration_image": "missing.png"}
            reference_key = "inspiration_image"
        else:
            tool = tools.edit_renovation_rendering
            args = {"artifact_filename": "kitchen_v1.png", "reference_image_filename": "missing.png"}
            reference_key = "reference_image_filename"
        result = await session.call(tool, prompt="Match my sample.", **args)
        assert "Could not load the reference" in result
        assert not model_inputs and (await session.session()).state == old
        assert await session.files() == files

        args[reference_key] = "latest"
        assert "successfully" in await session.call(tool, prompt="Match my sample.", **args)
        assert model_inputs[-1] == ((b"sample.png",) if generate else (b"kitchen_v1.png", b"sample.png"))
        assert (await session.session()).state["last_generated_rendering"] == "kitchen_v2.png"

    asyncio.run(run())


@pytest.mark.parametrize("generate", [True, False], ids=["generate", "edit"])
def test_final_image_wins_over_a_non_image_binary_part(monkeypatch, model_inputs, generate):
    async def run():
        session = RenderingSession()
        await session.create({}, ("kitchen_v1.png",))
        original_client = tools.genai.Client

        def client():
            wrapped = original_client()

            async def stream(**unused):
                async def chunks():
                    yield types.GenerateContentResponse(candidates=[types.Candidate(
                        content=types.Content(parts=[
                            types.Part.from_bytes(data=b"interim", mime_type="text/plain"),
                            session.image(b"the actual rendering"),
                        ])
                    )])
                return chunks()

            wrapped.aio.models.generate_content_stream = stream
            return wrapped

        monkeypatch.setattr(tools.genai, "Client", client)
        if generate:
            response = await session.generate("kitchen")
        else:
            response = await session.edit(artifact_filename="kitchen_v1.png")
        assert "successfully" in response
        assert (await session.files())["kitchen_v2.png"] == b"the actual rendering"

    asyncio.run(run())


def test_latest_inspiration_is_not_used_for_room_layout(model_inputs):
    async def run():
        session = RenderingSession()
        await session.create({"latest_reference_image": "tiles.png"}, ("tiles.png", "room.png"))
        before = await session.files()

        result = await session.call(tools.generate_renovation_rendering, current_room_photo="latest")

        assert "Could not load the reference" in result
        assert not model_inputs and await session.files() == before
        result = await session.call(
            tools.generate_renovation_rendering, current_room_photo="room.png", inspiration_image="latest"
        )
        assert "successfully" in result
        assert model_inputs == [(b"room.png", b"tiles.png")]

    asyncio.run(run())
