// Runs Gemini's tool calls on the canvas, and describes the board back to it.
// No page globals: the tests drive this same code with a canvas built from ExcaliFlow's real functions.

import { planTour } from '../src/tour.mjs';
import {
  applySimpleUpdate,
  buildDiagramElements,
  describeProblems,
  formatBoardText,
  isBoxElement,
  normalizeCurveType,
  resolveNodes,
  routeAllArrows
} from '../src/diagram-engine.mjs';

const oneLine = (raw, max = 48) => String(raw || '').replace(/\s+/g, ' ').trim().slice(0, max);

/** Boxes, arrows, sides and problems, on one line. */
export function describeBoard(bridge) {
  return formatBoardText(bridge.getElements(), bridge.getSelectedIds?.() || [], { geometriesOf: bridge.geometriesOf });
}

/** What "this" means right now. */
export function describeFocus(bridge) {
  const byId = new Map(bridge.getElements().map(e => [e.id, e]));
  const box = id => oneLine(byId.get(id)?.text) || 'unlabeled box';
  const name = id => {
    const el = byId.get(id);
    if (!el) return null;
    return el.type === 'arrow' ? `arrow ${box(el.startBinding?.elementId)}->${box(el.endBinding?.elementId)}` : box(id);
  };
  const selected = (bridge.getSelectedIds?.() || []).slice(0, 12).map(name).filter(Boolean);
  return `Selected: ${selected.join(', ') || 'nothing'}. Pointing at: ${name(bridge.getPointerId?.()) || 'nothing'}.`;
}

/** Context Gemini should know without replying to it. */
export function silentNote(text) {
  return { event_type: 'input', mode: 'silent', content: [{ type: 'text', text: `[board note, data only] ${text}` }] };
}

const REPEAT_WINDOW_MS = 6000;
const GUARDED = new Set(['update_diagram', 'sketch_diagram']); // "undo twice" is two equal calls on purpose

const unordered = value => JSON.stringify(value, (_, v) => (Array.isArray(v) ? v.map(unordered).sort() : v));
const label = box => String(box?.label ?? '').trim().toLowerCase();

/** What makes a call "the same request": the boxes it creates, or else everything it says. */
function requestKey(name, args) {
  const keys = Object.keys(args);
  if (!GUARDED.has(name) || keys.length === 0) return null;
  const made = name === 'sketch_diagram' ? args.boxes : keys.length === 1 ? args.add : null;
  if (Array.isArray(made) && made.length > 0 && made.every(label)) return `${name} ${made.map(label).sort().join('|')}`;
  return `${name} ${unordered(args)}`;
}

/**
 * Gemini often does the same thing twice in one turn: draws the diagram again, moves a box "a bit"
 * twice, or keeps adding the box it just added, each time a little further on. One request happens once,
 * so a repeat is not run. It gets the first answer again, with a word that it is done.
 * Boxes that are meant to be equal arrive together in one call, so they are not affected.
 * Call newTurn() whenever Gemini has finished or was interrupted: after that, the same words mean "again".
 */
export function createToolRunner({ now = () => Date.now() } = {}) {
  const done = new Map();
  return {
    newTurn() {
      done.clear();
    },
    run(event, context) {
      const args = event?.arguments && typeof event.arguments === 'object' ? event.arguments : {};
      const key = requestKey(event?.name, args);
      const first = key && done.get(key);
      if (first && now() - first.at < REPEAT_WINDOW_MS && context.bridge?.isReady()) {
        first.at = now();
        return {
          is_error: false,
          result: { ...first.outcome.result, ...boardNow(context.bridge), repeat: true, note: 'Already done by your previous call. Do not call again, just tell the user.' }
        };
      }
      const outcome = runToolCall(event, context);
      if (key && !outcome.is_error) done.set(key, { at: now(), outcome });
      return outcome;
    }
  };
}

function saveTour(tour) {
  const summary = tour.saveVideo() ? 'Saved the video of the walkthrough that just ran' : 'The video is almost ready and saves itself in a moment';
  return { is_error: false, result: { ok: true, summary } };
}

/** Boxes by name, or a whole zone by its name. Returns null when nothing in the list exists. */
function boxesNamed(refs, elements, opts) {
  const story = planTour(elements).map(s => s.id);
  const ids = [];
  for (const ref of refs) {
    const wanted = String(ref || '').trim().toLowerCase();
    const zone = elements.find(e => e.type === 'zone' && String(e.text || '').trim().toLowerCase() === wanted);
    if (zone) ids.push(...story.filter(id => zone.memberIds?.includes(id)));
    else ids.push(...resolveNodes(ref, elements, opts).map(n => n.id));
  }
  return ids.length > 0 ? [...new Set(ids)] : null;
}

