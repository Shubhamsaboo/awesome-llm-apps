# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""One Antigravity SDK conversation per actor. Only the driver calls Gemini."""

import asyncio
import os
import re
import secrets
from pathlib import Path

from signups import signup_rows, totals

from google.antigravity import (
    Agent,
    AgentBehavior,
    BuiltinTools,
    CapabilitiesConfig,
    LocalOpenAIAgentConfig,
    types,
)
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

WORKSPACE = Path.cwd()
SIGNUPS = WORKSPACE / "signup_clean.csv"
MODEL = "google/" + os.environ["GEMINI_MODEL"]


async def run_agent(state, action):
    save = action == "save"
    rows = "name,day\n" + "\n".join(signup_rows(state.number, updated=not save))
    if save:
        state.batch = secrets.token_hex(4)
        prompt = (
            f"Remember batch {state.batch} in this conversation only. Use the file tool "
            f"to save exactly this CSV (no batch ID) at {SIGNUPS}. Reply SAVED.\n{rows}"
        )
    else:
        if SIGNUPS.is_symlink() or SIGNUPS.read_text().strip() != rows:
            raise RuntimeError("Unexpected workspace contents on resume")
        prompt = (
            f"Use view_file to reopen {SIGNUPS}. The file changed. Reply with the batch "
            "ID from our conversation followed by the five daily signup counts from "
            "Monday through Friday. Space-separated, no labels or punctuation."
        )
    settings = LocalOpenAIAgentConfig(
        model=MODEL,
        base_url=f"http://127.0.0.1:{state.port}/v1",
        workspaces=[str(WORKSPACE)],
        save_dir=str(WORKSPACE.parent / "sessions"),
        app_data_dir=str(WORKSPACE.parent / "app"),
        conversation_id=state.session,
        session_continuation_mode=None
        if save
        else types.SessionContinuationMode.RESUME,
        capabilities=CapabilitiesConfig(
            enabled_tools=[
                BuiltinTools.CREATE_FILE if save else BuiltinTools.VIEW_FILE
            ],
            enable_subagents=False,
            agent_behavior=AgentBehavior.MINIMAL,
        ),
        system_instructions="Use only the requested file tool. Do not use Markdown.",
        budget_config=types.BudgetConfig(max_model_calls=6, max_tool_calls=4),
    )
    async with Agent(settings) as agent:
        response = await agent.chat(prompt)
        answer = (await response.text()).strip()
        if (
            not agent.conversation_id
            or response.stop_reason != types.StopReason.UNSPECIFIED
        ):
            raise RuntimeError("Antigravity did not finish the turn")
        if save:
            if SIGNUPS.is_symlink() or SIGNUPS.read_text().strip() != rows:
                raise RuntimeError("Expected the original ten signups")
            # The conversation alone cannot supply the new Friday total.
            SIGNUPS.write_text(rows + f"\nRae{state.number:03},Fri\n")
            state.session = agent.conversation_id
            return {"saved": SIGNUPS.name}
        if agent.conversation_id != state.session:
            raise RuntimeError("The conversation changed on resume")
        if answer.split() != [state.batch, *map(str, totals(state.number))]:
            raise RuntimeError("Wrong batch ID or daily counts")
        return {"counts": [int(value) for value in answer.split()[1:]]}


# The SDK talks to a loopback OpenAI-compatible endpoint. Each model request
# leaves the actor as a 202 response. No egress policy or cloud key is needed.
async def model_request(request):
    state = request.app.state
    if request.client.host != "127.0.0.1" or not state.busy:
        raise HTTPException(403)
    if request.method == "GET":
        return JSONResponse(
            {"object": "list", "data": [{"id": MODEL, "object": "model"}]}
        )
    reply = asyncio.get_running_loop().create_future()
    await state.events.put((await request.body(), reply))
    return await reply


async def drive(request):
    state = request.app.state
    action = request.path_params["action"]
    if action in ("save", "count"):
        if state.busy or (action == "save") != (state.session is None):
            raise HTTPException(409)
        if action == "save":
            number = request.headers.get("X-Agent-Number", "")
            if not re.fullmatch(r"[1-9][0-9]?|100", number):
                raise HTTPException(400)
            state.number = int(number)
        state.busy = True
        state.port = request.scope["server"][1]
        state.task = asyncio.create_task(
            asyncio.wait_for(run_agent(state, action), 210)
        )
        state.task.add_done_callback(lambda task: state.events.put_nowait((task, None)))
    elif (
        state.pending
        and action.isascii()
        and secrets.compare_digest(action, state.pending[0])
    ):
        _, reply = state.pending
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > 2**20:
                raise HTTPException(413)
        if reply.done():
            raise HTTPException(409)
        media = request.headers.get("content-type")
        if media not in ("application/json", "text/event-stream"):
            raise HTTPException(415)
        state.pending = None
        reply.set_result(Response(bytes(content), media_type=media))
    else:
        raise HTTPException(409)
    result, reply = await state.events.get()
    if reply is None:
        state.busy = False
        if error := result.exception():
            return JSONResponse({"error": type(error).__name__}, status_code=502)
        return JSONResponse(result.result())
    key = secrets.token_hex(16)
    state.pending = (key, reply)
    return Response(result, 202, headers={"X-Next": key}, media_type="application/json")


app = Starlette(
    routes=[
        Route("/readyz", lambda request: Response()),
        Route("/v1/models", model_request),
        Route("/v1/chat/completions", model_request, methods=["POST"]),
        Route("/{action}", drive, methods=["POST"]),
    ]
)
app.state.session = None
app.state.busy = False
app.state.pending = None
app.state.events = asyncio.Queue()
