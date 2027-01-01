"""Exercise real GenAI request/stream parsing without network access."""

import asyncio
import base64
import json
import threading
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from google import genai
from google.adk.sessions.state import State
from google.genai import types

from . import tools


@pytest.mark.parametrize("editing", [False, True], ids=["generate", "edit"])
@pytest.mark.parametrize("outcome", ["complete", "cancel", "error"])
def test_rendering_keeps_model_io_responsive_and_closes_clients(monkeypatch, editing, outcome):
    async def run():
        progress_during_io = []
        image_bytes = b"offline-model-rendering"
        request_started = asyncio.Event()

        def response(request):
            if ":streamGenerateContent" in request.url.path:
                chunk = {"candidates": [{"content": {"role": "model", "parts": [
                    {"text": "Rendering ready"},
                    {"inlineData": {"mimeType": "image/png",
                                    "data": base64.b64encode(image_bytes).decode()}},
                ]}}]}
                return httpx.Response(
                    200, headers={"content-type": "text/event-stream"},
                    content=f"data: {json.dumps(chunk)}\n\n".encode(),
                )
            return httpx.Response(200, json={"candidates": [{"content": {
                "role": "model", "parts": [{"text": "A room rendering"}]
            }}]})

        def handle_sync(request):
            # A task on the same loop cannot progress while synchronous I/O waits.
            progressed = threading.Event()
            asyncio.get_running_loop().call_soon(progressed.set)
            progress_during_io.append(progressed.wait(timeout=1))
            return response(request)

        async def handle_async(request):
            if outcome == "error":
                raise RuntimeError("offline transport failure")
            if outcome == "cancel":
                request_started.set()
                await asyncio.Event().wait()
            progressed = threading.Event()
            asyncio.get_running_loop().call_soon(progressed.set)
            progress_during_io.append(await asyncio.to_thread(progressed.wait, 1))
            return response(request)

        client = genai.Client(api_key="offline-test-key", http_options=types.HttpOptions(
            base_url="https://example.invalid",
            client_args={"transport": httpx.MockTransport(handle_sync)},
            async_client_args={"transport": httpx.MockTransport(handle_async)},
        ))
        close_async = AsyncMock(wraps=client.aio.aclose)
        close_sync = Mock(wraps=client.close)
        monkeypatch.setattr(client.aio, "aclose", close_async)
        monkeypatch.setattr(client, "close", close_sync)
        # Keep the SDK's own Client type intact; replace only this app's factory.
        monkeypatch.setattr(tools, "genai", SimpleNamespace(Client=lambda: client))
        monkeypatch.setenv("GOOGLE_API_KEY", "offline-test-key")
        context = SimpleNamespace(
            state={"asset_versions": {"kitchen": 1}, "current_asset_name": "kitchen",
                   "last_generated_rendering": "kitchen_v1.png"} if editing else {},
            save_artifact=AsyncMock(return_value=0),
            load_artifact=AsyncMock(return_value=types.Part.from_bytes(
                data=b"previous-rendering", mime_type="image/png"
            )),
        )
        try:
            if editing:
                operation = tools.edit_renovation_rendering(
                    context, tools.EditRenovationRenderingInput(prompt="Blue cabinets")
                )
            else:
                operation = tools.generate_renovation_rendering(
                    context, tools.GenerateRenovationRenderingInput(
                        prompt="A kitchen", asset_name="kitchen"
                    )
                )
            if outcome == "cancel":
                task = asyncio.create_task(operation)
                try:
                    await asyncio.wait_for(request_started.wait(), timeout=3)
                finally:
                    task.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await task
                context.save_artifact.assert_not_awaited()
            elif outcome == "error":
                result = await operation
                assert "An error occurred" in result
                assert "offline transport failure" in result
                context.save_artifact.assert_not_awaited()
            else:
                result = await operation
                assert "successfully" in result
                assert progress_during_io == ([True] if editing else [True, True])
                context.save_artifact.assert_awaited_once()
                saved = context.save_artifact.call_args.kwargs
                assert saved["artifact"].inline_data.data == image_bytes
                assert saved["filename"] == ("kitchen_v2.png" if editing else "kitchen_v1.png")
            close_async.assert_awaited_once()
            close_sync.assert_called_once()
        finally:
            await client.aio.aclose()
            client.close()

    asyncio.run(run())


