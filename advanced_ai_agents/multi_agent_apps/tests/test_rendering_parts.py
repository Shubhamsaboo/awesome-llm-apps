"""Exercise the actual rendering tools with SDK-native multipart replies."""
import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from google.genai import types
import pytest


ROOT = Path(__file__).parents[1]
TOOLS = [
    ("ai_home_renovation_agent/tools.py", "generate_renovation_rendering"),
    ("ai_home_renovation_agent/tools.py", "edit_renovation_rendering"),
    ("agent_teams/multimodal_uiux_feedback_agent_team/tools.py", "generate_improved_landing_page"),
    ("agent_teams/multimodal_uiux_feedback_agent_team/tools.py", "edit_landing_page_image"),
]


def image(data=b"final image", *, thought=False):
    return types.Part(inline_data=types.Blob(data=data, mime_type="image/png"), thought=thought)


def response(parts):
    return types.GenerateContentResponse(candidates=[
        types.Candidate(content=types.Content(role="model", parts=parts)),
    ])


@pytest.mark.parametrize("path,tool_name", TOOLS)
@pytest.mark.parametrize("scenario", ["image_only", "text_before_image", "thought_preview", "empty_chunks"])
def test_final_image_is_saved_from_the_complete_part_list(path, tool_name, scenario, monkeypatch):
    spec = importlib.util.spec_from_file_location("rendering_tools_" + tool_name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test-key")
    if scenario == "text_before_image":
        chunks = [response([types.Part(text="Here is the rendering."), image()])]
    elif scenario == "thought_preview":
        chunks = [response([image(b"draft preview", thought=True)]), response([image()])]
    elif scenario == "empty_chunks":
        chunks = [types.GenerateContentResponse(candidates=[]), response([]), response([image()])]
    else:
        chunks = [response([image()])]

    saved = []

    async def save_artifact(**kwargs):
        saved.append(kwargs)
        return 0  # ADK's filename revision is separate from our asset version.

    async def load_artifact(filename):
        return image(b"reference image")

    context = SimpleNamespace(
        state={"asset_versions": {"sample": 1}, "current_asset_name": "sample"},
        save_artifact=save_artifact, load_artifact=load_artifact,
        list_artifacts=AsyncMock(return_value=["sample_v1.png"]),
    )
    client = SimpleNamespace(models=SimpleNamespace(
        generate_content=lambda **_: SimpleNamespace(text="A bright rendering"),
        generate_content_stream=lambda **_: iter(chunks),
    ))

    async def async_chunks():
        for chunk in chunks:
            yield chunk

    client.aio = SimpleNamespace(models=SimpleNamespace(
        generate_content=AsyncMock(return_value=SimpleNamespace(text="A bright rendering")),
        generate_content_stream=AsyncMock(side_effect=lambda **_: async_chunks()),
    ), aclose=AsyncMock())
    client.close = Mock()
    inputs = {"prompt": "Make the design brighter", "asset_name": "sample"}
    if tool_name.startswith("edit_"):
        inputs["artifact_filename"] = "sample_v1.png"
    with patch.object(module.genai, "Client", return_value=client):
        result = asyncio.run(getattr(module, tool_name)(context, inputs))
    assert len(saved) == 1, result
    assert saved[0]["artifact"].inline_data.data == b"final image"
    assert saved[0]["artifact"].inline_data.mime_type == "image/png"
    assert saved[0]["filename"] == "sample_v2.png"
    assert context.state["asset_versions"]["sample"] == 2
