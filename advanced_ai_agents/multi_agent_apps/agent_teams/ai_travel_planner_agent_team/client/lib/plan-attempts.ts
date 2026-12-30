import type { Prisma, PrismaClient } from "@/lib/generated/prisma";

// The backend owns a trip's status once it has accepted a generation attempt:
// accepting inserts a plan task and resets the status in one transaction. These
// helpers let a route record "could not start" only while no attempt newer than
// the one it saw has been accepted, so a slow or timed-out request can never
// overwrite the status of a newer retry. They also leave the status alone while
// the newest attempt is still queued or running: a second tab whose retry was
// rejected must not fail the plan the first tab is still generating.

type AttemptReader = Pick<PrismaClient, "plan_tasks"> | Prisma.TransactionClient;

/** Id of the newest generation attempt the backend accepted for a trip, if any. */
export async function newestAttempt(db: AttemptReader, tripPlanId: string): Promise<number | null> {
  const newest = await db.plan_tasks.aggregate({
    where: { trip_plan_id: tripPlanId },
    _max: { id: true },
  });
  return newest._max.id;
}

// Task states in which the backend still owns the trip's status and will write
// the final one itself.
const ACTIVE_TASK_STATES: readonly string[] = ["queued", "in_progress"];

/**
 * Marks a trip as failed to start, unless the backend accepted an attempt after
 * `seenAttempt` was read, the newest attempt is still queued or running, or the
 * trip already has a completed plan.
 *
 * It takes the same two row locks, in the same order, as the backend takes when
 * it accepts an attempt, so the check and the write cannot be interleaved with
 * one. Returns whether the failure was recorded.
 */
export async function recordStartFailure(
  db: Pick<PrismaClient, "$transaction">,
  tripPlanId: string,
  seenAttempt: number | null,
): Promise<boolean> {
  return db.$transaction(async (tx) => {
    await tx.$queryRaw`SELECT "id" FROM "trip_plan" WHERE "id" = ${tripPlanId} FOR NO KEY UPDATE`;
    await tx.$queryRaw`SELECT "id" FROM "trip_plan_status" WHERE "tripPlanId" = ${tripPlanId} FOR UPDATE`;
    const newest = await tx.plan_tasks.findFirst({
      where: { trip_plan_id: tripPlanId },
      orderBy: { id: "desc" },
      select: { id: true, status: true },
    });
    if ((newest?.id ?? null) !== seenAttempt) return false;
    if (newest && ACTIVE_TASK_STATES.includes(newest.status)) return false;
    const current = await tx.tripPlanStatus.findUnique({ where: { tripPlanId } });
    if (current?.status === "completed") return false;
    const failure = {
      status: "failed",
      currentStep: "Could not start planning",
      error: "The planning service did not accept the request. Try again in a moment.",
      completedAt: new Date(),
    };
    await tx.tripPlanStatus.upsert({
      where: { tripPlanId },
      create: { tripPlanId, ...failure },
      update: failure,
    });
    return true;
  });
}
