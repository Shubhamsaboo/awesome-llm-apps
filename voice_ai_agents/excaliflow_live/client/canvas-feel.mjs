// Runs inside the ExcaliFlow iframe. Makes Gemini's work visible: a pen that travels and draws, boxes
// that glide instead of jumping, boxes that glow when named, and a camera that keeps the diagram above
// the voice bar. Nothing here changes the board or waits for anything: edits are final before they show.

import { holdPoint, outlineLength, outlinePoint, penStepAt, planDrawing } from '../src/drawing-plan.mjs';

const BOXES = new Set(['rectangle', 'ellipse', 'diamond', 'sticky', 'text']);
const FIT_PADDING = 38;
const PEN_REST_MS = 700;
const PEN_MEMORY_MS = 8000;
const GLOW = { in: 140, hold: 1300, out: 500 };
const ARROW_LOOKS = ['curveType', 'curveOffset', 'strokeColor', 'strokeStyle', 'strokeWidth'];
const BOX_LOOKS = ['text', 'type', 'strokeColor', 'fillStyle', 'strokeStyle', 'strokeWidth', 'fontFamily', 'fontSize', 'width', 'height'];

const clamp01 = v => Math.min(1, Math.max(0, v));
const easeOut = t => 1 - (1 - t) ** 3;
const easeInOut = t => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2); // ExcaliFlow draws arrows with this one
const isBox = e => Boolean(e && BOXES.has(e.type));

