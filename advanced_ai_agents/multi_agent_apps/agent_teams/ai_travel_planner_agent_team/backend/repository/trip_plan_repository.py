from datetime import datetime, timezone
from typing import Optional, List

from sqlalchemy import select, delete, func
from sqlalchemy.ext.asyncio import AsyncSession

from models.plan_task import PlanTask
from models.trip_db import TripPlan, TripPlanStatus, TripPlanOutput
from services.db_service import get_db_session
from services.errors import SupersededAttempt


async def lock_trip_plan_status(
    session: AsyncSession, trip_plan_id: str
) -> Optional[TripPlanStatus]:
    """Take the per-trip lock and return the trip's status row, if it has one.

    Accepting a new attempt and every guarded status or itinerary write take
    this lock first, so for one trip they run strictly one after another. The
    trip row is locked as well because a trip may not have a status row yet;
    NO KEY UPDATE leaves inserts that reference the trip unblocked. The client
    takes the same two locks before it records a failed start.
    """
    await session.execute(
        select(TripPlan.id)
        .where(TripPlan.id == trip_plan_id)
        .with_for_update(key_share=True)
    )
    result = await session.execute(
        select(TripPlanStatus)
        .where(TripPlanStatus.tripPlanId == trip_plan_id)
        .with_for_update()
    )
    return result.scalar_one_or_none()


async def _require_current_attempt(
    session: AsyncSession, trip_plan_id: str, attempt_id: Optional[int]
) -> None:
    """Refuse a write from a generation attempt that a newer one has replaced.

    Every accepted trigger inserts a plan task while holding the per-trip lock,
    so the newest task id for a trip names the attempt that owns it. This check
    holds the same lock until the caller commits: a newer attempt is either
    already visible here or cannot be accepted until this write is finished.
    """
    if attempt_id is None:
        return
    await lock_trip_plan_status(session, trip_plan_id)
    newest = await session.scalar(
        select(func.max(PlanTask.id)).where(PlanTask.trip_plan_id == trip_plan_id)
    )
    if newest is not None and newest > attempt_id:
        raise SupersededAttempt(
            f"Attempt {attempt_id} for trip {trip_plan_id} was superseded by attempt {newest}"
        )


async def create_trip_plan_status(
    trip_plan_id: str, status: str = "pending", current_step: Optional[str] = None,
    *, attempt_id: Optional[int] = None,
) -> TripPlanStatus:
    """Create a new trip plan status entry."""
    async with get_db_session() as session:
        await _require_current_attempt(session, trip_plan_id, attempt_id)
        status_entry = TripPlanStatus(
            tripPlanId=trip_plan_id,
            status=status,
            currentStep=current_step,
            createdAt=datetime.now().replace(tzinfo=None),
            updatedAt=datetime.now().replace(tzinfo=None),
        )
        session.add(status_entry)
        await session.commit()
        await session.refresh(status_entry)
        return status_entry


async def get_trip_plan_status(trip_plan_id: str) -> Optional[TripPlanStatus]:
    """Get the status entry for a trip plan."""
    async with get_db_session() as session:
        result = await session.execute(
            select(TripPlanStatus).where(TripPlanStatus.tripPlanId == trip_plan_id)
        )
        return result.scalar_one_or_none()


async def update_trip_plan_status(
    trip_plan_id: str,
    status: str,
    current_step: Optional[str] = None,
    error: Optional[str] = None,
    started_at: Optional[datetime] = None,
    completed_at: Optional[datetime] = None,
    *, attempt_id: Optional[int] = None,
) -> Optional[TripPlanStatus]:
    """Update the status of a trip plan.

    With ``attempt_id``, raises SupersededAttempt instead of writing when a
    newer generation attempt exists for the trip.
    """
    async with get_db_session() as session:
        await _require_current_attempt(session, trip_plan_id, attempt_id)
        result = await session.execute(
            select(TripPlanStatus).where(TripPlanStatus.tripPlanId == trip_plan_id)
        )
        status_entry = result.scalar_one_or_none()

        if status_entry:
            status_entry.status = status
            if current_step is not None:
                status_entry.currentStep = current_step
            if error is not None:
                status_entry.error = error
            if started_at is not None:
                status_entry.startedAt = started_at.replace(tzinfo=None)
            if completed_at is not None:
                status_entry.completedAt = completed_at.replace(tzinfo=None)
            status_entry.updatedAt = datetime.now(timezone.utc).replace(tzinfo=None)

            await session.commit()
            await session.refresh(status_entry)
        return status_entry


