import { clock, metrics, phase, snapshot, validRun, newLocalRun } from "./replay.mjs";
import { buildFlow, paintFlow, shade } from "./flow.mjs";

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
  localRun = null;
const color = (n) => shade(n, run.agents[n - 1]);
function puck(id) {
  const image = element("img", undefined, "puck");
  image.src = `${color(id)}.webp`;
  image.alt = "";
  return image;
}
function select(id, jump = false) {
  selected = id;
  label("name", run.agents[id - 1]);
  label("agent-label", `Actor ${String(id).padStart(3, "0")} · Antigravity SDK`);
  $("avatar").src = `${color(id)}.webp`;
  history = run.turns.filter((t) => t.agent === id).sort((a, b) => a.turn - b.turn);
  const [first, second] = history;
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
  showCounts(done);
}
function showCounts(done) {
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
function positions(ids, waiting, animate) {
  const busy = ids.filter(Boolean).length;
  label("occupied", `${busy}/${run.workers}`);
  label("busy", `${busy} busy · ${run.workers - busy} free`);
  $("light").classList.toggle("on", !!busy);
  paintFlow(run, ids, waiting, selected, puck, animate);
}
function draw() {
  if (!run) return;
  const frame = snapshot(run, time);
  const total = live ? run.agents.length + Math.ceil(run.agents.length / 10) : run.turns.length;
  if (live) label("summary", String(metrics(run, time).moved));
  label("completed", `${frame.done}/${total}`);
  const ids = frame.slots.map((t) => t?.agent ?? null);
  const queued = run.turns.filter((t) => t.queued <= time && t.start > time).map((t) => t.agent);
  const slot = ids.indexOf(selected),
    name = run.agents[selected - 1];
  label(
    "route",
    slot >= 0
      ? `${name} → Worker ${pad(slot + 1)}`
      : queued.includes(selected)
        ? `${name} is queued`
        : phase(history, time) === "failed"
          ? `${name} · turn failed`
          : history[0]?.released <= time
            ? `${name} suspended · file saved`
            : "Actors move to free workers ↓",
  );
  positions(ids, queued, playing || following);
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
  run = data;
  live = run !== sample;
  $("bench").hidden = false;
  $("sample").setAttribute("aria-pressed", String(!live));
  $("live").setAttribute("aria-pressed", String(live));
  label("headline", `${run.agents.length} agents.`);
  label("capacity", `${run.workers} workers.`);
  if (!live) label("summary", `${metrics(run).median.toFixed(2)} s`);
  label("metric-label", live ? "Handoffs" : "Run median wake");
  $("metric-label").title = live
    ? "Actors that resumed on a different worker"
    : "All 110 turns: dispatch to acceptance, excluding queue and inference.";
  label(
    "caption",
    live
      ? `Local run · ${run.model === "scripted" ? "Scripted replies" : "Gemini"} · ${run.status}`
      : "Recorded on GKE · Antigravity SDK + Gemini",
  );
  label(
    "note",
    !live
      ? "Select an actor or a worker to follow its history."
      : run.status === "failed"
        ? "Run stopped. See the driver output in your terminal."
        : run.status === "running"
          ? "Receiving events from your local driver."
          : "Local run complete. Select a step to inspect it.",
  );
  if (fresh) {
    if ($("people").open) $("people").close();
    transport(false);
    selected = live ? 1 : 2;
    following = live;
    time = 0;
    stopAt = run.elapsed;
    buildFlow(
      run,
      puck,
      (id) => select(id, true),
      (id) => select(id),
    );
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

function replay(autoplay = true) {
  load(sample, true);
  if (autoplay) transport(true);
  else seek(sample.turns.find((t) => t.agent === selected && t.turn === 2).end);
}
$("sample").onclick = () => replay();
$("live").onclick = () => {
  if (localRun) load(localRun, true);
};

// Switch once on a new run, not on every update: readers can return to Replay.
async function liveFeed() {
  try {
    const data = await read("live.json");
    if (data === null) {
      localRun = null;
      $("live").hidden = true;
      if (live) replay();
    } else if (validRun(data)) {
      const started = newLocalRun(localRun, data);
      const changed = !localRun || localRun.elapsed !== data.elapsed || localRun.status !== data.status;
      localRun = data;
      $("live").hidden = false;
      label("live-label", data.status === "running" ? "Live" : "Last run");
      if (started || (live && changed)) load(data, started || run.workers !== data.workers);
    }
  } catch {
    if (live) label("note", "Waiting for the local driver to reconnect.");
  } finally {
    window.setTimeout(liveFeed, 1000);
  }
}

$("toggle").onclick = toggle;
$("reset").onclick = () => seek(0);
$("seek").oninput = (event) => seek(Number(event.target.value));
$("story").onclick = () => {
  const [first, second] = history;
  seek(Math.max(0, first.assigned - 1));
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

// The guide is the checkout's live/README.md, not a separate copy of the commands.
async function readGuide() {
  const response = await fetch("live/README.md");
  if (!response.ok) throw Error("Cannot load the local guide");
  return response.text();
}
function guideParagraph(block) {
  const paragraph = element("p");
  // Render the guide's inline code, emphasis and HTTPS references as text nodes.
  for (const part of block.split(/(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))/g)) {
    const link = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
    if (part.startsWith("`")) paragraph.append(element("code", part.slice(1, -1)));
    else if (part.startsWith("**"))
      paragraph.append(element("strong", part.slice(2, -2).replaceAll("`", "")));
    else if (link && link[2].startsWith("https://")) {
      const anchor = element("a", link[1]);
      anchor.href = link[2];
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      paragraph.append(anchor);
    } else paragraph.append(link ? link[1].replaceAll("`", "") : part);
  }
  return paragraph;
}
function showGuide(markdown) {
  const body = $("steps");
  body.replaceChildren();
  for (const block of markdown.trim().split(/\r?\n\r?\n/)) {
    if (block.startsWith("# ")) continue;
    if (block.startsWith("## ")) body.append(element("h3", block.slice(3)));
    else if (block.startsWith("```")) body.append(element("pre", block.split("\n").slice(1, -1).join("\n")));
    else if (block.startsWith("- ")) {
      const list = element("ul");
      for (const row of block.slice(2).split("\n- ")) {
        const item = element("li");
        item.append(guideParagraph(row));
        list.append(item);
      }
      body.append(list);
    } else body.append(guideParagraph(block));
  }
}
let pausedForGuide = false;
$("local").onclick = async (event) => {
  event.preventDefault();
  pausedForGuide = playing && !live;
  if (pausedForGuide) transport(false);
  $("setup").showModal();
  $("setup").scrollTop = 0;
  try {
    showGuide(await readGuide());
  } catch {
    label("steps", "Open live/README.md in your Awesome LLM Apps checkout for the kind setup steps.");
  }
};
$("setup").onclose = () => {
  if (pausedForGuide && !live) transport(true);
};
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
    if (event.target.closest(".close")) return dialog.close();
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
  if (!validRun(sample)) throw Error("Invalid recording");
  replay(!window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  liveFeed();
  requestAnimationFrame(tick);
} catch {
  label("note", "The recording could not be loaded. Start the dashboard with python3 app.py.");
}
