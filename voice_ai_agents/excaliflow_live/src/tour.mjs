// "Walk me through it": which boxes to visit, in which order, and when to move on. No canvas and no
// audio here, so the whole tour can be tested with a clock.

import { isBoxElement } from './diagram-engine.mjs';

const clean = (text, max = 60) => String(text || '').replace(/[\s\x00-\x1f\x7f]+/g, ' ').replace(/"/g, '\'').trim().slice(0, max);
const nameOf = el => clean(String(el.text || '').split('\n')[0]);
const byPosition = (a, b) => (Math.abs(a.y - b.y) > 16 ? a.y - b.y : a.x - b.x);

/** Sources before targets, one branch at a time, each box once. */
function storyOrder(boxes, edges) {
  const byId = new Map(boxes.map(b => [b.id, b]));
  const next = new Map(boxes.map(b => [b.id, []]));
  const waitsFor = new Map(boxes.map(b => [b.id, new Set()]));
  for (const e of edges) {
    next.get(e.from).push(byId.get(e.to));
    waitsFor.get(e.to).add(e.from);
  }
  const visited = new Set();
  const order = [];
  const open = () => boxes.filter(b => !visited.has(b.id));
  const ready = b => !visited.has(b.id) && waitsFor.get(b.id).size === 0;
  const visit = b => {
    visited.add(b.id);
    order.push(b);
    for (const n of next.get(b.id)) waitsFor.get(n.id).delete(b.id);
  };
  while (order.length < boxes.length) {
    let pick = null;
    // Go on from the latest box that leads somewhere, so the tour finishes a branch before the next one.
    for (let i = order.length - 1; i >= 0 && !pick; i--) pick = next.get(order[i].id).filter(ready).sort(byPosition)[0];
    pick ||= open().filter(ready).sort(byPosition)[0];
    // Only loops are left: enter where the story already is, or else at the top.
    pick ||= open().filter(b => order.some(o => next.get(o.id).includes(b))).sort(byPosition)[0] || open().sort(byPosition)[0];
    visit(pick);
  }
  return order;
}

/** Stops: { id, name, label, from: names, to: names, arrows: ids of arrows from boxes already visited }. */
export function planTour(elements, { only = null } = {}) {
  const all = elements.filter(isBoxElement);
  const ids = new Set(all.map(b => b.id));
  const edges = elements
    .filter(e => e?.type === 'arrow')
    .map(e => ({ id: e.id, from: e.startBinding?.elementId, to: e.endBinding?.elementId }))
    .filter(e => ids.has(e.from) && ids.has(e.to) && e.from !== e.to);
  const linked = new Set(edges.flatMap(e => [e.from, e.to]));
  const story = all.filter(b => linked.has(b.id) || (b.type !== 'sticky' && b.type !== 'text' && nameOf(b)));
  const byId = new Map(all.map(b => [b.id, b]));
  const order = only ? only.map(id => byId.get(id)).filter(Boolean) : storyOrder(story.length > 0 ? story : all, edges.filter(e => byId.has(e.from)));

  const names = list => [...new Set(list.map(id => nameOf(byId.get(id))).filter(Boolean))].slice(0, 5);
  const seen = new Set();
  const stops = [];
  for (const b of order) {
    if (!nameOf(b)) continue;
    stops.push({
      id: b.id,
      name: nameOf(b),
      label: clean(b.text),
      from: names(edges.filter(e => e.to === b.id).map(e => e.from)),
      to: names(edges.filter(e => e.from === b.id).map(e => e.to)),
      arrows: edges.filter(e => e.to === b.id && seen.has(e.from)).map(e => e.id)
    });
    seen.add(b.id);
  }
  return stops;
}

/** What Gemini is asked to say at one stop. */
export function stopMessage(stops, i) {
  const s = stops[i];
  const from = s.from.length > 0 ? `Comes from: ${s.from.join(', ')}.` : 'Nothing leads into it.';
  const to = s.to.length > 0 ? `Goes to: ${s.to.join(', ')}.` : 'Nothing follows it.';
  return `[tour] Box ${i + 1} of ${stops.length}: "${s.label || s.name}". ${from} ${to} One short sentence about what it does here.`;
}

const LET_SOUND_END_MS = 120;
const SOUND_LIMIT_MS = 1500;
const NO_ANSWER_MS = 7000;
const COUGH_MS = 2500; // after the last sound: words arrive about a second after a sentence ends
const NOISE_LIMIT_MS = 20_000;

/**
 * Runs a tour. The app leads: it asks Gemini for one sentence per box and moves the camera when the
 * last one has been heard, so voice and picture cannot drift apart. The next sentence is asked for a
 * moment earlier, which hides Gemini's half second of thinking behind the camera move.
 *
 * send(text): ask Gemini. visit(stop): move the camera. onPause(), onDone().
 * Call event() with every live event and tick({ quiet }) about ten times a second.
 */
export function createTour({ send, visit, hasBox, onPause, onDone, now = () => performance.now() }) {
  let stops = [];
  let i = 0;
  let mode = 'off'; // off, on, paused
  let askedAt = 0;
  let answered = false;
  let silentStops = 0;
  let leaving = null; // { since, to }: a sentence has ended, the camera leaves when it has been heard
  let user = null; // { since, heardAt, cut }: someone may be speaking
  let utterances = new Set(); // transcripts that began during this tour

  const ask = () => {
    askedAt = now();
    answered = false;
    return stopMessage(stops, i);
  };
  const nextStop = from => {
    let n = from;
    while (n < stops.length && !hasBox(stops[n].id)) n++;
    return n;
  };
  const begin = at => {
    i = at;
    mode = 'on';
    silentStops = 0;
    leaving = user = null;
    utterances = new Set();
    visit(stops[i]);
    return ask();
  };
  const leave = () => {
    const to = nextStop(i + 1);
    leaving = { since: now(), to };
    if (to >= stops.length) return;
    i = to;
    send(ask());
  };
  const pause = () => {
    if (mode !== 'on') return;
    mode = 'paused';
    leaving = user = null;
    onPause();
  };

  return {
    get active() { return mode === 'on'; },
    get paused() { return mode === 'paused'; },
    position: () => (mode === 'off' || stops.length === 0 ? null : { at: i + 1, of: stops.length, name: stops[i].name }),
    /** Starts at the first stop and returns what Gemini should be told. */
    begin(list) {
      stops = list;
      return begin(0);
    },
    /** Goes on with the sentence that was cut off, or returns null when there is nothing to continue. */
    resume() {
      const at = mode === 'paused' ? nextStop(i) : stops.length;
      return at < stops.length ? begin(at) : null;
    },
    pause,
    stop() {
      mode = 'off';
      leaving = user = null;
    },
    event(ev) {
      if (mode !== 'on') return;
      const type = ev?.event_type;
      if (type === 'output.transcript.start' && ev.source === 'user') {
        user = { since: now(), heardAt: now(), cut: user?.cut || false };
        utterances.add(ev.transcript_id);
      } else if (type === 'output.interrupted') {
        user = { since: user?.since ?? now(), heardAt: now(), cut: true };
      } else if (type === 'output.transcript.delta' && utterances.has(ev.transcript_id) && String(ev.text || '').trim()) {
        pause();
      } else if (type === 'output.audio.start') {
        answered = true;
        silentStops = 0;
      } else if (type === 'interaction.status_update' && ev.status === 'idle' && answered && !user) {
        leave();
      } else if (type === 'interaction.status_update' && ev.status === 'idle' && user) {
        user.idle = true;
      }
    },
    /** The microphone picks up sound. */
    heardSomething() {
      if (user) user.heardAt = now();
    },
    tick({ quiet = true } = {}) {
      if (mode !== 'on') return;
      if (user) {
        if (now() - user.heardAt < COUGH_MS && now() - user.since < NOISE_LIMIT_MS) return;
        // Nobody said a word after all.
        const { cut, idle } = user;
        user = null;
        if (cut) send(ask());
        else if (idle && answered) leave();
      }
      if (leaving) {
        const waited = now() - leaving.since;
        if ((!quiet || waited < LET_SOUND_END_MS) && waited < SOUND_LIMIT_MS) return;
        const { to } = leaving;
        leaving = null;
        if (to < stops.length) visit(stops[to]);
        else {
          mode = 'off';
          stops = [];
          onDone();
        }
      } else if (!answered && now() - askedAt > NO_ANSWER_MS) {
        if (++silentStops > 1) pause();
        else leave();
      }
    }
  };
}
