"""Exercise image tools through ADK's real typed function-call dispatch."""

import base64
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from google import genai
from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types

import tools


class ToolCallModel(BaseLlm):
    model: str = "offline-tool-dispatch"

    async def generate_content_async(self, llm_request, stream=False):
        latest = llm_request.contents[-1]
        if any(part.function_response for part in latest.parts):
            content = types.Content(role="model", parts=[types.Part(text="Done")])
        else:
            call = json.loads(latest.parts[0].text)
            content = types.Content(role="model", parts=[types.Part(
                function_call=types.FunctionCall(name=call["name"], args={"inputs": call["inputs"]})
            )])
        yield LlmResponse(content=content)


class TypedToolInputTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests = []
        self.image = b"offline image response"

        def respond(request):
            self.assertEqual(request.url.host, "generation.invalid")
            self.requests.append(request)
            if "streamGenerateContent" in request.url.path:
                payload = {"candidates": [{"content": {"role": "model", "parts": [{
                    "inlineData": {"mimeType": "image/png", "data": base64.b64encode(self.image).decode()},
                }]}}]}
                return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                      text=f"data: {json.dumps(payload)}\n\n")
            return httpx.Response(200, json={"candidates": [{"content": {
                "role": "model", "parts": [{"text": "Refined landing-page layout"}],
            }}]})

        self.http = httpx.Client(transport=httpx.MockTransport(respond))
        self.async_http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        self.sdk = genai.Client(api_key="offline-test-key", http_options=types.HttpOptions(
            base_url="https://generation.invalid", httpx_client=self.http,
            httpx_async_client=self.async_http,
        ))
        self.environment = patch.dict(os.environ, {"GOOGLE_API_KEY": "offline-test-key"})
        self.environment.start()
        self.factory = patch.object(tools, "genai", SimpleNamespace(Client=lambda: self.sdk))
        self.factory.start()

    async def asyncTearDown(self):
        self.factory.stop()
        self.environment.stop()
        await self.sdk.aio.aclose()
        self.sdk.close()
        self.http.close()

    def make_runner(self):
        agent = LlmAgent(name="ImageToolTest", model=ToolCallModel(), tools=[
            tools.generate_improved_landing_page, tools.edit_landing_page_image,
        ])
        return InMemoryRunner(agent=agent, app_name="uiux_test")

    async def invoke(self, runner, name, inputs):
        message = types.Content(role="user", parts=[types.Part(
            text=json.dumps({"name": name, "inputs": inputs})
        )])
        responses = []
        async for event in runner.run_async(user_id="designer", session_id="design", new_message=message):
            for part in event.content.parts if event.content else []:
                if part.function_response:
                    responses.append(part.function_response.response)
        self.assertEqual(len(responses), 1)
        return responses[0]["result"]

    async def test_registered_generation_tool_saves_image_from_typed_arguments(self):
        async with self.make_runner() as runner:
            await runner.session_service.create_session(app_name="uiux_test", user_id="designer",
                                                        session_id="design")
            result = await self.invoke(runner, "generate_improved_landing_page", {
                "prompt": "Make the product heading readable", "asset_name": "homepage",
            })
            self.assertIn("generated successfully", result)
            self.assertIn("homepage_v1.png", result)
            saved = await runner.artifact_service.load_artifact(
                app_name="uiux_test", user_id="designer", session_id="design", filename="homepage_v1.png",
            )
            self.assertEqual(saved.inline_data.data, self.image)
            session = await runner.session_service.get_session(app_name="uiux_test", user_id="designer",
                                                              session_id="design")
            self.assertEqual(session.state["asset_versions"], {"homepage": 1})
            self.assertEqual(session.state["last_generated_landing_page"], "homepage_v1.png")
            self.assertEqual(len(self.requests), 2)

    async def test_registered_edit_tool_loads_reference_and_saves_the_next_version(self):
        async with self.make_runner() as runner:
            await runner.session_service.create_session(app_name="uiux_test", user_id="designer",
                                                        session_id="design", state={
                "asset_versions": {"homepage": 3}, "asset_filenames": {"homepage": "homepage_v3.png"},
                "current_asset_name": "homepage",
            })
            await runner.artifact_service.save_artifact(
                app_name="uiux_test", user_id="designer", session_id="design", filename="homepage_v3.png",
                artifact=types.Part.from_bytes(data=b"reference image", mime_type="image/png"),
            )
            result = await self.invoke(runner, "edit_landing_page_image", {
                "artifact_filename": "homepage_v3.png", "prompt": "Increase the button contrast",
            })
            self.assertIn("edited successfully", result)
            self.assertIn("homepage_v4.png", result)
            saved = await runner.artifact_service.load_artifact(
                app_name="uiux_test", user_id="designer", session_id="design", filename="homepage_v4.png",
            )
            self.assertEqual(saved.inline_data.data, self.image)
            session = await runner.session_service.get_session(app_name="uiux_test", user_id="designer",
                                                              session_id="design")
            self.assertEqual(session.state["asset_versions"], {"homepage": 4})
            self.assertEqual(session.state["last_edited_landing_page"], "homepage_v4.png")
            self.assertIn(base64.b64encode(b"reference image").decode(), self.requests[0].content.decode())
            self.assertEqual(len(self.requests), 1)


if __name__ == "__main__":
    unittest.main()