def test_model_defaults_and_env_overrides(monkeypatch):
    from pathlib import Path
    from . import agent as agent_module

    for var in ("GEMINI_FLASH_MODEL", "GEMINI_PRO_MODEL", "GEMINI_IMAGE_MODEL"):
        monkeypatch.delenv(var, raising=False)

    assert agent_module.get_gemini_flash_model() == "gemini-3.8-flash"
    assert tools.get_gemini_pro_model() == "gemini-3.1-pro-preview"
    assert tools.get_gemini_image_model() == "gemini-3-pro-image"

    monkeypatch.setenv("GEMINI_FLASH_MODEL", " gemini-custom-flash ")
    monkeypatch.setenv("GEMINI_PRO_MODEL", " gemini-custom-pro ")
    monkeypatch.setenv("GEMINI_IMAGE_MODEL", " gemini-custom-image ")

    assert agent_module.get_gemini_flash_model() == "gemini-custom-flash"
    assert tools.get_gemini_pro_model() == "gemini-custom-pro"
    assert tools.get_gemini_image_model() == "gemini-custom-image"

    app_dir = Path(__file__).resolve().parent
    for filename in ("agent.py", "tools.py"):
        source = (app_dir / filename).read_text(encoding="utf-8")
        assert "gemini-3-pro-preview" not in source
        assert "gemini-3-pro-image-preview" not in source


def test_rendering_requests_use_configured_models(monkeypatch):
    async def run():
        seen_paths = []
        image_bytes = b"offline-model-rendering"

        async def handle_async(request):
            seen_paths.append(request.url.path)
            if ":streamGenerateContent" in request.url.path:
                chunk = {"candidates": [{"content": {"role": "model", "parts": [
                    {"inlineData": {"mimeType": "image/png",
                                    "data": base64.b64encode(image_bytes).decode()}},
                ]}}]}
                return httpx.Response(
                    200, headers={"content-type": "text/event-stream"},
                    content=f"data: {json.dumps(chunk)}\n\n".encode(),
                )
            return httpx.Response(200, json={"candidates": [{"content": {
                "role": "model", "parts": [{"text": "A room rendering"}]
            }}]})

        client = genai.Client(api_key="offline-test-key", http_options=types.HttpOptions(
            base_url="https://example.invalid",
            async_client_args={"transport": httpx.MockTransport(handle_async)},
        ))
        monkeypatch.setattr(tools, "genai", SimpleNamespace(Client=lambda: client))
        monkeypatch.setenv("GOOGLE_API_KEY", "offline-test-key")
        monkeypatch.delenv("GEMINI_PRO_MODEL", raising=False)
        monkeypatch.delenv("GEMINI_IMAGE_MODEL", raising=False)
        context = SimpleNamespace(state={}, save_artifact=AsyncMock(return_value=0))
        try:
            result = await tools.generate_renovation_rendering(
                context,
                tools.GenerateRenovationRenderingInput(prompt="A kitchen", asset_name="kitchen"),
            )
            assert "successfully" in result
            assert any("models/gemini-3.1-pro-preview" in p for p in seen_paths), seen_paths
            assert any("models/gemini-3-pro-image" in p for p in seen_paths), seen_paths
        finally:
            await client.aio.aclose()
            client.close()

    asyncio.run(run())


@pytest.fixture
def edit_stream(monkeypatch):
    async def stream():
        edited = types.Part.from_bytes(data=b"edited", mime_type="image/png")
        yield types.GenerateContentResponse(candidates=[
            types.Candidate(content=types.Content(parts=[edited])),
        ])

    client = Mock()
    generate = AsyncMock(side_effect=lambda **kwargs: stream())
    client.aio.models.generate_content_stream = generate
    client.aio.aclose = AsyncMock()
    monkeypatch.setattr(tools, "genai", SimpleNamespace(Client=lambda: client))
    monkeypatch.setenv("GOOGLE_API_KEY", "offline-test-key")
    return generate


@pytest.fixture
def rooms():
    versions = {"kitchen": 2, "kitchen_vintage": 1, "bathroom": 1, "plan": 3, "plan_v2": 1}
    files = {name: f"{name}_v{v}.png" for name, v in versions.items()}
    state = {
        "asset_versions": versions, "asset_filenames": files,
        "current_asset_name": "bathroom", "last_generated_rendering": files["bathroom"],
        "plan_history": [{"version": v, "filename": f"plan_v{v}.png"} for v in (1, 2, 3)],
    }
    images = {
        f: types.Part.from_bytes(data=f.encode(), mime_type="image/png")
        for f in [*files.values(), "plan_v2.png"]
    }
    return SimpleNamespace(
        state=state,
        load_artifact=AsyncMock(side_effect=images.get),
        save_artifact=AsyncMock(return_value=0),
    )


