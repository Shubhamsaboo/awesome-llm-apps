// Event times are seconds from dispatch of the first request. An interval ends
// when the driver observes the worker release, not when the answer arrives.
export function snapshot(run, time) {
  const slots = Array(run.workers).fill(null);
  let done = 0,
    queued = 0;
  for (const turn of run.turns) {
    if (turn.queued <= time && time < turn.start) queued++;
    if (turn.end <= time) done++;
    if (turn.assigned <= time && !(turn.released <= time)) slots[turn.worker - 1] = turn;
  }
  return { slots, done, queued, busy: slots.filter(Boolean).length };
}

// An illustration of the default local schedule, never a measured run.
export function previewRun() {
  const agents = Array.from({ length: 20 }, (_, i) => `Agent ${String(i + 1).padStart(3, "0")}`);
  const turns = [];
  function add(agent, worker, batch, turn) {
    const start = batch * 10;
    turns.push({
      agent,
      worker,
      turn,
      start,
      file: "signup_clean.csv",
      assigned: start + 1,
      tool: start + 5,
      end: start + 8,
      released: start + 9,
      ...(turn === 2 ? { counts: [1, 3, 2, 1, 4] } : {}),
    });
  }
  // Each batch alternates between the three left and two right workers.
  agents.forEach((_, i) => add(i + 1, [1, 4, 2, 5, 3][i % 5], Math.floor(i / 5), 1));
  add(1, 4, 4, 2);
  add(11, 5, 4, 2);
  return { agents, workers: 5, turns, elapsed: 50, status: "complete", model: "simulation" };
}

export function metrics(run, time = run.elapsed) {
  const wakes = run.turns
    .map((t) => t.wake)
    .filter(Number.isFinite)
    .sort((a, b) => a - b);
  const middle = Math.floor(wakes.length / 2);
  const median = wakes.length ? (wakes[middle] + wakes[Math.floor((wakes.length - 1) / 2)]) / 2 : null;
  const changes = run.turns.filter((t) => t.turn === 2 && t.end <= time && t.worker);
  const moved = changes.filter((t) =>
    run.turns.some(
      (first) => first.agent === t.agent && first.turn === 1 && first.worker && t.worker !== first.worker,
    ),
  );
  return { median, moved: moved.length, followups: changes.length };
}

export function validRun(run) {
  if (
    !run ||
    !["complete", "running", "failed"].includes(run.status) ||
    !Number.isInteger(run.workers) ||
    run.workers < 1 ||
    run.workers > 20 ||
    !Number.isFinite(run.elapsed) ||
    run.elapsed < 0
  )
    return false;
  if (
    !Array.isArray(run.agents) ||
    !run.agents.length ||
    run.agents.length > 100 ||
    !run.agents.every((n) => typeof n === "string" && n.length <= 30)
  )
    return false;
  return (
    Array.isArray(run.turns) &&
    run.turns.length <= 110 &&
    run.turns.every(
      (t) =>
        t &&
        Number.isInteger(t.agent) &&
        t.agent >= 1 &&
        t.agent <= run.agents.length &&
        [1, 2].includes(t.turn) &&
        typeof t.file === "string" &&
        t.file.length <= 48 &&
        Number.isFinite(t.start) &&
        (t.worker === undefined || (Number.isInteger(t.worker) && t.worker > 0 && t.worker <= run.workers)) &&
        ["queued", "assigned", "end", "released", "wake", "tool"].every(
          (k) => t[k] === undefined || (Number.isFinite(t[k]) && t[k] >= 0),
        ) &&
        (!t.counts ||
          (Array.isArray(t.counts) &&
            t.counts.length === 5 &&
            t.counts.every((n) => Number.isInteger(n) && n >= 0 && n < 100))),
    )
  );
}

export function phase([first, second], time) {
  if (!first || time < first.start) return "waiting";
  if (second?.start <= time) {
    if (second.end <= time && second.counts) return "result";
    if (second.released <= time) return "failed";
    if (second.tool <= time) return "read";
    if (second.assigned <= time) return "resumed";
    return "starting";
  }
  if (first.released <= time) return first.end == null ? "failed" : "suspended";
  if ((first.tool ?? first.end) <= time) return "saved";
  return first.assigned <= time ? "working" : "starting";
}

export function clock(time) {
  const total = Math.max(0, Math.floor(time));
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}
