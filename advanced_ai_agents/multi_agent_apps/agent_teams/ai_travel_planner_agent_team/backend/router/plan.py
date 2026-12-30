import asyncio
import os
import secrets
from fastapi import Header, Depends
from fastapi import APIRouter, HTTPException, status
from loguru import logger
from models.travel_plan import TravelPlanAgentRequest, TravelPlanResponse
from models.plan_task import TaskStatus
from services.errors import SupersededAttempt, describe_error
from services.plan_service import generate_travel_plan
from repository.plan_task_repository import create_plan_task, update_task_status

# The newest generation attempt per trip, as (plan task id, job). A trigger for
# a trip that already has a running job supersedes it, so one trip never has
# two jobs writing at once.
_active_plans: dict[str, tuple[int, asyncio.Task]] = {}

# Task-row writes that must finish even though the job they belong to was
# cancelled or never started. Held here so they are not garbage collected.
_bookkeeping: set[asyncio.Task] = set()

# How long a new attempt waits for the one it replaces to stop. A job that
# ignores cancellation for longer is still harmless: its writes carry an older
# attempt id, which the repository refuses.
SUPERSEDE_TIMEOUT_SECONDS = 10.0


async def _stop_superseded(job: asyncio.Task) -> None:
    """Cancel an older job for the same trip and wait until it has stopped."""
    cancelled = False
    deadline = asyncio.get_running_loop().time() + SUPERSEDE_TIMEOUT_SECONDS
    # Cancel once. A second cancellation would interrupt the job while it
    # records its own outcome.
    job.cancel()
    while not job.done():
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            logger.warning("Superseded travel plan job did not stop in time")
            break
        try:
            await asyncio.wait({job}, timeout=remaining)
        except asyncio.CancelledError:
            # This job was superseded too. Keep waiting so the older job is
            # stopped before any newer one starts, then pass the cancellation on.
            cancelled = True
    if cancelled:
        raise asyncio.CancelledError()


async def _record_task(task_id, status: TaskStatus, **fields) -> None:
    """Record a task outcome without letting a bookkeeping failure escape the job."""
    try:
        await update_task_status(task_id, status, **fields)
    except Exception as e:
        logger.error(f"Could not record task {task_id} as {status.value}: {describe_error(e)}")


def _in_background(write) -> asyncio.Task:
    task = asyncio.ensure_future(write)
    _bookkeeping.add(task)
    task.add_done_callback(_bookkeeping.discard)
    return task


async def _run_plan_job(
    request: TravelPlanAgentRequest, task_id, previous: asyncio.Task | None
) -> None:
    """Run one generation attempt after the attempt it replaces has stopped."""
    try:
        if previous is not None:
            await _stop_superseded(previous)

        # Update task status to in progress when service starts
        await update_task_status(task_id, TaskStatus.in_progress)
        logger.info(f"Task updated to in progress: {task_id}")

        result = await generate_travel_plan(request, attempt_id=task_id)
        outcome = {"status": TaskStatus.success, "output_data": {"travel_plan": result}}
    except asyncio.CancelledError:
        await _finish_task(
            task_id, TaskStatus.error,
            error_message="Cancelled: superseded by a newer attempt",
        )
        raise
    except SupersededAttempt as e:
        logger.info(f"Task {task_id} stopped: {e}")
        outcome = {"status": TaskStatus.error, "error_message": SUPERSEDED_MESSAGE}
    except Exception as e:
        error = describe_error(e)
        logger.error(f"Error generating travel plan: {error}")
        # The column holds 500 characters.
        outcome = {"status": TaskStatus.error, "error_message": error[:500]}
    await _finish_task(task_id, **outcome)
    logger.info(f"Task updated to {outcome['status'].value}: {task_id}")


async def _finish_task(task_id, status: TaskStatus, **fields) -> None:
    """Record a job's final outcome, even if the job is cancelled meanwhile.

    A newer trigger may cancel this job at any await, including this one. The
    write runs as its own task so the row never stays queued or in progress.
    """
    await asyncio.shield(_in_background(_record_task(task_id, status, **fields)))


SUPERSEDED_MESSAGE = "Superseded by a newer attempt"


async def _record_superseded(task_id) -> None:
    await _record_task(task_id, TaskStatus.error, error_message=SUPERSEDED_MESSAGE)


def _start_plan_job(request: TravelPlanAgentRequest, task_id) -> asyncio.Task:
    """Make the newest attempt the trip's only active job.

    Plan task ids order the attempts. Nothing is awaited between reading the
    active attempt and registering this one, so concurrent triggers for a trip
    always form a single chain in which each job stops its predecessor before
    doing any work. A trigger that lost the race to a newer attempt does not
    start generating at all.
    """
    trip_plan_id = request.trip_plan_id
    active = _active_plans.get(trip_plan_id)
    if active is not None and active[0] > task_id:
        return _in_background(_record_superseded(task_id))

    previous = active[1] if active is not None else None
    job = asyncio.create_task(_run_plan_job(request, task_id, previous))
    _active_plans[trip_plan_id] = (task_id, job)

    def forget(done: asyncio.Task) -> None:
        current = _active_plans.get(trip_plan_id)
        if current is not None and current[1] is done:
            del _active_plans[trip_plan_id]

    job.add_done_callback(forget)
    return job


router = APIRouter(prefix="/api/plan", tags=["Travel Plan"])


def require_plan_key(x_plan_key: str = Header(default="")):
    expected = os.getenv("BACKEND_API_SECRET", "").strip()
    if not expected or not secrets.compare_digest(expected.encode(), x_plan_key.encode()):
        raise HTTPException(status_code=403, detail="Plan service access denied")


@router.post(
    "/trigger",
    dependencies=[Depends(require_plan_key)],
    response_model=TravelPlanResponse,
    summary="Trigger Trip Craft Agent",
    description="Triggers the travel plan agent with the provided travel details",
)
async def trigger_trip_craft_agent(
    request: TravelPlanAgentRequest,
) -> TravelPlanResponse:
    """
    Trigger the trip craft agent to create a personalized travel itinerary.

    Args:
        request: Travel plan request containing trip details and plan ID

    Returns:
        TravelPlanResponse: Success status and trip plan ID
    """
    try:
        logger.info(f"Triggering travel plan agent for trip ID: {request.trip_plan_id}")
        logger.info(f"Travel plan details: {request.travel_plan}")

        # Create initial task
        task = await create_plan_task(
            trip_plan_id=request.trip_plan_id,
            task_type="travel_plan_generation",
            input_data=request.travel_plan.model_dump(),
        )

        logger.info(f"Task created: {task.id}")

        # Start generation in the background, replacing any running attempt
        _start_plan_job(request, task.id)

        logger.info(
            f"Travel plan agent triggered successfully for trip ID: {request.trip_plan_id}"
        )

        return TravelPlanResponse(
            success=True,
            message="Travel plan agent triggered successfully",
            trip_plan_id=request.trip_plan_id,
        )

    except Exception as e:
        logger.error(f"Error triggering travel plan agent: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to trigger travel plan agent: {str(e)}",
        )