async def create_trip_plan_output(
    trip_plan_id: str, itinerary: str, summary: Optional[str] = None,
    *, replace_existing: bool = False, attempt_id: Optional[int] = None,
) -> TripPlanOutput:
    """Create an output, optionally replacing prior outputs in the same transaction.

    With ``attempt_id``, raises SupersededAttempt and keeps the saved outputs
    when a newer generation attempt exists for the trip.
    """
    async with get_db_session() as session:
        await _require_current_attempt(session, trip_plan_id, attempt_id)
        if replace_existing:
            await session.execute(
                delete(TripPlanOutput).where(TripPlanOutput.tripPlanId == trip_plan_id)
            )
        output_entry = TripPlanOutput(
            tripPlanId=trip_plan_id,
            itinerary=itinerary,
            summary=summary,
            createdAt=datetime.now(timezone.utc).replace(tzinfo=None),
            updatedAt=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        session.add(output_entry)
        await session.commit()
        await session.refresh(output_entry)
        return output_entry


async def get_trip_plan_output(trip_plan_id: str) -> Optional[TripPlanOutput]:
    """Get the output entry for a trip plan."""
    async with get_db_session() as session:
        result = await session.execute(
            select(TripPlanOutput).where(TripPlanOutput.tripPlanId == trip_plan_id)
        )
        return result.scalar_one_or_none()


async def update_trip_plan_output(
    trip_plan_id: str, itinerary: Optional[str] = None, summary: Optional[str] = None
) -> Optional[TripPlanOutput]:
    """Update the output of a trip plan."""
    async with get_db_session() as session:
        result = await session.execute(
            select(TripPlanOutput).where(TripPlanOutput.tripPlanId == trip_plan_id)
        )
        output_entry = result.scalar_one_or_none()

        if output_entry:
            if itinerary is not None:
                output_entry.itinerary = itinerary
            if summary is not None:
                output_entry.summary = summary
            output_entry.updatedAt = datetime.now(timezone.utc).replace(tzinfo=None)

            await session.commit()
            await session.refresh(output_entry)
        return output_entry


async def get_all_pending_trip_plans() -> List[TripPlanStatus]:
    """Get all trip plans with pending status."""
    async with get_db_session() as session:
        result = await session.execute(
            select(TripPlanStatus).where(TripPlanStatus.status == "pending")
        )
        return list(result.scalars().all())


async def get_all_processing_trip_plans() -> List[TripPlanStatus]:
    """Get all trip plans with processing status."""
    async with get_db_session() as session:
        result = await session.execute(
            select(TripPlanStatus).where(TripPlanStatus.status == "processing")
        )
        return list(result.scalars().all())


async def get_trip_plans_by_status(status: str) -> List[TripPlanStatus]:
    """Get all trip plans with a specific status."""
    async with get_db_session() as session:
        result = await session.execute(
            select(TripPlanStatus).where(TripPlanStatus.status == status)
        )
        return list(result.scalars().all())


async def delete_trip_plan_outputs(trip_plan_id: str) -> None:
    """Delete all output entries for a given trip plan ID."""
    async with get_db_session() as session:
        await session.execute(
            delete(TripPlanOutput).where(TripPlanOutput.tripPlanId == trip_plan_id)
        )
        await session.commit()