export function installCanvasFeel(win) {
  const st = win.state;
  const nativeFit = win.fitToScreen;
  if (win.__canvasFeel || !st || typeof nativeFit !== 'function') return false;
  const clock = () => win.performance.now();
  const reduced = () => Boolean(win.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
  const canAnimate = () => !reduced() && Boolean(win.renderState?.tickFn);

  /* ------------------------------------------------------------- camera */

  let safeBottom = 58;
  let glideJustEnded = false;

  function boardBounds(elements) {
    const map = new Map(elements.map(e => [e.id, e]));
    const box = { x: Infinity, y: Infinity, r: -Infinity, b: -Infinity };
    const add = (x, y) => {
      box.x = Math.min(box.x, x);
      box.y = Math.min(box.y, y);
      box.r = Math.max(box.r, x);
      box.b = Math.max(box.b, y);
    };
    for (const e of elements) {
      if (e.type === 'arrow') for (const p of win.getArrowGeometry(e, map)?.samples || []) add(p.x, p.y);
      else if (e.type === 'freedraw') for (const p of e.points || [[0, 0]]) add(e.x + p[0], e.y + p[1]);
      else {
        add(e.x, e.type === 'zone' ? e.y - 12 : e.y);
        add(e.x + (e.width || 0), e.y + (e.height || 0));
      }
    }
    return Number.isFinite(box.x) ? box : null;
  }

  function view() {
    const rect = win.document?.getElementById?.('canvasStage')?.getBoundingClientRect?.();
    const width = rect?.width || win.innerWidth || 1280;
    const height = rect?.height || win.innerHeight || 800;
    const sidebar = win.document?.getElementById?.('leftSidebar');
    const open = sidebar?.classList && !sidebar.classList.contains('collapsed') && win.getComputedStyle?.(sidebar)?.display !== 'none';
    // The header wraps to two or three rows on narrow screens.
    const header = win.document?.getElementById?.('topHeaderBar')?.getBoundingClientRect?.().bottom || 0;
    return {
      width,
      height,
      left: open && width > 600 ? 236 : 0, // on a phone the open sidebar lies over the board
      top: Math.max(64, header + 12),
      bottom: Math.max(58, safeBottom)
    };
  }

  const settled = () => st.layoutAnim?.finalElements || st.elements;

  function fitTarget(elements) {
    const b = boardBounds(elements);
    if (!b) return null;
    const v = view();
    const w = Math.max(120, b.r - b.x + FIT_PADDING * 2);
    const h = Math.max(120, b.b - b.y + FIT_PADDING * 2);
    const roomW = Math.max(160, v.width - v.left - (v.width <= 480 ? 16 : 80));
    const roomH = Math.max(120, v.height - v.top - v.bottom);
    const zoom = Math.max(0.12, Math.min(1.35, roomW / w, roomH / h));
    return {
      zoom,
      scrollX: (v.left + (v.width - v.left) / 2) / zoom - (b.x + b.r) / 2,
      scrollY: (v.top + roomH / 2) / zoom - (b.y + b.b) / 2
    };
  }

  function pointCamera(target, animate, durationMs = 280) {
    if (!target) return;
    if (animate && canAnimate()) {
      win.animateCameraTo(target.zoom, target.scrollX, target.scrollY, durationMs);
      return;
    }
    st.cameraAnim = null;
    Object.assign(st, target);
    win.syncZoomReadout?.();
    win.markStaticDirty?.(false);
  }

  win.fitToScreen = (opts = {}) => {
    if (tour) return; // the tour holds the camera until it ends or the user takes over
    // ExcaliFlow snaps the camera when a glide ends. Ours has already moved along with the glide.
    const snap = glideJustEnded && !opts?.animate;
    glideJustEnded = false;
    if (snap) return;
    if (st.elements.length === 0) nativeFit(opts);
    else pointCamera(fitTarget(settled()), Boolean(opts?.animate), opts?.durationMs);
  };

  /** Is part of the board hidden behind the voice bar or outside the window? */
  function isHidden() {
    const b = boardBounds(settled());
    if (!b) return false;
    const v = view();
    const cam = st.cameraAnim ? { zoom: st.cameraAnim.toZoom, scrollX: st.cameraAnim.toScrollX, scrollY: st.cameraAnim.toScrollY } : st;
    const x = wx => (wx + cam.scrollX) * cam.zoom;
    const y = wy => (wy + cam.scrollY) * cam.zoom;
    return x(b.x) < v.left || x(b.r) > v.width || y(b.y) < v.top - 8 || y(b.b) > v.height - v.bottom;
  }

  function showAll(animate = true) {
    if (!tour && !win.__mcpUserCameraMoved && isHidden()) win.fitToScreen({ animate });
  }

  /* ---------------------------------------------------------------- tour */

  let tour = null; // { id, since, before, start, end } while a tour runs or its veil fades out

  /** Close enough to read, but never past the edge of the board, so short boards hardly move. */
  function tourTarget(el) {
    const v = view();
    const b = boardBounds(st.elements);
    const fit = fitTarget(st.elements);
    const roomW = v.width - v.left;
    const roomH = v.height - v.top - v.bottom;
    const zoom = Math.max(fit.zoom, Math.min(1.25, roomW / (el.width * 1.5), roomH / (el.height * 2.5)));
    const axis = (from, to, at, room) => {
      const half = room / zoom / 2;
      const lo = from - FIT_PADDING + half;
      const hi = to + FIT_PADDING - half;
      return lo > hi ? (from + to) / 2 : Math.min(hi, Math.max(lo, at));
    };
    const x = axis(b.x, b.r, el.x + el.width / 2, roomW);
    const y = axis(b.y, b.b, el.y + el.height / 2, roomH);
    return { zoom, scrollX: (v.left + roomW / 2) / zoom - x, scrollY: (v.top + roomH / 2) / zoom - y };
  }

  /** ExcaliFlow's camera starts at full speed. Feeding it a bent clock makes it ease in as well. */
  function softenCamera() {
    const anim = st.cameraAnim;
    if (!anim) return;
    const started = anim.startMs;
    const length = anim.durationMs;
    Object.defineProperty(anim, 'startMs', {
      get() {
        const now = clock();
        if (now - started >= length) return started - length; // frames carry a slightly older time: make sure it ends
        const wanted = easeInOut(clamp01((now - started) / length));
        return now - length * (1 - Math.cbrt(1 - wanted));
      }
    });
  }

  function tourVisit(id, arrowIds = []) {
    const el = st.elements.find(e => e.id === id);
    if (!isBox(el)) return false;
    stopPen();
    if (st.drawInAnim) {
      st.drawInAnim = null; // "draw it and walk me through it": show the whole drawing now
      win.markStaticDirty?.();
    }
    const now = clock();
    tour = { id, since: now, before: tour?.id ?? null, start: tour?.start ?? now };
    fading = null;
    const target = tourTarget(el);
    const far = Math.hypot(target.scrollX - st.scrollX, target.scrollY - st.scrollY) * target.zoom;
    pointCamera(target, true, Math.round(Math.min(1100, 650 + far * 0.6)));
    softenCamera();
    if (canAnimate()) {
      // The pulse and the camera arrive together.
      for (const arrowId of arrowIds) {
        const arrow = st.elements.find(e => e.id === arrowId);
        if (!arrow) continue;
        const color = arrow.strokeColor || '#0070f3';
        for (let k = 0; k < 3; k++) st.activePulses.push({ id: `tour-${arrowId}-${now}-${k}`, arrowId, progress: -k * 0.14, speed: 1.35, color, createdAt: now / 1000 });
      }
    }
    win.markInteractiveDirty?.();
    startLoop();
    return true;
  }

  let fading = null; // the last spotlight, while it goes away

  function tourEnd({ fit = true } = {}) {
    if (!tour) return;
    fading = { ...tour, end: clock() };
    tour = null;
    if (fit) {
      win.fitToScreen({ animate: true, durationMs: 1000 });
      softenCamera();
    }
    win.markInteractiveDirty?.();
    startLoop();
  }

  /** Dims the board and puts the current box, with its arrows, back on top. */
  function drawSpotlight(ctx, map, canvasBg) {
    const light = tour || fading;
    if (!light) return;
    const now = clock();
    const ramp = (since, ms) => (reduced() ? 1 : clamp01((now - since) / ms));
    const strength = light.end !== undefined ? 1 - ramp(light.end, 500) : ramp(light.start, 500);
    if (light.end !== undefined && strength <= 0) {
      fading = null;
      return;
    }
    const v = view();
    ctx.save();
    ctx.globalAlpha = 0.62 * strength;
    ctx.fillStyle = canvasBg;
    ctx.fillRect(-st.scrollX - 2, -st.scrollY - 2, v.width / st.zoom + 4, v.height / st.zoom + 4);
    ctx.restore();
    const arrived = ramp(light.since, 450);
    for (const [id, k] of [[light.before, 1 - arrived], [light.id, arrived]]) {
      const el = map.get(id);
      if (!el || k <= 0) continue;
      ctx.save();
      ctx.globalAlpha = k * strength;
      win.drawStaticElement(ctx, el, { canvasBg, skipAura: true });
      win.drawElementText(ctx, el, { canvasBg });
      ctx.restore();
      drawGlow(ctx, el, canvasBg, k * strength);
    }
  }

  /* ------------------------------------------------------------- gliding */

  /** Moves the camera together with a glide, resizes what changes size, and avoids the snap at the end. */
  function followGlide(anim) {
    const finalById = new Map(anim.finalElements.map(e => [e.id, e]));
    const finalize = anim.finalizeBindings;
    anim.sizes = [];
    for (const el of st.elements) {
      const to = finalById.get(el.id);
      if (!to || el.type === 'arrow' || (to.width === el.width && to.height === el.height)) continue;
      anim.sizes.push({ el, fromW: el.width, fromH: el.height, to });
    }
    anim.finalizeBindings = () => {
      finalize?.();
      for (const s of anim.sizes) Object.assign(s.el, { width: s.to.width, height: s.to.height });
      glideJustEnded = true;
      Promise.resolve().then(() => {
        glideJustEnded = false;
      });
    };
    startLoop();
  }

  /** st.elements already holds the final board; put boxes back where they were seen and let them glide. */
  function glideFrom(seen) {
    const targets = new Map();
    let farthest = 0;
    let held = null;
    const finalElements = JSON.parse(JSON.stringify(st.elements));
    for (const el of st.elements) {
      const was = seen.get(el.id);
      if (!was || el.type === 'arrow' || !Number.isFinite(was.x) || (was.x === el.x && was.y === el.y)) continue;
      targets.set(el.id, { fromX: was.x, fromY: was.y, toX: el.x, toY: el.y });
      const far = Math.hypot(el.x - was.x, el.y - was.y);
      if (isBox(el) && far > farthest) {
        farthest = far;
        held = el.id;
      }
    }
    if (targets.size === 0) return null;
    for (const el of st.elements) {
      const t = targets.get(el.id);
      if (!t) continue;
      const was = seen.get(el.id);
      Object.assign(el, { x: t.fromX, y: t.fromY, ...(el.type === 'zone' ? { width: was.width, height: was.height } : {}) });
    }
    const durationMs = Math.round(Math.min(480, 280 + farthest * 0.35));
    const live = st.elements;
    st.layoutAnim = {
      startMs: clock(),
      durationMs,
      targets,
      finalElements,
      finalizeBindings() {
        const byId = new Map(finalElements.map(e => [e.id, e]));
        for (const el of live) {
          const to = byId.get(el.id);
          if (to && targets.has(el.id)) Object.assign(el, { x: to.x, y: to.y });
        }
        win.ShapeCache?.clear?.();
      }
    };
    followGlide(st.layoutAnim);
    return { held, durationMs };
  }

  /* ----------------------------------------------------------------- pen */

  let pen = null; // { plan, startMs, from }
  let penAt = null; // { x, y, ms } in screen pixels, where it was last seen
  let penEl = null;
  let penBusy = false;
  let loopId = null;

  function setPenBusy(on) {
    if (penBusy === on) return;
    penBusy = on;
    try { api.onPen?.(on); } catch {}
  }

  function penElement() {
    if (!penEl && win.document?.createElement && win.document.body?.appendChild) {
      penEl = win.document.createElement('div');
      penEl.id = 'geminiPen';
      penEl.setAttribute('aria-hidden', 'true');
      penEl.innerHTML =
        '<svg width="30" height="30" viewBox="0 0 30 30"><path class="body" d="M2 28 L6.2 17.4 L20.6 3 A3.4 3.4 0 0 1 25.4 3 L27 4.6 A3.4 3.4 0 0 1 27 9.4 L12.6 23.8 Z"/><path class="tip" d="M2 28 L4.7 21.2 L8.8 25.3 Z"/><path class="band" d="M17.6 6 L24 12.4"/></svg><span>Gemini</span>';
      win.document.body.appendChild(penEl);
    }
    return penEl;
  }

  const toScreen = p => ({ x: (p.x + st.scrollX) * st.zoom, y: (p.y + st.scrollY) * st.zoom });

  /** The spot on the board for one step of the plan, read live so it follows gliding boxes. */
  function spot(step, t) {
    const el = st.elements.find(e => e.id === step.id);
    if (!el) return null;
    if (step.kind === 'hold') return holdPoint(el);
    if (step.kind === 'box') return outlinePoint(el, easeInOut(t));
    const g = win.getArrowGeometry(el);
    if (!g?.samples?.length) return null;
    const at = easeInOut(t) * (g.samples.length - 1);
    const i = Math.min(g.samples.length - 1, Math.floor(at));
    const j = Math.min(g.samples.length - 1, i + 1);
    return { x: g.samples[i].x + (g.samples[j].x - g.samples[i].x) * (at - i), y: g.samples[i].y + (g.samples[j].y - g.samples[i].y) * (at - i) };
  }

  function placePen(now) {
    const el = penElement();
    if (!pen || !el) return;
    const ms = now - pen.startMs;
    const { index, phase, t } = penStepAt(pen.plan, ms);
    const step = pen.plan.pen[index];
    let p = spot(step, phase === 'travel' ? 0 : phase === 'done' ? 1 : t);
    if (!p) return;
    p = toScreen(p);
    let lift = 0;
    if (phase === 'travel') {
      const before = index > 0 ? spot(pen.plan.pen[index - 1], 1) : null;
      const from = before ? toScreen(before) : pen.from;
      const k = easeInOut(t);
      p = { x: from.x + (p.x - from.x) * k, y: from.y + (p.y - from.y) * k };
      lift = Math.sin(Math.PI * t) * Math.min(1, Math.hypot(p.x - from.x, p.y - from.y) / 60);
    }
    penAt = { ...p, ms: now };
    // The nib is at (2, 28) in the drawing.
    el.style.transform = `translate(${(p.x - 2).toFixed(1)}px, ${(p.y - 28 - lift * 7).toFixed(1)}px)`;
    el.classList.toggle('lifted', lift > 0.3);
    el.classList.toggle('dark', Boolean(win.isDarkSurface?.(st.canvasBg)));
    el.classList.add('visible');
  }

  function startPen(plan) {
    const now = clock();
    const v = view();
    const recent = penAt && now - penAt.ms < PEN_MEMORY_MS;
    pen = { plan, startMs: now, from: recent ? { x: penAt.x, y: penAt.y } : { x: v.width / 2, y: v.height - v.bottom / 2 } };
    setPenBusy(true);
    startLoop();
  }

  function stopPen() {
    pen = null;
    penEl?.classList?.remove('visible');
    setPenBusy(false);
  }

  function startLoop() {
    if (loopId === null && typeof win.requestAnimationFrame === 'function') loopId = win.requestAnimationFrame(loop);
  }

  function loop() {
    loopId = null;
    const now = clock();
    const glide = st.layoutAnim;
    if (glide?.sizes?.length) {
      const k = easeOut(clamp01((now - glide.startMs) / glide.durationMs));
      for (const s of glide.sizes) Object.assign(s.el, { width: s.fromW + (s.to.width - s.fromW) * k, height: s.fromH + (s.to.height - s.fromH) * k });
    }
    if (pen) {
      const ms = now - pen.startMs;
      placePen(now);
      if (ms >= pen.plan.penEndMs) setPenBusy(false);
      if (ms >= pen.plan.penEndMs + PEN_REST_MS) stopPen();
    }
    if (pen || glide?.sizes?.length || (fading && canAnimate())) startLoop();
  }

  /* ------------------------------------------------------ drawing boxes in */

  const nativeLayer = win.drawAnimatedDrawInLayer;
  if (typeof nativeLayer === 'function') {
    win.drawAnimatedDrawInLayer = (ctx, map, geoms, nowMs, canvasBg) => {
      const anim = st.drawInAnim;
      if (!anim?.byKind) return nativeLayer(ctx, map, geoms, nowMs, canvasBg);
      const all = anim.entries;
      try {
        anim.entries = anim.byKind.zone;
        nativeLayer(ctx, map, geoms, nowMs, canvasBg);
        for (const [id, entry] of anim.byKind.node) drawBoxIn(ctx, map.get(id), entry, nowMs - anim.startMs, canvasBg);
        anim.entries = anim.byKind.arrow;
        nativeLayer(ctx, map, geoms, nowMs, canvasBg);
      } finally {
        anim.entries = all;
      }
    };
  }

  /** The outline follows the pen; fill, sketch lines and label settle in behind it. */
  function drawBoxIn(ctx, el, entry, elapsed, canvasBg) {
    if (!el || elapsed < entry.delayMs) return;
    const traced = clamp01((elapsed - entry.delayMs) / entry.traceMs);
    const body = easeOut(clamp01((elapsed - entry.delayMs - entry.traceMs * 0.55) / (entry.durationMs - entry.traceMs * 0.55)));
    if (body < 1 && el.type !== 'text') {
      const len = outlineLength(el);
      ctx.save();
      ctx.lineCap = 'round';
      ctx.strokeStyle = win.resolveStrokeColor(el.strokeColor, canvasBg);
      ctx.lineWidth = Number(el.strokeWidth) || 2.2;
      ctx.globalAlpha = 1 - body ** 3;
      ctx.setLineDash([Math.max(0.01, len * easeInOut(traced)), len * 2]);
      ctx.stroke(win.ShapeCache.get(el).fillPath);
      ctx.restore();
    }
    if (body > 0) {
      ctx.save();
      ctx.globalAlpha = body;
      win.drawStaticElement(ctx, el, { canvasBg, skipAura: true });
      win.drawElementText(ctx, el, { canvasBg });
      ctx.restore();
    }
  }

  function startDrawing(plan) {
    if (plan.entries.size === 0) return;
    const byKind = { zone: new Map(), node: new Map(), arrow: new Map() };
    for (const [id, entry] of plan.entries) byKind[entry.kind].set(id, entry);
    st.drawInAnim = { startMs: clock(), entries: plan.entries, endMs: plan.endMs + 60, targetSet: new Set(plan.entries.keys()), byKind };
    win.markStaticDirty?.(false);
  }

  /* ---------------------------------------------------------------- glow */

  const glows = new Map(); // box id -> when it was named

  function drawGlow(ctx, el, canvasBg, strength) {
    const color = win.isDarkSurface?.(canvasBg) ? '#a5a2ff' : '#6965db';
    ctx.save();
    ctx.strokeStyle = color;
    ctx.shadowColor = color;
    ctx.shadowBlur = 26;
    ctx.lineJoin = 'round';
    ctx.globalAlpha = 0.85 * strength;
    ctx.lineWidth = (Number(el.strokeWidth) || 2.2) + 2.5;
    if (el.type === 'text') ctx.strokeRect(el.x - 6, el.y - 4, el.width + 12, el.height + 8);
    else ctx.stroke(win.ShapeCache.get(el).fillPath);
    ctx.restore();
  }

  const nativeAuras = win.drawDynamicNodeAuras;
  const nativeContinuous = win.needsContinuousAnimation;
  if (typeof nativeAuras === 'function') {
    win.drawDynamicNodeAuras = (ctx, map, vb, canvasBg) => {
      drawSpotlight(ctx, map, canvasBg);
      nativeAuras(ctx, map, vb, canvasBg);
      const now = clock();
      for (const [id, since] of glows) {
        const el = map.get(id);
        const age = now - since;
        if (!el || age > GLOW.in + GLOW.hold + GLOW.out) {
          glows.delete(id);
          continue;
        }
        const strength = age < GLOW.in ? age / GLOW.in : 1 - clamp01((age - GLOW.in - GLOW.hold) / GLOW.out);
        drawGlow(ctx, el, canvasBg, strength);
      }
    };
  }
  if (typeof nativeContinuous === 'function') {
    win.needsContinuousAnimation = geoms => nativeContinuous(geoms) || ((glows.size > 0 || tour || fading) && !win.renderState?.isHidden);
  }

  /* ---------------------------------------------------------- blank board */

  // The voice dock supplies its own hint only while visible.
  let voiceEnabled = false;
  const nativeOverlay = win.drawInteractiveOverlay;
  if (typeof nativeOverlay === 'function') {
    win.drawInteractiveOverlay = (...args) => {
      if (!voiceEnabled || st.elements.length > 0 || st.drag) return nativeOverlay(...args);
      st.drag = { mode: 'none' };
      try {
        return nativeOverlay(...args);
      } finally {
        st.drag = null;
      }
    };
  }

  /* ----------------------------------------------------------------- api */

  const arrowLook = e => JSON.stringify([ARROW_LOOKS.map(k => e[k] ?? null), e.avoidIds || [], e.startBinding?.pin, e.endBinding?.pin, e.startBinding?.elementId, e.endBinding?.elementId]);
  const boxLook = e => JSON.stringify(BOX_LOOKS.map(k => e[k] ?? null));

  const api = {
    onPen: null,
    reduced,
    followGlide(anim) {
      pointCamera(fitTarget(anim.finalElements), true, anim.durationMs);
      followGlide(anim);
    },
    /** Shows an edit. `seen` maps ids to elements as they were on screen; st.elements is already final. */
    show(seen, { addedIds = [], fit = false, animate = true, pen: usePen = true } = {}) {
      st.drawInAnim = null;
      glideJustEnded = false;
      stopPen();
      if (fit) win.fitToScreen({ animate });
      else showAll(animate);
      if (!animate || !canAnimate()) return;

      const drawn = new Set(addedIds);
      const traced = [];
      const moving = new Set();
      for (const e of st.elements) {
        const was = seen.get(e.id);
        if (was && isBox(e) && (was.x !== e.x || was.y !== e.y)) moving.add(e.id);
      }
      for (const e of st.elements) {
        const was = seen.get(e.id);
        if (!was || drawn.has(e.id)) continue;
        if (isBox(e) && boxLook(was) !== boxLook(e)) traced.push(e.id);
        if (e.type !== 'arrow' || arrowLook(was) === arrowLook(e)) continue;
        // Arrows on a moving box simply follow it.
        if (!moving.has(e.startBinding?.elementId) && !moving.has(e.endBinding?.elementId)) drawn.add(e.id);
      }
      const glide = glideFrom(seen);
      if (!usePen) return;
      const depths = win.computeGraphDepths?.(st.elements)?.nodeDepths;
      const plan = planDrawing(settled(), {
        drawn: [...drawn], traced, held: glide?.held || null, glideMs: glide?.durationMs || 0,
        depthOf: id => depths?.get(id) || 0
      });
      if (!plan) return;
      startDrawing(plan);
      if (plan.pen.length > 0) startPen(plan);
    },
    /** The pen points at the board while a voice Tidy runs. */
    hold(anim) {
      if (!canAnimate() || !anim) return;
      const far = [...anim.targets].map(([id, t]) => ({ id, d: Math.hypot(t.toX - t.fromX, t.toY - t.fromY) })).sort((a, b) => b.d - a.d)[0];
      if (far?.d > 1) startPen(planDrawing(st.elements, { held: far.id, glideMs: anim.durationMs }));
    },
    glow(ids) {
      const now = clock();
      for (const id of ids) if (isBox(st.elements.find(e => e.id === id))) glows.set(id, now);
      if (glows.size > 0) win.markInteractiveDirty?.();
    },
    setVoiceEnabled(enabled) {
      if (enabled === voiceEnabled) return;
      voiceEnabled = enabled;
      if (!enabled) {
        stopPen();
        glows.clear();
        safeBottom = 0;
      }
      win.markInteractiveDirty?.();
    },
    setSafeBottom(px) {
      const next = Math.max(0, Math.round(Number(px) || 0));
      if (next === safeBottom) return;
      safeBottom = next;
      showAll();
    },
    showAll,
    stopPen,
    get touring() { return Boolean(tour); },
    tourVisit,
    tourEnd
  };
  win.__canvasFeel = api;
  return true;
}
