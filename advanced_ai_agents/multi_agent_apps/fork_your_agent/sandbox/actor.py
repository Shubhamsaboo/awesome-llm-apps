"""One live Antigravity SDK session inside a gVisor sandbox.

The sandbox has no network and no API key. Each model request leaves as a 202
response, and the driver on the host sends the answer back through /reply.
"""

import asyncio
import os
import random
import secrets

from google.antigravity import (
    Agent,
    AgentBehavior,
    BuiltinTools,
    CapabilitiesConfig,
    LocalOpenAIAgentConfig,
    types,
)
from google.antigravity.hooks import policy
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

MODEL = "google/" + os.environ["GEMINI_MODEL"]
WORKSPACE = "/home/agent/workspace"
TURN_SECONDS = 240

# Everything below lives only in this process. A fork inherits all of it.
BOOT = secrets.token_hex(4)
TICKET = secrets.token_hex(4)
events = asyncio.Queue()
state = {"agent": None, "branch": None, "pending": None}


async def turn(prompt):
    if state["agent"] is None:
        prompt = f"Remember ticket {TICKET}. {prompt}"
        state["agent"] = Agent(
            LocalOpenAIAgentConfig(
                model=MODEL,
                base_url="http://127.0.0.1:8080/v1",
                workspaces=[WORKSPACE],
                save_dir="/home/agent/sessions",
                app_data_dir="/home/agent/app",
                capabilities=CapabilitiesConfig(
                    enabled_tools=[BuiltinTools.CREATE_FILE, BuiltinTools.RUN_COMMAND],
                    enable_subagents=False,
                    agent_behavior=AgentBehavior.MINIMAL,
                ),
                # Commands are allowed because the sandbox is the boundary.
                policies=[policy.allow_all()],
                system_instructions="Fix split.py. Do not edit the tests.",
                budget_config=types.BudgetConfig(max_model_calls=16, max_tool_calls=12),
            )
        )
        # Stay open across the freeze, so each fork wakes inside the session.
        await state["agent"].__aenter__()
    response = await state["agent"].chat(prompt)
    return {"answer": (await response.text()).strip()}


async def next_event():
    result, reply = await events.get()
    if reply is not None:
        state["pending"] = reply
        return Response(result, 202)
    if error := result.exception():
        return JSONResponse({"error": f"{type(error).__name__}: {error}"}, 502)
    return JSONResponse(result.result())


async def ask(request):
    prompt = (await request.body()).decode()
    task = asyncio.create_task(asyncio.wait_for(turn(prompt), TURN_SECONDS))
    task.add_done_callback(lambda done: events.put_nowait((done, None)))
    return await next_event()


async def reply(request):
    waiting, state["pending"] = state["pending"], None
    if waiting is None:
        return Response(status_code=409)
    waiting.set_result(
        Response(await request.body(), media_type="text/event-stream")
    )
    return await next_event()


async def completions(request):
    waiting = asyncio.get_running_loop().create_future()
    await events.put((await request.body(), waiting))
    return await waiting


async def name_branch(request):
    """Tell a woken fork which one it is. Until now every fork is identical."""
    state["branch"] = (await request.body()).decode()
    random.seed()  # The snapshot also copied Python's random state.
    return await status(request)


async def status(request):
    agent = state["agent"]
    return JSONResponse(
        {
            "boot": BOOT,
            "ticket": TICKET,
            "branch": state["branch"],
            "conversation": agent.conversation_id if agent else None,
            "random": random.random(),
        }
    )


async def models(request):
    return JSONResponse({"object": "list", "data": [{"id": MODEL, "object": "model"}]})


app = Starlette(
    routes=[
        Route("/status", status),
        Route("/branch", name_branch, methods=["POST"]),
        Route("/ask", ask, methods=["POST"]),
        Route("/reply", reply, methods=["POST"]),
        Route("/v1/models", models),
        Route("/v1/chat/completions", completions, methods=["POST"]),
    ]
)
