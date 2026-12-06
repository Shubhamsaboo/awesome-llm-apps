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

        sync_http = httpx.Client(transport=httpx.MockTransport(handle_sync))
        async_http = httpx.AsyncClient(transport=httpx.MockTransport(handle_async))
        client = genai.Client(api_key="offline-test-key", http_options=types.HttpOptions(
            base_url="https://example.invalid", httpx_client=sync_http,
            httpx_async_client=async_http,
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
            # The SDK deliberately leaves caller-supplied HTTP clients owned here.
            sync_http.close()
            await async_http.aclose()

    asyncio.run(run())
