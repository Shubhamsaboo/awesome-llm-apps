// Runs inside the ExcaliFlow iframe. Swaps ExcaliFlow's arrow geometry for routes that go around boxes,
// without editing advanced_llm_apps/excaliflow/index.html. Drawing, comets, hit testing and SVG export
// all read the same geometry, so they follow automatically.

import { routeScene } from '../src/arrow-router.mjs';
import { installCanvasFeel } from './canvas-feel.mjs';
import { isBoxElement, layoutDiagramTopology, refitZones, routeAllArrows } from '../src/diagram-engine.mjs';

const CACHED_SCENES = 4;
const LAYOUT_FIELDS = ['x', 'y', 'width', 'height', 'x2', 'y2', 'memberIds', 'curveOffset', 'startBinding', 'endBinding'];

function movingIdsOf(state) {
  if (state?.drag?.mode === 'move') return new Set(state.drag.initialPositions?.keys?.() || []);
  // ExcaliFlow clears `drag` before it splits an arrow with the dropped box.
  if (state?.splitTargetArrowId) return new Set(state.selectedIds || []);
  return null;
}

/** Everything a route depends on, so routes are only recomputed when one of these changes. */
function sceneKey(elements, movingIds, skipMoving = false) {
  let key = '';
  for (const e of elements) {
    if (!e) continue;
    if (e.type === 'arrow') {
      const s = e.startBinding;
      const t = e.endBinding;
      if (s?.pin || t?.pin || e.avoidIds?.length) key += `p${s?.pin},${t?.pin},${e.avoidIds};`;
      if (!s?.elementId || !t?.elementId) continue;
      key += `a${e.id},${s.elementId},${s.side},${s.auto ? 1 : 0}${s.lockSide ? 1 : 0},${t.elementId},${t.side},${t.auto ? 1 : 0}${t.lockSide ? 1 : 0},${e.curveType},${e.curveOffset || 0},${(e.curveOffset && `${s.focusAngle},${t.focusAngle}`) || ''};`;
    } else if (e.type === 'zone') {
      if (!skipMoving) key += `z${e.x},${e.y},${e.width},${e.height};`;
    } else if (isBoxElement(e) && !(skipMoving && movingIds.has(e.id))) {
      key += `b${e.id},${e.type},${e.x},${e.y},${e.width},${e.height};`;
    }
  }
  return movingIds ? `${key}|${[...movingIds].join()}` : key;
}

export function installCanvasRouter(win) {
  const nativeGeometry = win.getArrowGeometry;
  const nativeShaft = win.drawArrowShaft;
  const nativeSvgPath = win.buildArrowSvgPathD;
  if (win.__arrowRouterInstalled || typeof nativeGeometry !== 'function') return false;
  win.__arrowRouterInstalled = true;

  const cache = new Map();
  let lastMap = null;
  let lastVersion = null;
  let lastRoutes = null;
  let lastQuick = false;
  let drag = null; // { key, routes } from the first frame of the current drag

  function routesFor(map, quick = Boolean(win.state?.layoutAnim)) {
    // ExcaliFlow reuses one element map per scene version, so most calls in a frame stop here.
    const version = win.renderState?.sceneVersion;
    if (map === lastMap && version !== undefined && version === lastVersion && quick === lastQuick) return lastRoutes;
    const elements = [...map.values()];
    const movingIds = movingIdsOf(win.state);
    const scene = sceneKey(elements, movingIds);
    const key = quick ? `quick ${scene}` : scene;
    let routes = cache.get(scene) || cache.get(key);
    if (!routes) {
      const dragKey = movingIds ? sceneKey(elements, movingIds, true) : null;
      const settled = dragKey && drag?.key === dragKey ? drag.routes : null;
      routes = routeScene(elements, { movingIds, nativeGeometry, settled, quick });
      if (!dragKey) drag = null;
      else if (!settled) drag = { key: dragKey, routes };
      if (cache.size >= CACHED_SCENES) cache.delete(cache.keys().next().value);
      cache.set(key, routes);
    }
    lastMap = map;
    lastVersion = version;
    lastRoutes = routes;
    lastQuick = quick;
    return routes;
  }

  win.getArrowGeometry = function getRoutedArrowGeometry(el, elementsMap = null, { quick } = {}) {
    const map = elementsMap || new Map((win.state?.elements || []).map(e => [e.id, e]));
    const native = nativeGeometry(el, map);
    try {
      const routed = map.get(el.id) === el ? routesFor(map, quick).get(el.id) : null;
      return routed ? { ...native, ...routed } : native;
    } catch (err) {
      console.error('[excaliflow-live] arrow routing failed, using the default path:', err);
      return native;
    }
  };

  // Routed paths are drawn through ExcaliFlow's waypoint branch, whatever the arrow's own style.
  const asWaypoints = (el, geom) => (geom?.routed ? { ...el, curveType: 'elbow' } : el);
  if (nativeShaft) win.drawArrowShaft = (ctx, el, geom, opts) => nativeShaft(ctx, asWaypoints(el, geom), geom, opts);
  if (nativeSvgPath) win.buildArrowSvgPathD = (el, geom, ...rest) => nativeSvgPath(asWaypoints(el, geom), geom, ...rest);

  win.tidyFlowLayout = (opts = {}) => tidy(win, opts);
  return true;
}

/** One layout for the Tidy button, its shortcut and the voice command. */
function tidy(win, opts) {
  const st = win.state;
  const live = st.elements;
  if (live.filter(isBoxElement).length < 2) return false;
  if (st.layoutAnim) return false;
  if (opts.recordHistory !== false) win.pushHistory?.();

  const next = JSON.parse(JSON.stringify(live));
  refitZones(next); // fix zone membership before boxes move
  layoutDiagramTopology(next);
  refitZones(next);
  routeAllArrows(next, { clearPins: true });
  const nextById = new Map(next.map(e => [e.id, e]));

  const finalizeBindings = () => {
    for (const el of st.elements) {
      const target = nextById.get(el.id);
      if (!target) continue;
      for (const field of LAYOUT_FIELDS) if (target[field] !== undefined) el[field] = target[field];
      win.ShapeCache?.invalidate?.(el);
    }
  };

  const feel = win.__canvasFeel;
  if (opts.instant || feel?.reduced() || !win.renderState?.tickFn) {
    finalizeBindings();
    win.fitToScreen?.();
    if (!opts.silent) win.syncUIWithSelection?.({ userEdit: true });
  } else {
    // Drop old bends now so arrows follow the boxes while they glide.
    for (const el of live) {
      const target = el.type === 'arrow' ? nextById.get(el.id) : null;
      if (target) Object.assign(el, { curveOffset: target.curveOffset, startBinding: target.startBinding, endBinding: target.endBinding });
    }
    const targets = new Map(
      live.filter(isBoxElement).map(el => [el.id, { fromX: el.x, fromY: el.y, toX: nextById.get(el.id).x, toY: nextById.get(el.id).y }])
    );
    st.layoutAnim = { startMs: win.performance.now(), durationMs: feel ? 420 : 260, targets, finalizeBindings, finalElements: next };
    feel?.followGlide(st.layoutAnim);
    if (opts.pen) feel?.hold(st.layoutAnim);
    win.markStaticDirty?.(true);
  }
  if (!opts.silent) win.showToast?.('Tidied (⇧⌘L)');
  return true;
}

if (typeof window !== 'undefined') {
  installCanvasRouter(window);
  installCanvasFeel(window);
}