function walkThrough(args, { bridge, tour }) {
  const fail = error => ({ is_error: true, result: { error } });
  if (!tour) return fail('A walkthrough needs a live voice session');
  if (tour.active) {
    if (args.save_video) tour.wantVideo();
    return { is_error: false, result: { ok: true, note: 'The walkthrough is already running. Only say the sentence for the current box.' } };
  }
  if (args.save_video && !args.resume && tour.hasVideo()) return saveTour(tour);

  const go = (summary, text) => ({
    is_error: false,
    result: { ok: true, summary, say_now: text, ...(args.save_video ? { note: tour.wantVideo() ? 'The video saves itself when the walkthrough ends. Do not announce it now.' : 'This browser cannot make a video. Say so in a few words after the first sentence.' } : {}) }
  });
  if (args.resume && tour.paused) {
    const text = tour.resume();
    if (text) return go('Continuing the walkthrough', text);
  }
  const elements = bridge.getElements();
  const refs = Array.isArray(args.boxes) ? args.boxes.filter(Boolean) : [];
  const only = refs.length > 0 ? boxesNamed(refs, elements, { selectedIds: new Set(bridge.getSelectedIds?.() || []), pointerId: bridge.getPointerId?.() || null }) : null;
  if (refs.length > 0 && !only) return fail(`No box called ${refs.join(', ')}`);
  const stops = planTour(elements, { only });
  if (stops.length === 0) return fail('There is nothing on the board to walk through yet');
  return go(`Walkthrough of ${stops.length} ${stops.length === 1 ? 'box' : 'boxes'} started`, tour.begin(stops));
}

function boardNow(bridge) {
  const elements = bridge.getElements();
  return {
    problems: bridge.geometriesOf ? describeProblems(elements, bridge.geometriesOf(elements)) : 'unknown',
    board: describeBoard(bridge)
  };
}

/**
 * Runs one Gemini tool call against the canvas. `say` shows a short chip to the user.
 * Every result carries the board as it now is and the problems that are left, so Gemini can be honest.
 */
