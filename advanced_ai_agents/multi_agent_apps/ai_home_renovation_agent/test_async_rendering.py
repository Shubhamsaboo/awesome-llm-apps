"""Exercise real GenAI request/stream parsing without network access."""

import asyncio
import base64
import json
import threading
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
    generate = AsyncMock(return_value=stream())
    client.aio.models.generate_content_stream = generate
    client.aio.aclose = AsyncMock()
    monkeypatch.setattr(tools, "genai", SimpleNamespace(Client=lambda: client))
    monkeypatch.setenv("GOOGLE_API_KEY", "offline-test-key")
    return generate


@pytest.mark.parametrize("requested, output, source, target", [
    ("kitchen_vintage_v12.png", "kitchen_vintage", "kitchen_vintage_v2.png", "kitchen_vintage"),
    ("kitchen_v2.jpg", "kitchen", "kitchen_v2.png", "kitchen"),
    ("kitchen_v2.png", None, "kitchen_v2.png", "kitchen"),
    ("kitchen_v1.jpg", None, "kitchen_v1.png", "kitchen"),
    ("kitchen_vintage.png", None, "kitchen_vintage_v2.png", "kitchen_vintage"),
    ("kitchen_v2.png", "alternative", "kitchen_v2.png", "alternative"),
])
def test_edit_uses_the_requested_design(edit_stream, requested, output, source, target):
    versions = {"kitchen": 2, "kitchen_vintage": 2, "bathroom": 1}
    files = {name: f"{name}_v{v}.png" for name, v in versions.items()}
    images = {
        f: types.Part.from_bytes(data=f.encode(), mime_type="image/png")
        for f in [*files.values(), "kitchen_v1.png"]
    }
    state = {
        "asset_versions": versions.copy(), "asset_filenames": files.copy(),
        "current_asset_name": "bathroom", "last_generated_rendering": files["bathroom"],
    }
    delta = {}
    context = SimpleNamespace(
        state=State(state, delta),
        load_artifact=AsyncMock(side_effect=images.get),
        save_artifact=AsyncMock(return_value=0),
    )

    inputs = {"artifact_filename": requested, "prompt": "Make the cabinets cream"}
    if output:
        inputs["asset_name"] = output
    result = asyncio.run(tools.edit_renovation_rendering(context, inputs))

    assert "successfully" in result
    assert edit_stream.call_args.kwargs["contents"][0].parts[0].inline_data.data == source.encode()
    version = versions.get(target, 0) + 1
    saved = f"{target}_v{version}.png"
    context.save_artifact.assert_awaited_once()
    assert context.save_artifact.call_args.kwargs["filename"] == saved
    # Check what ADK will persist for the next turn.
    assert context.state.has_delta()
    assert delta["current_asset_name"] == target
    assert delta["last_generated_rendering"] == saved
    assert delta["asset_versions"] == {**versions, target: version}
    assert delta["asset_filenames"] == {**files, target: saved}
    assert delta[f"{target}_history"][-1] == {"version": version, "filename": saved}
    assert "bathroom_history" not in delta


def test_unavailable_design_does_not_edit_another_room(edit_stream):
    bathroom = types.Part.from_bytes(data=b"bathroom", mime_type="image/png")
    context = SimpleNamespace(
        state={"asset_filenames": {"kitchen": "kitchen_v2.png"},
               "last_generated_rendering": "bathroom_v1.png"},
        load_artifact=AsyncMock(side_effect={"bathroom_v1.png": bathroom}.get),
        save_artifact=AsyncMock(),
    )
    result = asyncio.run(tools.edit_renovation_rendering(
        context, {"artifact_filename": "kitchen_v2.jpg", "prompt": "Make the cabinets cream"},
    ))
    assert "Could not find rendering artifact" in result
    edit_stream.assert_not_called()
    context.save_artifact.assert_not_awaited()
