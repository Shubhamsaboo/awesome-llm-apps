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
  const agents = [
    "Sofia",
    "Leo",
    "Ella",
    "Ruby",
    "Max",
    "Daniel",
    "Ava",
    "Tom",
    "Nina",
    "Sam",
    "Ivy",
    "Ben",
    "Maya",
    "Kai",
    "Grace",
    "Jo",
    "Alex",
    "Finn",
    "Tara",
    "Lucy",
  ];
  const turns = [];
  function add(agent, worker, batch, turn) {
    const start = batch * 10;
    const offset = turn === 1 ? ((agent - 1) % 5) * 0.45 : agent === 1 ? 0 : 1;
    turns.push({
      agent,
      worker,
      turn,
      start,
      file: "signup_clean.csv",
      assigned: start + 1 + offset,
      tool: start + 5,
      end: start + 7 + offset,
      released: start + 8 + offset,
      ...(turn === 2 ? { counts: [1, 3, 2, 1, 4] } : {}),
    });
  }
  // Each batch alternates between the three left and two right workers.
  agents.forEach((_, i) => add(i + 1, [1, 4, 2, 5, 3][i % 5], Math.floor(i / 5), 1));
  add(1, 4, 4, 2);
  add(11, 5, 4, 2);
  return { agents, workers: 5, turns, elapsed: 50, status: "complete", model: "simulation" };
}

// The hands-on board is independent of the measured trace and live events.
// Reuse the newly freed slot first, but prefer a different worker on resume.
export class Practice {
  slots = Array(5).fill(null);
  queue = [];
  saved = new Map();
  turns = 0;
  moved = 0;
  available = 0;

  target(agent) {
    const previous = this.saved.get(agent);
    if (!this.slots[this.available] && this.available !== previous) return this.available;
    const other = this.slots.findIndex((id, i) => !id && i !== previous);
    return other < 0 ? this.slots.indexOf(null) : other;
  }

  send(agent) {
    if (this.slots.includes(agent) || this.queue.includes(agent)) return;
    const index = this.target(agent);
    if (index < 0) {
      this.queue.push(agent);
      return;
    }
    if (this.saved.has(agent) && this.saved.get(agent) !== index) this.moved++;
    this.slots[index] = agent;
  }

  release(index) {
    const agent = this.slots[index];
    if (!agent) return;
    this.saved.set(agent, index);
    this.slots[index] = null;
    this.available = index;
    this.turns++;
    if (this.queue.length) this.send(this.queue.shift());
  }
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
