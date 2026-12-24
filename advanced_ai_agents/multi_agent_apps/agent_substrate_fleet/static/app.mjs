import { clock, metrics, phase, previewRun, snapshot, validRun } from "./replay.mjs";

const preview = previewRun();

const $ = (id) => document.getElementById(id);
const pad = (n) => String(n).padStart(2, "0");
const label = (id, value) => {
  if ($(id).textContent !== value) $(id).textContent = value;
};
function element(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (className) el.className = className;
  return el;
}
function symbol(name) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(el.namespaceURI, "use");
  use.setAttribute("href", `#${name}`);
  el.append(use);
  return el;
}
async function read(path) {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok) throw Error("Cannot read recording");
  return response.json();
}
const palette = [
  "porcelain",
  "ice",
  "porcelain",
  "peach",
  "ice",
  "orchid",
  "honey",
  "porcelain",
  "cobalt",
  "porcelain",
  "ice",
  "porcelain",
  "peach",
];
let sample,
  run,
  live = false,
  selected = 2,
  time = 0,
  playing = false,
  following = false,
  lastTick = 0,
  stopAt = 0;
let history = [],
  stages = [],
  lastOutput = "",
  lastSlot = [],
  lastData = "",
  generation = 0;
const color = (n) =>
  n === (live ? 1 : 2)
    ? "jade"
    : n === (live ? 3 : 31)
      ? "orchid"
      : n === 85
        ? "honey"
        : palette[(n * 11 + 14) % 13];
