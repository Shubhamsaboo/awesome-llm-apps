// Actors keep their color when they move. Only an empty worker has no color.
const colors = ["peach", "cobalt", "honey", "orchid", "ice", "jade"];
export function shade(id, name) {
  if (name === "Sofia" || name === "Agent 001") return "jade";
  if (name === "Daniel" || name === "Agent 003") return "orchid";
  return colors[(id * 5 + Math.floor(id / 5) * 3) % colors.length];
}

const number = (n) => String(n).padStart(2, "0");
const flow = document.getElementById("flow");
const actors = document.getElementById("agents");
const deck = document.getElementById("deck");
const queue = document.getElementById("queue");
const routes = document.getElementById("routes");
const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
let last = [],
  focus,
  signature;

function pathFor(actor, worker) {
  const origin = flow.getBoundingClientRect();
  const a = actors.children[actor - 1].getBoundingClientRect();
  const w = deck.children[worker].getBoundingClientRect();
  const x = Math.min(origin.width - 1, a.right - origin.left + 2),
    y = a.bottom - origin.top - 4;
  const end = w.left + w.width / 2 - origin.left,
    bottom = w.top - origin.top - 3;
  const bank = actors.getBoundingClientRect().bottom - origin.top + 6;
  const tray = deck.children[0].getBoundingClientRect().top - origin.top;
  const lane = w.top - origin.top > tray + 5 ? w.left - origin.left - 2 : end;
  const bend = (bank + tray) / 2;
  return `M ${x} ${y} L ${x} ${bank} C ${x} ${bend}, ${lane} ${bend}, ${lane} ${tray - 9} L ${lane} ${bottom - 4} L ${end} ${bottom - 4} L ${end} ${bottom}`;
}

function trace() {
  const path = focus ? pathFor(...focus) : "";
  for (const line of [routes.children[0], routes.children[1]]) line.setAttribute("d", path);
  const end = focus && routes.children[1].getPointAtLength(routes.children[1].getTotalLength());
  routes.children[2].setAttribute("d", end ? `M${end.x - 5} ${end.y - 5}l5 5 5-5` : "");
}
function clearFlights() {
  for (const flight of flow.querySelectorAll(".traveler, #routes path:not([id])")) flight.remove();
}

// Motion paths use pixel coordinates from the previous layout.
new window.ResizeObserver(() => {
  clearFlights();
  trace();
}).observe(flow);

function travel(id, index, departing) {
  const origin = flow.getBoundingClientRect();
  const seat = deck.children[index].querySelector(".seat").getBoundingClientRect();
  const actor = actors.children[id - 1];
  const face = actor.querySelector("img");
  const start = (face.offsetWidth ? face : actor).getBoundingClientRect();
  const sx = start.left + start.width / 2 - origin.left,
    sy = start.top + start.height / 2 - origin.top;
  const tx = seat.left + seat.width / 2 - origin.left,
    ty = seat.top + seat.height / 2 - origin.top;
  const path = `M ${sx} ${sy} C ${sx} ${sy + (ty - sy) * 0.62}, ${tx} ${ty - (ty - sy) * 0.5}, ${tx} ${ty}`;
  const ghost = face.cloneNode();
  ghost.className = "traveler";
  ghost.style.offsetPath = `path('${path}')`;
  flow.append(ghost);
  const duration = departing ? 410 : 650;
  const animation = ghost.animate(
    [
      { offsetDistance: "0%", transform: `scale(${start.width / 42})` },
      { offsetDistance: "48%", transform: "scale(1.2)" },
      { offsetDistance: "100%", transform: `scale(${seat.width / 45})` },
    ],
    { duration, easing: "cubic-bezier(.3,.02,.3,1)", direction: departing ? "reverse" : "normal" },
  );
  const streak = document.createElementNS(routes.namespaceURI, "path");
  streak.setAttribute("d", path);
  streak.setAttribute("pathLength", "1");
  streak.setAttribute("stroke", window.getComputedStyle(actor).getPropertyValue("--tone").trim());
  streak.setAttribute("stroke-dasharray", ".3 1");
  routes.append(streak);
  streak.animate(
    [{ strokeDashoffset: 0, opacity: 0.05 }, { opacity: 0.95 }, { strokeDashoffset: -0.98, opacity: 0 }],
    { duration, easing: "ease-in-out", direction: departing ? "reverse" : "normal", fill: "forwards" },
  );
  animation.onfinish = animation.oncancel = () => {
    ghost.remove();
    streak.remove();
  };
  const target = departing ? face : deck.children[index].querySelector("img");
  target?.animate([{ opacity: 0 }, { opacity: 0, offset: 0.87 }, { opacity: 1 }], { duration });
}