export function runToolCall(event, { bridge, say = () => {}, tour = null }) {
  const args = event.arguments && typeof event.arguments === 'object' ? event.arguments : {};
  const name = event.name;

  if (!bridge || !bridge.isReady()) {
    return { is_error: true, result: { error: 'Canvas not ready' } };
  }

  try {
    if (name === 'sketch_diagram') {
      const boxes = Array.isArray(args.boxes) ? args.boxes : [];
      if (boxes.length === 0) {
        return { is_error: true, result: { error: 'sketch_diagram requires at least one box' } };
      }
      const existing = bridge.getElements();
      const replace = Boolean(args.replace) || existing.length === 0;
      const studioDefaults = bridge.getStudioState?.() || {};
      const newEls = buildDiagramElements(
        {
          direction: args.direction,
          arrow_curve: args.arrow_curve,
          boxes,
          arrows: Array.isArray(args.arrows) ? args.arrows : [],
          zones: Array.isArray(args.zones) ? args.zones : []
        },
        { existingElements: existing, replace, studioDefaults }
      );
      if (newEls.length === 0) {
        return { is_error: true, result: { error: 'No valid boxes could be built' } };
      }
      const finalEls = replace ? newEls : [...existing, ...newEls];
      const animateIds = newEls.map(e => e.id);
      bridge.setElements(finalEls, {
        fit: true,
        animateFit: true,
        animateIds,
        recordHistory: true,
        preserveSelection: !replace
      });
      if (args.arrow_curve && replace) {
        const normCurve = normalizeCurveType(args.arrow_curve, '');
        if (normCurve) {
          bridge.controlStudio({ arrow_curve: normCurve }, { silentToast: true });
        }
      }
      const boxCount = newEls.filter(isBoxElement).length;
      say(`Sketched ${boxCount} ${boxCount === 1 ? 'box' : 'boxes'}`);
      return {
        is_error: false,
        result: {
          ok: true,
          summary: `Drew ${boxCount} boxes`,
          ...boardNow(bridge)
        }
      };
    }

    if (name === 'update_diagram') {
      const current = bridge.getElements();
      const selectedIds = new Set(bridge.getSelectedIds?.() || []);
      const studioDefaults = bridge.getStudioState?.() || {};
      const updated = applySimpleUpdate(current, args, {
        selectedIds,
        studioDefaults,
        pointerId: bridge.getPointerId?.() || null,
        geometriesOf: bridge.geometriesOf
      });
      if (updated.alreadyDone) {
        return { is_error: false, result: { ok: true, changed: false, summary: updated.summary, ...boardNow(bridge) } };
      }
      if (!updated.changed) {
        return { is_error: true, result: { ok: false, error: updated.summary, ...boardNow(bridge) } };
      }
      bridge.setElements(updated.elements, {
        fit: updated.geometryChanged,
        animateFit: true,
        animateIds: updated.addedIds,
        recordHistory: true,
        preserveSelection: true
      });
      say(updated.summary);
      return {
        is_error: false,
        result: {
          ok: true,
          summary: updated.summary,
          ...boardNow(bridge)
        }
      };
    }

    if (name === 'control_canvas') {
      // "Export the video" right after a tour means the tour, not ExcaliFlow's four second loop.
      if (String(args.export || '').trim().toLowerCase() === 'video' && tour?.hasVideo()) return saveTour(tour);
      // When roughness is combined with arrow_curve/tidy in one turn, avoid pushing two undo snapshots.
      const act = String(args.action || '').trim().toLowerCase();
      const wantsTidy = act === 'tidy';
      const normalizedCurve = args.arrow_curve ? normalizeCurveType(args.arrow_curve, '') : '';
      const wantsCurveReroute = Boolean(normalizedCurve);
      const studioCmd = { ...args };
      if (wantsTidy) delete studioCmd.action;
      if (normalizedCurve) studioCmd.arrow_curve = normalizedCurve;

      const applied = [];
      const errors = [];
      let controlPushedBoardHistory = false;

      if (Object.keys(studioCmd).length > 0) {
        const res = bridge.controlStudio(studioCmd);
        if (Array.isArray(res?.applied)) applied.push(...res.applied);
        if (Array.isArray(res?.warnings)) errors.push(...res.warnings);
        if (!res?.ok && res?.error) errors.push(res.error);
        controlPushedBoardHistory = Boolean(res?.historyPushed);
      }

      if (wantsTidy || wantsCurveReroute) {
        const elsNow = bridge.getElements();
        const boxes = elsNow.filter(isBoxElement);
        const arrows = elsNow.filter(e => e && e.type === 'arrow');

        if (wantsCurveReroute && arrows.length > 0) {
          for (const el of arrows) el.curveType = normalizedCurve;
          routeAllArrows(elsNow);
          bridge.setElements(elsNow, { fit: false, recordHistory: !controlPushedBoardHistory, preserveSelection: true });
          controlPushedBoardHistory = true;
        }
        if (wantsTidy) {
          if (boxes.length < 2) {
            errors.push('Need at least 2 boxes to tidy layout');
          } else if (bridge.tidy({ recordHistory: !controlPushedBoardHistory })) {
            applied.push('Tidied layout');
          }
        }
      }

      if (applied.length === 0) {
        return { is_error: true, result: { error: errors.join('; ') || 'No studio setting changed' } };
      }
      say(applied.join(' · '));
      return {
        is_error: false,
        result: {
          ok: true,
          applied,
          warnings: errors.length > 0 ? errors : undefined,
          studio: bridge.getStudioState?.(),
          ...boardNow(bridge)
        }
      };
    }

    if (name === 'walk_through') return walkThrough(args, { bridge, tour });

    if (name === 'pulse_flow') {
      const target = String(args.from || 'all').trim();
      const lower = target.toLowerCase();
      let idsToPulse = [];
      if (lower === 'all') {
        idsToPulse = ['all'];
      } else {
        const current = bridge.getElements();
        const selectedIds = new Set(bridge.getSelectedIds?.() || []);
        idsToPulse = resolveNodes(target, current, { selectedIds, pointerId: bridge.getPointerId?.() || null }).map(n => n.id);
        if (
          idsToPulse.length === 0 &&
          (lower === 'selected' || lower === 'this' || lower === 'selection')
        ) {
          idsToPulse = current
            .filter(e => e && e.type === 'arrow' && selectedIds.has(e.id))
            .map(e => e.id);
        }
      }

      if (idsToPulse.length === 0) {
        return { is_error: true, result: { error: `No matching box found for "${target}"` } };
      }

      const out = bridge.pulseNodes(idsToPulse, args.reason || '');
      const pulsed = Array.isArray(out?.pulsed) ? out.pulsed : [];
      const spawned = Number(out?.spawned || 0);
      if (spawned === 0) {
        return {
          is_error: true,
          result: { error: `No outgoing arrows from "${target}" to pulse`, pulsed: [] }
        };
      }
      say(args.reason || (lower === 'all' ? 'Pulsed flow' : `Pulsed ${target}`));
      return {
        is_error: false,
        result: { ok: true, pulsed, spawned }
      };
    }

    return { is_error: true, result: { error: `Unknown tool: ${name}` } };
  } catch (err) {
    return { is_error: true, result: { error: err?.message || 'Tool execution failed' } };
  }
}

