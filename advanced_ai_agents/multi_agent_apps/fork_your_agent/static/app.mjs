import { LABEL, finishedAt, stepAt, title, wakeSeconds } from './replay.mjs';

const SPEED = 0.4; // Real runs are over in seconds, so play them slowly.
const $ = id => document.getElementById(id);
const run = await (await fetch('run.json')).json();
const end = finishedAt(run.events);
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
let time = still ? end : 0;
let playing = !still;
let selected = 'parent';
let last = null;

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function fill(node, name, status) {
  node.replaceChildren(element('strong', name), element('span', status));
}

const cards = new Map(run.branches.map(branch => {
  const card = document.createElement('button');
  card.type = 'button';
  card.className = 'node';
  card.addEventListener('click', () => select(branch.name));
  $('branches').append(card);
  return [branch.name, card];
}));
$('parent').addEventListener('click', () => select('parent'));

function select(name) {
  selected = name;
  draw();
  showDetail();
}

function showDetail() {
  const box = $('detail');
  if (selected === 'parent') {
    const { parent } = run;
    box.replaceChildren(
      element('h2', 'The original agent'),
      element('p', `It ran the tests, saw ${parent.failed_tests.join(', ')} fail, and was frozen with its session still open. The snapshot is ${Math.round(parent.snapshot_bytes / 1e6)} MB.`),
      element('p', `Ticket ${parent.ticket} came up only in its conversation, not in the project files. Every fork still knew it.`),
      element('h3', 'The bug'), element('pre', run.bug.trim()));
    return;
  }
  const branch = run.branches.find(b => b.name === selected);
  const over = ['passed', 'failed'].includes(stepAt(run.events, selected, time));
  const parts = [element('h2', title(branch.name)),
    element('p', `Woke in ${wakeSeconds(run.events, branch.name).toFixed(2)} s.`)];
  if (over) {
    let verdict = `Failed ${branch.failed_tests.join(', ')}.`;
    if (branch.name === run.winner) verdict = 'Passed every test with the shortest fix, so it wins.';
    else if (branch.passed) verdict = 'Passed every test, but another fix was shorter.';
    parts.push(element('p', verdict), element('h3', 'Its split.py'), element('pre', branch.code.trim()));
  } else parts.push(element('p', 'Its result appears when its tests finish.'));
  box.replaceChildren(...parts);
}

function drawLinks() {
  const area = $('tree').getBoundingClientRect();
  const from = $('parent').getBoundingClientRect();
  const stacked = getComputedStyle($('tree')).flexDirection === 'column';
  const svg = $('links');
  svg.setAttribute('viewBox', `0 0 ${area.width} ${area.height}`);
  svg.replaceChildren(...[...cards].map(([name, card]) => {
    const to = card.getBoundingClientRect();
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    const y2 = to.top + to.height / 2 - area.top;
    const x2 = to.left - area.left;
    if (stacked) {
      const x1 = from.left - area.left + 12;
      path.setAttribute('d', `M${x1} ${from.bottom - area.top} V${y2} H${x2}`);
    } else {
      const x1 = from.right - area.left;
      const y1 = from.top + from.height / 2 - area.top;
      const mid = (x1 + x2) / 2;
      path.setAttribute('d', `M${x1} ${y1} C${mid} ${y1} ${mid} ${y2} ${x2} ${y2}`);
    }
    path.dataset.step = card.dataset.step;
    if (card.dataset.winner) path.dataset.winner = 'true';
    return path;
  }));
}

function draw() {
  const now = stepAt(run.events, 'parent', time);
  fill($('parent'), 'Original agent', LABEL[now] ?? 'Not started');
  $('parent').dataset.step = now ?? 'none';
  $('parent').setAttribute('aria-pressed', selected === 'parent');
  for (const branch of run.branches) {
    const card = cards.get(branch.name);
    const step = stepAt(run.events, branch.name, time);
    const won = time >= end && branch.name === run.winner;
    let status = LABEL[step] ?? 'Not forked yet';
    if (step === 'failed') status = 'Failed ' + branch.failed_tests.join(', ');
    if (won) status = 'Winner: shortest passing fix';
    fill(card, title(branch.name), status);
    card.dataset.step = step ?? 'none';
    if (won) card.dataset.winner = 'true'; else delete card.dataset.winner;
    card.setAttribute('aria-pressed', selected === branch.name);
  }
  $('seek').value = time;
  $('clock').value = `${time.toFixed(1)} / ${end.toFixed(1)} s`;
  $('play').textContent = playing ? 'Pause' : time >= end ? 'Replay' : 'Play';
  drawLinks();
}

function tick(stamp) {
  if (!playing) { last = null; return; }
  const before = time;
  time = Math.min(end, time + (last === null ? 0 : (stamp - last) / 1000 * SPEED));
  last = stamp;
  if (time >= end) playing = false;
  draw();
  if (selected !== 'parent' && stepAt(run.events, selected, before) !== stepAt(run.events, selected, time)) showDetail();
  requestAnimationFrame(tick);
}

$('play').addEventListener('click', () => {
  if (!playing && time >= end) time = 0;
  playing = !playing;
  draw();
  showDetail();
  if (playing) requestAnimationFrame(tick);
});
$('seek').max = end;
$('seek').addEventListener('input', event => {
  playing = false;
  time = Number(event.target.value);
  draw();
  showDetail();
});
addEventListener('resize', drawLinks);
const replies = run.model === 'scripted' ? 'Model replies are scripted.' : `Model: ${run.model}.`;
$('source').textContent = `Recorded on gVisor ${run.gvisor}, shown at ${SPEED}× speed. ${replies} The sandboxes, file edits and test results are real.`;
draw();
showDetail();
requestAnimationFrame(tick);