export function buildFlow(run, puck, choose, inspect) {
  last = [];
  focus = signature = null;
  clearFlights();
  flow.dataset.size = run.workers;
  actors.replaceChildren(
    ...run.agents.map((name, index) => {
      const id = index + 1;
      const button = document.createElement("button");
      button.dataset.color = shade(id, name);
      const text = document.createElement("span");
      text.textContent = name.replace(/^Agent 0/, "");
      const marker = document.createElement("small");
      button.append(puck(id), text, marker);
      button.onclick = () => choose(id);
      return button;
    }),
  );
  deck.classList.toggle("pair", run.workers === 2);
  deck.classList.toggle("single-row", run.workers === 5);
  deck.replaceChildren(
    ...Array.from({ length: run.workers }, (_, i) => {
      const button = document.createElement("button");
      button.className = "slot";
      const label = document.createElement("small");
      label.textContent = `W${number(i + 1)}`;
      const seat = document.createElement("span");
      seat.className = "seat";
      const name = document.createElement("span");
      name.className = "name";
      button.append(label, seat, name);
      button.onclick = () => inspect(last[i]);
      return button;
    }),
  );
}

export function paintFlow(run, ids, waiting, selected, puck, animate) {
  const key = `${ids}|${selected}|${waiting}`;
  if (signature === key) return;
  signature = key;
  const changes = [];
  ids.forEach((id, i) => {
    const slot = deck.children[i];
    if (last[i] !== id) {
      const name = id ? run.agents[id - 1] : "Free";
      slot.dataset.color = id ? shade(id, name) : "free";
      slot.children[1].replaceChildren(...(id ? [puck(id)] : []));
      slot.children[2].textContent = name.replace(/^Agent 0/, "");
      slot.setAttribute("aria-label", `Worker ${i + 1}: ${name}`);
      slot.disabled = !id;
      if (last[i]) changes.push([last[i], i, true]);
      if (id) changes.push([id, i, false]);
    }
    slot.setAttribute("aria-pressed", String(id === selected));
  });
  Array.from(actors.children).forEach((button, i) => {
    const id = i + 1,
      worker = ids.indexOf(id),
      queued = waiting.includes(id);
    const where = worker >= 0 ? `worker ${number(worker + 1)}` : queued ? "queued" : "not on a worker";
    button.dataset.state = worker >= 0 ? "active" : queued ? "queued" : "idle";
    button.lastChild.textContent = worker >= 0 ? `↓${number(worker + 1)}` : queued ? "Q" : "";
    button.title = `${run.agents[i]} · ${where}`;
    button.setAttribute("aria-label", button.title);
    button.setAttribute("aria-pressed", String(id === selected));
  });
  queue.hidden = !waiting.length;
  queue.replaceChildren(`Queued ${waiting.length}`, ...waiting.slice(0, 4).map(puck));
  const active = ids.indexOf(selected);
  focus = active >= 0 ? [selected, active] : null;
  trace();
  if (animate && !reduced.matches) {
    for (const change of changes) travel(...change);
  } else {
    clearFlights();
  }
  last = ids;
}
