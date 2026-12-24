import { clock, metrics, phase, Practice, previewRun, snapshot, validRun } from "./replay.mjs";
import { buildFlow, paintFlow, shade } from "./flow.mjs";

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
let practice, suggested, sourceMode, tour;
function stopTour() {
  window.clearTimeout(tour);
  tour = null;
  $("tour").lastElementChild.textContent = "Show me how";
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
  lastData = "",
  generation = 0;
const color = (n) => shade(n, run.agents[n - 1]);
function puck(id) {
  const image = element("img", undefined, "puck");
  image.src = `${color(id)}.webp`;
  image.alt = "";
  return image;
}
function buildDeck() {
  buildFlow(
    run,
    puck,
    (id) => {
      if (practice) {
        practice.send(id);
        select(id);
      } else select(id, true);
    },
    (index, id) => {
      if (!id) return;
      if (practice) practice.release(index);
      select(id);
    },
  );
}
function select(id, jump = false) {
  selected = id;
  label("name", run.agents[id - 1]);
  label("agent-label", `Actor ${String(id).padStart(3, "0")} · Antigravity SDK`);
  $("avatar").src = `${color(id)}.webp`;
  if (practice) {
    teach();
    return;
  }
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
  paintFlow(run, ids, waiting, selected, puck, animate, !!practice);
}
function teach() {
  const { slots, saved, queue } = practice;
  const name = run.agents[selected - 1];
  const slot = slots.indexOf(selected);
  const previous = saved.get(selected);
  const target = practice.target(selected);
  const resumed = slot >= 0 && previous != null;
  const swapped = resumed && previous !== slot;
  const queued = queue.includes(selected);
  const full = target < 0;
  const other = previous != null && slots[previous];
  label("completed", String(practice.turns));
  label("summary", String(practice.moved));
  label("file", previous != null || slot >= 0 ? "signup_clean.csv" : "Actor workspace");
  label(
    "output",
    resumed
      ? "Same session, same CSV. Signups by day:"
      : previous != null
        ? "The CSV is saved with the actor, even when it has no worker."
        : slot >= 0
          ? `${name} is saving the signup list. The file belongs to ${name}, not the worker.`
          : "Each actor keeps its own files and conversation. A worker runs just one actor at a time.",
  );
  showCounts(resumed && [1, 3, 2, 1, 4]);
  let title, detail, route, action;
  let illustrated = selected;
  if (slot >= 0) {
    route = `${name} → Worker ${pad(slot + 1)}`;
    title = swapped
      ? `Back on worker ${pad(slot + 1)}`
      : resumed
        ? "Conversation restored"
        : `Worker ${pad(slot + 1)} is running ${name}`;
    detail = swapped
      ? `${name} last ran on worker ${pad(previous + 1)}. The new worker reopened the same file.`
      : `Click worker ${pad(slot + 1)} to suspend ${name}. Another actor can use the worker while ${name} keeps the file.`;
    action = `Suspend ${name} · free W${pad(slot + 1)}`;
    suggested = () => {
      practice.release(slot);
      select(selected);
    };
  } else if (queued) {
    route = `${name} is queued`;
    title = "All five workers are busy";
    detail = `Click any occupied worker to free it. ${run.agents[queue[0] - 1]} is next in line.`;
    action = "Free worker 01";
    suggested = () => {
      const next = queue[0];
      practice.release(0);
      select(next);
    };
  } else if (
    previous != null &&
    practice.available === previous &&
    slots.every((id) => !id) &&
    saved.size === 1
  ) {
    const replacement = selected === 6 ? 2 : 6;
    illustrated = replacement;
    const guest = run.agents[replacement - 1];
    route = `${name} suspended · W${pad(previous + 1)} is free`;
    title = "Let someone else use it";
    detail = `Put ${guest} on ${name}’s old worker. Then bring ${name} back on another worker.`;
    action = `Run ${guest} on W${pad(previous + 1)}`;
    suggested = () => {
      practice.send(replacement);
      select(selected);
    };
  } else {
    route = full ? `All workers busy · Queue ${name}` : `${name} → Free worker ${pad(target + 1)}`;
    title = previous != null ? `Resume ${name}` : "Click a colored actor";
    detail = full
      ? "All workers are occupied. The next actor you click will wait for a free worker."
      : previous != null
        ? `${other ? run.agents[other - 1] + " took worker " + pad(previous + 1) + ". " : ""}Click ${name} to restore the session on worker ${pad(target + 1)}.`
        : `Click ${name} in the top grid. Watch the actor move into the free slot on worker ${pad(target + 1)}.`;
    action = full ? `Queue ${name}` : `${previous != null ? "Resume" : "Run"} ${name} on W${pad(target + 1)}`;
    suggested = () => {
      practice.send(selected);
      select(selected);
    };
  }
  label("guide-title", title);
  label("guide-text", detail);
  label("route", route);
  if (sourceMode === "try")
    label(
      "caption",
      `Interactive simulation · ${practice.turns || slots.some(Boolean) ? "Click an actor to run it, or its worker to suspend it" : "Click an actor to start"}`,
    );
  const destination = slot >= 0 ? slot : practice.target(illustrated);
  $("from-actor").src = `${color(illustrated)}.webp`;
  label("from-name", run.agents[illustrated - 1]);
  label("to-number", destination >= 0 ? `Worker ${pad(destination + 1)}` : "Queued");
  $("to-seat").replaceChildren(...(slot >= 0 ? [puck(selected)] : []));
  label("direction", queued ? "…" : "→");
  label("story-name", action);
  $("story").disabled = false;
  positions([...slots], queue, true);
}
function draw() {
  if (!run || practice) return;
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
  if (practice) {
    stopTour();
    suggested();
    return;
  }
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
function load(data, fresh, handsOn = false) {
  if (fresh) stopTour();
  if (!validRun(data)) throw Error("Invalid event data");
  run = data;
  practice = handsOn ? new Practice() : null;
  $("guide").hidden = !handsOn;
  $("events").hidden = handsOn;
  $("practice-tools").hidden = !handsOn;
  $("transport").hidden = handsOn;
  $("story-icon").setAttribute("href", handsOn ? "#play" : "#restart");
  $("story-icon").parentElement.classList.toggle("solid", handsOn);
  $("bench").hidden = false;
  $("connect").hidden = sourceMode !== "live";
  $("metrics").hidden = false;
  label("headline", `${run.agents.length} agents.`);
  label("capacity", `${run.workers} workers.`);
  if (!live) label("summary", `${metrics(run).median.toFixed(2)} s`);
  label("metric-label", live ? "Handoffs" : "Run median wake");
  $("metric-label").title = live
    ? "Actors that resumed on a different worker"
    : "All 110 turns: dispatch to acceptance, excluding queue and inference.";
  const source =
    run === preview
      ? sourceMode === "live"
        ? "Simulated demo · Waiting for your live run"
        : handsOn
          ? "Hands-on simulation · Click an actor to start"
          : "Simulated run · Four batches and two follow-ups"
      : live
        ? `Live mode · ${run.model === "scripted" ? "Scripted replies" : "Gemini"} · ${run.status}`
        : "Antigravity SDK + Gemini · Recorded on GKE";
  label("caption", source);
  $("caption").classList.toggle("preview", run === preview);
  label(
    "note",
    run === preview
      ? handsOn
        ? "Click an actor to run it. Click its worker to release it."
        : "Select Try it to place actors yourself."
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
    selected = live ? 1 : 2;
    following = live && run !== preview;
    time =
      run === preview
        ? 0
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
      if (data === null) load(preview, true, true);
      else
        load(
          data,
          !lastData || !run || run === preview || run.elapsed > data.elapsed || run.workers !== data.workers,
        );
      lastData = key;
    }
  } catch {
    if (version === generation) {
      if (lastData !== "error") {
        load(preview, true, true);
        label("caption", "Simulated preview · Cannot read the live run");
        lastData = "error";
      }
    }
  } finally {
    if (version === generation) setTimeout(() => liveFeed(version), 850);
  }
}
function mode(source) {
  generation++;
  sourceMode = source;
  live = source !== "replay";
  lastData = "";
  transport(false);
  following = false;
  $("try").setAttribute("aria-pressed", String(source === "try"));
  $("sample").setAttribute("aria-pressed", String(source === "replay"));
  $("live").setAttribute("aria-pressed", String(source === "live"));
  if (source === "live") liveFeed(generation);
  else if (source === "try") load(preview, true, true);
  else if (sample) load(sample, true);
}
$("clear").onclick = () => load(preview, true, true);
// Demonstrate the same four actions that the reader can perform by hand.
$("tour").onclick = () => {
  if (tour) {
    stopTour();
    return;
  }
  load(preview, true, true);
  $("tour").lastElementChild.textContent = "Stop tour";
  let remaining = 4;
  function advance() {
    suggested();
    if (--remaining) tour = window.setTimeout(advance, 2300);
    else stopTour();
  }
  advance();
};
document.addEventListener(
  "click",
  (event) => {
    if (tour && !$("tour").contains(event.target)) stopTour();
  },
  true,
);
$("watch").onclick = () => {
  load(preview, true);
  $("speed").value = "2";
  toggle();
};
$("toggle").onclick = toggle;
$("reset").onclick = () => seek(0);
$("seek").oninput = (event) => seek(Number(event.target.value));
$("story").onclick = () => {
  if (practice) {
    suggested();
    return;
  }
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
function fromURL() {
  const source = window.location.hash.slice(1);
  mode(["try", "live", "replay"].includes(source) ? source : "try");
}
function switchTo(source) {
  if (window.location.hash === "#" + source) mode(source);
  else window.location.hash = source;
}
$("try").onclick = () => switchTo("try");
$("live").onclick = () => switchTo("live");
$("sample").onclick = () => switchTo("replay");
$("connect").onclick = () => $("setup").showModal();
window.addEventListener("hashchange", fromURL);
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
  fromURL();
  requestAnimationFrame(tick);
} catch {
  label("note", "The recording could not be loaded. Start the dashboard with python3 app.py.");
}