@pytest.mark.parametrize("requested, output, source, target", [
    ("kitchen_v2.jpg", "kitchen", "kitchen_v2.png", "kitchen"),
    ("kitchen_V2.png", None, "kitchen_v2.png", "kitchen"),
    ("kitchen_vintage_v1.png", None, "kitchen_vintage_v1.png", "kitchen_vintage"),
    ("plan_v2.png", None, "plan_v2.png", "plan"),
    ("plan_v2.jpg", "copy", "plan_v2.png", "copy"),
    ("plan_v2_v1.png", None, "plan_v2_v1.png", "plan_v2"),
    (None, None, "bathroom_v1.png", "bathroom"),
])
def test_edit_uses_the_selected_version(rooms, edit_stream, requested, output, source, target):
    inputs = {"prompt": "Make the cabinets cream"}
    if requested:
        inputs["artifact_filename"] = requested
    if output:
        inputs["asset_name"] = output
    versions = rooms.state["asset_versions"].copy()
    files = rooms.state["asset_filenames"].copy()
    delta = {}
    rooms.state = State(rooms.state, delta)
    result = asyncio.run(tools.edit_renovation_rendering(rooms, inputs))

    assert "successfully" in result
    assert edit_stream.call_args.kwargs["contents"][0].parts[0].inline_data.data == source.encode()
    version = versions.get(target, 0) + 1
    saved = f"{target}_v{version}.png"
    rooms.save_artifact.assert_awaited_once()
    assert rooms.save_artifact.call_args.kwargs["filename"] == saved
    assert rooms.state.has_delta()
    assert delta["asset_versions"] == {**versions, target: version}
    assert delta["asset_filenames"] == {**files, target: saved}
    assert delta[f"{target}_history"][-1] == {"version": version, "filename": saved}


@pytest.mark.parametrize("filename", [
    "kitchen_v2_final.png", "unknown_v3.png", "kitchen_vintage_v12.png", "",
    "plan_v1.png",  # recorded but unavailable
    "plan_v2.png",  # two owners in the history below
])
def test_unclear_selection_leaves_all_rooms_untouched(rooms, edit_stream, filename):
    if filename == "plan_v2.png":
        rooms.state["kitchen_history"] = [{"version": 1, "filename": "plan_v2.png"}]
    before = deepcopy(rooms.state)
    result = asyncio.run(tools.edit_renovation_rendering(
        rooms, {"artifact_filename": filename, "asset_name": "alternative", "prompt": "Cream cabinets"},
    ))
    assert "select" in result.lower()
    edit_stream.assert_not_called()
    rooms.save_artifact.assert_not_awaited()
    assert rooms.state == before


def test_save_as_preserves_the_original_in_an_older_session(rooms, edit_stream):
    # ADK 1.x could persist the last filename while both maps still point to v1.
    rooms.state.update(current_asset_name="kitchen", last_generated_rendering="kitchen_v2.png")
    rooms.state["asset_versions"]["kitchen"] = 1
    rooms.state["asset_filenames"]["kitchen"] = "kitchen_v1.png"
    rooms.state["kitchen_history"] = [{"version": 1, "filename": "kitchen_v1.png"}]
    inputs = {"artifact_filename": "kitchen_v2.png", "prompt": "Cream cabinets"}
    for output in ({"asset_name": "copy"}, {}):
        delta = {}
        persisted = rooms.state
        rooms.state = State(deepcopy(persisted), delta)
        result = asyncio.run(tools.edit_renovation_rendering(rooms, {**inputs, **output}))
        assert "successfully" in result
        assert edit_stream.call_args.kwargs["contents"][0].parts[0].inline_data.data == b"kitchen_v2.png"
        rooms.state = {**persisted, **delta}

    assert [call.kwargs["filename"] for call in rooms.save_artifact.await_args_list] == [
        "copy_v1.png", "kitchen_v3.png",
    ]
    assert [row["version"] for row in rooms.state["kitchen_history"]] == [1, 2, 3]
