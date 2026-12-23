// The arguments are on window.__args by the time this runs.
const args = window.__args || {};
const prs = Array.isArray(args.prs) ? args.prs : [];
const lanes = [
  { key: "PASS", name: "Ready to merge", cls: "pass" },
  { key: "FAIL", name: "Needs changes", cls: "fail" },
  { key: "BLOCKED", name: "Needs a human", cls: "blocked" },
];
const KINDS = { feat: "Feature", fix: "Fix", docs: "Docs", chore: "Chore", refactor: "Refactor", test: "Tests", perf: "Speed", ci: "Build", build: "Build" };
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function split(title) {
  const m = String(title || "").match(/^(\w+)(?:\(([^)]+)\))?!?:\s*(.+)$/);
  if (!m) return { kind: "", area: "", text: title || "" };
  const text = m[3].charAt(0).toUpperCase() + m[3].slice(1);
  return { kind: KINDS[m[1].toLowerCase()] || m[1], area: m[2] || "", text };
}
function ci(p) {
  const s = String(p.ci || "").toLowerCase();
  if (!s) return "";
  const ok = /green|pass|success/.test(s), bad = /fail|red|error/.test(s);
  const label = ok ? "Checks passing" : bad ? "Checks failing" : "Checks running";
  return `<span class="ci ${ok ? "ok" : bad ? "bad" : ""}"><i></i>${label}</span>`;
}
function card(p, lane) {
  const t = split(p.title);
  const tags = [`<span class="tag num">#${esc(p.number)}</span>`, t.kind && `<span class="tag">${esc(t.kind)}</span>`, t.area && `<span class="tag">${esc(t.area)}</span>`].filter(Boolean).join("");
  const av = p.author ? `<img class="av" src="https://github.com/${encodeURIComponent(p.author)}.png?size=40" alt="">` : "";
  return `<div class="card ${lane.cls}">
    <div class="body">
      <div class="tags">${tags}</div>
      <div class="t">${esc(t.text)}</div>
      ${p.note && lane.key !== "PASS" ? `<div class="why">${esc(p.note)}</div>` : ""}
    </div>
    ${p.checked ? `<div class="tested">Tested: ${esc(p.checked)}</div>` : ""}
    <div class="foot">${av}<span class="who">${esc(p.author || "")}</span>${ci(p)}</div>
  </div>`;
}
const total = prs.length;
const count = (k) => prs.filter((p) => String(p.verdict || "").toUpperCase().startsWith(k)).length;
document.getElementById("title").textContent = args.title || "PR review board";
document.getElementById("sub").textContent = args.subtitle || `${total} PRs · ${count("PASS")} ready to merge`;
document.getElementById("lanes").innerHTML = lanes.map((lane) => {
  const items = prs.filter((p) => String(p.verdict || "").toUpperCase().startsWith(lane.key));
  return `<div class="lane ${lane.cls}">
    <div class="lane-h"><span class="dot"></span>${lane.name}<span class="n">${items.length}</span></div>
    ${items.map((p) => card(p, lane)).join("") || `<div class="empty">Nothing here</div>`}
  </div>`;
}).join("");