function puck(id) {
  const image = element("img", undefined, "puck");
  image.src = `${color(id)}.webp`;
  image.alt = "";
  return image;
}
function buildDeck() {
  lastSlot = [];
  $("deck").classList.toggle("pair", run.workers === 2);
  $("batches").hidden = run.workers !== 5;
  $("deck").classList.toggle("single-row", !$("batches").hidden);
  if (!$("batches").hidden) {
    $("agents").replaceChildren(
      ...run.agents.map((name, i) => {
        const button = element("button");
        button.append(puck(i + 1), element("span", pad(i + 1)));
        button.onclick = () => select(i + 1, true);
        return button;
      }),
    );
  }
  $("deck").replaceChildren(
    ...Array.from({ length: run.workers }, (_, i) => {
      const slot = element("button", undefined, "slot");
      slot.append(
        element("small", pad(i + 1)),
        element("span", undefined, "seat"),
        element("span", undefined, "name"),
      );
      slot.addEventListener("click", () => {
        if (lastSlot[i]) select(lastSlot[i]);
      });
      return slot;
    }),
  );
}
function select(id, jump = false) {
  selected = id;
  history = run.turns.filter((turn) => turn.agent === id).sort((a, b) => a.turn - b.turn);
  const [first, second] = history;
  label("name", run.agents[id - 1]);
  label("agent-label", live ? "Antigravity SDK" : `Agent ${String(id).padStart(3, "0")}`);
  $("avatar").src = `${color(id)}.webp`;
  stages = [];
  const add = (at, description) => {
    if (Number.isFinite(at)) stages.push({ at, description });
  };
  if (first?.assigned != null) {
    const worker = pad(first.worker);
    add(first.assigned, `Started on worker ${worker}`);
    add(first.tool ?? first.end, "Saved a file");
    const next = run.turns.find(
      (t) =>
        t.worker === first.worker &&
        t.agent !== id &&
        t.assigned >= first.released &&
        (!second || t.assigned < second.assigned),
    );
    if (second && next) add(next.assigned, `${run.agents[next.agent - 1]} took worker ${worker}`);
    else add(first.released, `Released worker ${worker}`);
    if (second?.assigned != null) add(second.assigned, `Resumed on worker ${pad(second.worker)}`);
  }
  $("events").replaceChildren(
    ...stages.map(({ at, description }) => {
      const row = element("li"),
        button = element("button", undefined, "event");
      const node = element("span", undefined, "node");
      node.append(symbol("check"));
      button.append(node, element("span", description), element("time", clock(at)));
      button.title = `Jump to ${at.toFixed(2)} s`;
      button.onclick = () => seek(at);
      row.append(button);
      return row;
    }),
  );
  $("story").disabled = first?.assigned == null;
  const moved = second?.worker && second.worker !== first.worker;
  label("story-name", second?.end == null ? "Replay turn" : moved ? "Replay handoff" : "Replay follow-up");
  lastOutput = "";
  if (jump && first?.assigned != null && !following) seek(first.tool ?? first.assigned);
  else draw();
}
function output() {
  const [first, second] = history;
  const done = second?.end <= time && second.counts;
  const state = phase(history, time);
  if (state === lastOutput) return;
  lastOutput = state;
  label("file", first?.file ?? "No file yet");
  const text = {
    waiting: first
      ? "This turn hasn’t started yet. Select a step above to jump to it."
      : "Waiting for this agent’s first turn.",
    starting: "Waiting for a worker assignment.",
    working: "The agent is working on the file.",
    saved: "File saved in the agent’s workspace.",
    failed: "The worker was released before this turn completed.",
    suspended: "The agent released its worker and kept its file.",
    resumed: "The SDK resumed the conversation on this worker.",
    read: "The agent reopened its saved CSV.",
    result: "How many signups per day?",
  };
  label("output", text[state]);
  $("bars").hidden = !done;
  $("sheet").classList.toggle("empty", !done);
  if (done) {
    $("bars").replaceChildren(
      ...done.map((n, i) => {
        const col = element("div"),
          bar = element("i");
        bar.style.setProperty("--height", `${(n / Math.max(1, ...done)) * 56}%`);
        col.append(element("b", String(n)), bar, element("span", ["Mon", "Tue", "Wed", "Thu", "Fri"][i]));
        return col;
      }),
    );
  }
}
function draw() {
  if (!run) return;
  const frame = snapshot(run, time);
  const total = live ? run.agents.length + Math.ceil(run.agents.length / 10) : run.turns.length;
  if (!$("batches").hidden) {
    const saved = new Set(run.turns.filter((t) => t.turn === 1 && t.end <= time).map((t) => t.agent));
    label("batch-count", `${saved.size}/${run.agents.length} saved`);
    Array.from($("agents").children).forEach((button, i) => {
      const slot = frame.slots.findIndex((t) => t?.agent === i + 1);
      const state = slot >= 0 ? "active" : saved.has(i + 1) ? "saved" : "pending";
      button.dataset.state = state;
      button.title = `${run.agents[i]} · ${slot >= 0 ? `Worker ${pad(slot + 1)}` : state}`;
      button.setAttribute("aria-label", button.title);
      button.setAttribute("aria-pressed", String(selected === i + 1));
    });
  }
  if (live) label("summary", String(metrics(run, time).moved));
  label("completed", `${frame.done}/${total}`);
  label("occupied", `${frame.busy}/${run.workers}`);
  label(
    "busy",
    frame.queued
      ? `${frame.queued} queued`
      : frame.busy === run.workers
        ? "At capacity"
        : `${run.workers - frame.busy} free`,
  );
  $("light").classList.toggle("on", !!frame.busy);
  for (const [index, turn] of frame.slots.entries()) {
    const slot = $("deck").children[index];
    const id = turn?.agent ?? 0;
    if (lastSlot[index] !== id) {
      const name = id ? run.agents[id - 1] : "Free";
      slot.children[1].replaceChildren();
      if (id) {
        const img = puck(id);
        img.classList.add("insert");
        slot.children[1].append(img);
      }
      slot.children[2].textContent = name;
      slot.setAttribute("aria-label", `Worker ${index + 1}: ${name}`);
      slot.disabled = !id;
      lastSlot[index] = id;
    }
    slot.setAttribute("aria-pressed", String(id === selected));
  }
  const current = stages.filter((event) => event.at <= time).length - 1;
  Array.from($("events").children).forEach((row, i) => {
    row.firstChild.classList.toggle("past", i <= current);
    row.firstChild.classList.toggle("current", i === current);
  });
  output();
  label("elapsed", clock(time));
  $("seek").value = time;
  $("seek").setAttribute("aria-valuetext", `${clock(time)} of ${clock(run.elapsed)}`);
  const progress = run.elapsed ? time / run.elapsed : 0;
  $("rail").style.setProperty("--progress", `${progress * 100}%`);
  $("chart").lastChild?.setAttribute("width", String(progress * 300));
  $("follow").hidden = !(live && run.status === "running" && !following);
}
function histogram() {
  const svg = $("chart"),
    ns = svg.namespaceURI;
  // Each bar samples the occupied slots at a point in the recording.
  let shape = "";
  for (let i = 0; i < 100; i++) {
    const count = snapshot(run, (run.elapsed * i) / 100).busy;
    const height = 3 + (count / run.workers) * 27;
    shape += `M${3 * i} ${20 - height / 2}h1.9v${height}h-1.9Z`;
  }
  const bars = document.createElementNS(ns, "path");
  bars.setAttribute("d", shape);
  bars.setAttribute("fill", "#b1b9b2");
  const mask = document.createElementNS(ns, "clipPath");
  mask.id = "mask";
  mask.append(bars.cloneNode());
  const progress = document.createElementNS(ns, "rect");
  progress.setAttribute("height", "40");
  progress.setAttribute("clip-path", "url(#mask)");
  progress.setAttribute("fill", "#0d7e54");
  svg.replaceChildren(mask, bars, progress);
}
function transport(active) {
  playing = active;
  lastTick = performance.now();
  $("toggle-icon").setAttribute("href", active ? "#pause" : "#play");
  $("toggle").setAttribute("aria-label", active ? "Pause replay" : "Play replay");
}
function seek(seconds) {
  following = false;
  transport(false);
  time = Math.max(0, Math.min(seconds, run.elapsed));
  stopAt = run.elapsed;
  draw();
}
function toggle() {
  if (!run || !run.elapsed) return;
  if (following) {
    seek(time);
    return;
  }
  if (!playing) {
    if (time >= run.elapsed) seek(0);
    stopAt = run.elapsed;
  }
  transport(!playing);
}
function tick(now) {
  if (playing && run && !following && now - lastTick >= 32) {
    time = Math.min(stopAt, time + ((now - lastTick) * Number($("speed").value)) / 1000);
    lastTick = now;
    if (time >= stopAt) transport(false);
    draw();
  }
  requestAnimationFrame(tick);
}
function load(data, fresh) {
  if (!validRun(data)) throw Error("Invalid event data");
  run = data;
  $("bench").hidden = false;
  $("connect").hidden = !live;
  $("metrics").hidden = false;
  label("headline", `${run.agents.length} agents.`);
  label("capacity", `${run.workers} workers.`);
  if (!live) label("summary", `${metrics(run).median.toFixed(2)} s`);
  label("metric-label", live ? "Handoffs" : "Run median wake");
  $("metric-label").title = live
    ? "Completed follow-ups on a different worker"
    : "All 110 turns: dispatch to acceptance, excluding queue and inference.";
  const source =
    run === preview
      ? "Simulated preview · No live run connected"
      : live
        ? `Live mode · ${run.model === "scripted" ? "Scripted replies" : "Gemini"} · ${run.status}`
        : "Antigravity SDK + Gemini · Recorded on GKE";
  label("caption", source);
  $("caption").classList.toggle("preview", run === preview);
  label(
    "note",
    run === preview
      ? "Try an agent or press Play. The preview switches to your live run when it starts."
      : live
        ? run.status === "failed"
          ? "Run stopped. See the driver output in your terminal."
          : run.status === "running"
            ? "Following the local driver. No cloud actions run from this page."
            : "Last local run. Select a step to inspect it."
        : "Select a worker or an agent to inspect its history. Times are from the recorded run.",
  );
  if (fresh) {
    if ($("people").open) $("people").close();
    transport(false);
    selected = run === preview ? 11 : live ? 1 : 2;
    following = live && run !== preview;
    // Start with all five preview workers occupied so every slot is clickable.
    time =
      run === preview
        ? 24
        : live
          ? run.elapsed
          : run.turns.find((t) => t.agent === selected && t.turn === 2).end;
    buildDeck();
  }
  if (following) {
    time = run.elapsed;
    following = run.status === "running";
    transport(following);
  }
  $("toggle").disabled = $("seek").disabled = $("reset").disabled = !run.elapsed;
  $("seek").max = run.elapsed;
  label("duration", clock(run.elapsed));
  histogram();
  select(selected);
}
async function liveFeed(version) {
  try {
    const data = await read("live.json");
    if (version !== generation) return;
    const key = JSON.stringify(data);
    if (key !== lastData) {
      if (data === null) load(preview, true);
      else load(data, !run || run === preview || run.elapsed > data.elapsed || run.workers !== data.workers);
      lastData = key;
    }
  } catch {
    if (version === generation) {
      if (lastData !== "error") {
        load(preview, true);
        label("caption", "Simulated preview · Cannot read the live run");
        lastData = "error";
      }
    }
  } finally {
    if (version === generation) setTimeout(() => liveFeed(version), 850);
  }
}
function mode(useLive) {
  generation++;
  live = useLive;
  lastData = "";
  transport(false);
  following = false;
  $("sample").setAttribute("aria-pressed", String(!live));
  $("live").setAttribute("aria-pressed", String(live));
  if (live) liveFeed(generation);
  else if (sample) load(sample, true);
}
$("toggle").onclick = toggle;
$("reset").onclick = () => seek(0);
$("seek").oninput = (event) => seek(Number(event.target.value));
$("story").onclick = () => {
  const [first, second] = history;
  seek(Math.max(0, (first.tool ?? first.assigned) - 1));
  stopAt = second?.end ?? first.end ?? run.elapsed;
  transport(true);
};
$("follow").onclick = () => {
  following = true;
  time = run.elapsed;
  transport(true);
  draw();
};
$("prev").onclick = () => select(((selected - 2 + run.agents.length) % run.agents.length) + 1, true);
$("next").onclick = () => select((selected % run.agents.length) + 1, true);
$("live").onclick = () => {
  window.location.hash = "live";
};
$("sample").onclick = () => {
  window.location.hash = "replay";
};
$("connect").onclick = () => $("setup").showModal();
window.addEventListener("hashchange", () => mode(window.location.hash === "#live"));
function roster() {
  const term = $("search").value.trim().toLowerCase();
  const buttons = [];
  run.agents.forEach((name, index) => {
    const id = index + 1;
    if (!`${name} ${String(id).padStart(3, "0")}`.toLowerCase().includes(term)) return;
    const button = element("button");
    button.append(puck(id), element("span", name));
    button.title = `Agent ${id}`;
    button.setAttribute("aria-pressed", String(selected === id));
    button.onclick = () => {
      $("people").close();
      select(id, true);
    };
    buttons.push(button);
  });
  $("roster").replaceChildren(...(buttons.length ? buttons : [element("p", "No matches")]));
}
$("search").oninput = roster;
$("browse").onclick = () => {
  $("search").value = "";
  roster();
  $("people").showModal();
  $("people").scrollTop = 0;
  $("search").focus();
};
$("explain").onclick = () => $("about").showModal();
$("film").onclick = async () => {
  if (playing && !following) transport(false);
  const full = await read("config.json")
    .then((data) => data.film)
    .catch(() => false);
  const player = element(full ? "video" : "img");
  player.id = "movie";
  if (full) {
    player.src = "film.mp4";
    player.controls = true;
    player.playsInline = true;
    const track = element("track");
    track.src = "handoff.vtt";
    track.kind = "captions";
    track.srclang = "en";
    track.label = "English";
    player.append(track);
  } else {
    player.src = "handoff.webp";
    player.alt = "An agent writes a CSV on worker 11 and reads it again on worker 16.";
  }
  $("player").replaceChildren(player);
  label("credit", `The Handoff · ${full ? "24 seconds" : "Silent preview"} · Yolo by Nan Hockin (CC BY 4.0)`);
  $("cinema").showModal();
  if (full) player.play().catch(() => {});
};
$("cinema").onclose = () => {
  $("player").replaceChildren();
};
for (const dialog of document.querySelectorAll("dialog"))
  dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) return;
    const bounds = dialog.getBoundingClientRect();
    if (
      event.clientX < bounds.left ||
      event.clientX > bounds.right ||
      event.clientY < bounds.top ||
      event.clientY > bounds.bottom
    )
      dialog.close();
  });
document.addEventListener("keydown", (event) => {
  if (
    event.code === "Space" &&
    event.target === document.body &&
    run &&
    !document.querySelector("dialog[open]")
  ) {
    event.preventDefault();
    toggle();
  }
});
try {
  sample = await read("sample.json");
  mode(window.location.hash === "#live");
  requestAnimationFrame(tick);
} catch {
  label("note", "The recording could not be loaded. Start the dashboard with python3 app.py.");
}
