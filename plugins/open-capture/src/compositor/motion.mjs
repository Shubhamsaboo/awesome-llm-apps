/**
 * Pure-JS 2D motion evaluator for Open Capture:
 * - Critically-damped smooth camera interpolation with crop clamping
 * - Curved synthetic cursor path, velocity tilt, click press bounce, and click/double-click ripples
 * - Platform-aware keyboard shortcut & safe typing input badges
 */

const POINTER_TYPES = new Set(['move', 'click', 'double_click', 'drag', 'scroll']);
const CURSOR_CACHE = new WeakMap();
const BADGE_CACHE = new WeakMap();

function clamp(v, min, max) {
  return v < min ? min : v > max ? max : v;
}

function smoothstep(u) {
  const t = clamp(u, 0, 1);
  return t * t * (3 - 2 * t);
}

/**
 * Advance a 1D critically-damped spring toward a constant target over `dt` ms.
 * Closed-form analytical solution — deterministic, seek-safe, zero overshoot.
 */
function advanceCriticallyDamped(pos, vel, target, dt, omega) {
  if (dt <= 0) return { pos, vel };
  const x0 = pos - target;
  const e = Math.exp(-omega * dt);
  const c = vel + omega * x0;
  return {
    pos: target + (x0 + c * dt) * e,
    vel: (vel - omega * c * dt) * e,
  };
}

/**
 * Evaluate the camera viewport rectangle at `storyMs`.
 *
 * @param {Array<{ at_ms: number, center: { x: number, y: number }, zoom: number }>} cameraKeyframes
 * @param {number} storyMs
 * @param {{ camera_response_ms?: number, reduced_motion?: boolean }} [style]
 * @param {{ x: number, y: number, width: number, height: number } | null} [cropRect]
 * @param {{ width: number, height: number }} fullDims
 * @returns {{ left: number, top: number, width: number, height: number, zoom: number, center: { x: number, y: number } }}
 */
export function evaluateCamera(cameraKeyframes, storyMs, style = {}, cropRect = null, fullDims = { width: 1, height: 1 }) {
  const base = cropRect
    ? {
        x: cropRect.x,
        y: cropRect.y,
        width: cropRect.width,
        height: cropRect.height,
      }
    : {
        x: 0,
        y: 0,
        width: fullDims.width,
        height: fullDims.height,
      };

  const baseCenter = {
    x: base.x + base.width / 2,
    y: base.y + base.height / 2,
  };

  const reducedMotion = Boolean(style?.reduced_motion);
  if (reducedMotion || !Array.isArray(cameraKeyframes) || cameraKeyframes.length === 0) {
    return {
      left: base.x,
      top: base.y,
      width: base.width,
      height: base.height,
      zoom: 1,
      center: baseCenter,
    };
  }

  const keyframes = [...cameraKeyframes].sort((a, b) => a.at_ms - b.at_ms);
  const responseMs =
    typeof style?.camera_response_ms === 'number' && style.camera_response_ms > 0
      ? style.camera_response_ms
      : 520;
  // omega = 4 / responseMs settles to ~91% at responseMs and ~99% at 1.65*responseMs with zero overshoot
  const omega = 4.0 / responseMs;

  let sx = keyframes[0].center.x;
  let sy = keyframes[0].center.y;
  let sz = clamp(keyframes[0].zoom, 1, 1000);
  let vx = 0;
  let vy = 0;
  let vz = 0;

  let targetX = sx;
  let targetY = sy;
  let targetZ = sz;
  let lastT = keyframes[0].at_ms;

  if (storyMs > lastT) {
    for (let i = 1; i < keyframes.length; i++) {
      const kf = keyframes[i];
      if (storyMs <= kf.at_ms) break;
      const dt = kf.at_ms - lastT;
      if (dt > 0) {
        const nx = advanceCriticallyDamped(sx, vx, targetX, dt, omega);
        const ny = advanceCriticallyDamped(sy, vy, targetY, dt, omega);
        const nz = advanceCriticallyDamped(sz, vz, targetZ, dt, omega);
        sx = nx.pos;
        vx = nx.vel;
        sy = ny.pos;
        vy = ny.vel;
        sz = nz.pos;
        vz = nz.vel;
      }
      targetX = kf.center.x;
      targetY = kf.center.y;
      targetZ = clamp(kf.zoom, 1, 1000);
      lastT = kf.at_ms;
    }

    const remDt = storyMs - lastT;
    if (remDt > 0) {
      sx = advanceCriticallyDamped(sx, vx, targetX, remDt, omega).pos;
      sy = advanceCriticallyDamped(sy, vy, targetY, remDt, omega).pos;
      sz = advanceCriticallyDamped(sz, vz, targetZ, remDt, omega).pos;
    }
  }

  const zoom = clamp(sz, 1, 1000);
  const viewW = base.width / zoom;
  const viewH = base.height / zoom;
  const left = clamp(sx - viewW / 2, base.x, base.x + base.width - viewW);
  const top = clamp(sy - viewH / 2, base.y, base.y + base.height - viewH);

  return {
    left,
    top,
    width: viewW,
    height: viewH,
    zoom,
    center: {
      x: left + viewW / 2,
      y: top + viewH / 2,
    },
  };
}

/**
 * Normalize mapped event records (accepting both flat and nested `{ event, story_ms }` shapes).
 */
function normalizeEventItem(item) {
  if (!item || typeof item !== 'object') return null;
  if (item.omitted === true || item.included === false) return null;
  const ev = item.event && typeof item.event === 'object' ? item.event : item;
  const storyMs =
    typeof item.story_ms === 'number'
      ? item.story_ms
      : typeof item.storyMs === 'number'
        ? item.storyMs
        : typeof ev.story_ms === 'number'
          ? ev.story_ms
          : null;
  if (storyMs === null || !Number.isFinite(storyMs)) return null;
  return {
    ...ev,
    ...(typeof item.speed === 'number' ? { speed: item.speed } : {}),
    ...(typeof item.duration_ms === 'number' ? { duration_ms: item.duration_ms } : {}),
    ...(typeof item.end_story_ms === 'number' ? { end_story_ms: item.end_story_ms } : {}),
    story_ms: storyMs,
  };
}

/**
 * Evaluate Catmull-Rom spline position at parameter `t` in [0, 1] between p1 and p2.
 */
function catmullRomPoint(p0, p1, p2, p3, t) {
  const t2 = t * t;
  const t3 = t2 * t;
  const x =
    0.5 *
    (2 * p1.x +
      (-p0.x + p2.x) * t +
      (2 * p0.x - 5 * p1.x + 4 * p2.x - p3.x) * t2 +
      (-p0.x + 3 * p1.x - 3 * p2.x + p3.x) * t3);
  const y =
    0.5 *
    (2 * p1.y +
      (-p0.y + p2.y) * t +
      (2 * p0.y - 5 * p1.y + 4 * p2.y - p3.y) * t2 +
      (-p0.y + 3 * p1.y - 3 * p2.y + p3.y) * t3);
  return { x, y };
}

function buildPointerWaypoints(pointerEvents) {
  const waypoints = [];
  const drags = [];

  for (let i = 0; i < pointerEvents.length; i++) {
    const ev = pointerEvents[i];
    if (ev.type === 'drag' && ev.from && ev.to) {
      const hasNext = i + 1 < pointerEvents.length;
      const nextT = hasNext ? pointerEvents[i + 1].story_ms : ev.story_ms + 450;
      const speed =
        typeof ev.speed === 'number' && Number.isFinite(ev.speed) && ev.speed > 0 ? ev.speed : 1;
      const explicitDur =
        typeof ev.end_story_ms === 'number' &&
        Number.isFinite(ev.end_story_ms) &&
        ev.end_story_ms > ev.story_ms
          ? ev.end_story_ms - ev.story_ms
          : typeof ev.duration_ms === 'number' &&
              Number.isFinite(ev.duration_ms) &&
              ev.duration_ms > 0
            ? ev.duration_ms / speed
            : null;
      const defaultDur = 337.5;
      const gap = Math.max(0, nextT - ev.story_ms);
      const dragDur =
        explicitDur !== null
          ? explicitDur
          : hasNext
            ? Math.min(400, Math.max(1, gap * 0.85))
            : Math.min(400, Math.max(80, defaultDur));
      const endT = hasNext ? Math.min(nextT, ev.story_ms + dragDur) : ev.story_ms + dragDur;
      waypoints.push({ t: ev.story_ms, x: ev.from.x, y: ev.from.y, type: 'drag_start' });
      waypoints.push({ t: endT, x: ev.to.x, y: ev.to.y, type: 'drag_end' });
      drags.push({ start: ev.story_ms, end: endT, from: ev.from, to: ev.to });
    } else if (ev.position) {
      waypoints.push({
        t: ev.story_ms,
        x: ev.position.x,
        y: ev.position.y,
        type: ev.type,
      });
    }
  }

  waypoints.sort((a, b) => a.t - b.t);
  return { waypoints, drags };
}

function sampleCursorPosition(waypoints, storyMs, reducedMotion) {
  const n = waypoints.length;
  if (n === 0) return { x: 0, y: 0 };
  if (n === 1 || storyMs <= waypoints[0].t) {
    return { x: waypoints[0].x, y: waypoints[0].y };
  }
  if (storyMs >= waypoints[n - 1].t) {
    return { x: waypoints[n - 1].x, y: waypoints[n - 1].y };
  }

  // Locate segment [idx, idx + 1]
  let idx = 0;
  for (let i = 0; i < n - 1; i++) {
    if (storyMs >= waypoints[i].t && storyMs <= waypoints[i + 1].t) {
      idx = i;
      break;
    }
  }

  const p1 = waypoints[idx];
  const p2 = waypoints[idx + 1];
  const span = p2.t - p1.t;
  if (span <= 1e-6) return { x: p2.x, y: p2.y };

  const dx = p2.x - p1.x;
  const dy = p2.y - p1.y;
  const dist = Math.hypot(dx, dy);
  if (dist <= 1e-6) {
    return { x: p2.x, y: p2.y };
  }

  const u = clamp((storyMs - p1.t) / span, 0, 1);
  const s = smoothstep(u);

  if (reducedMotion || p1.type === 'drag_start') {
    return {
      x: p1.x + dx * s,
      y: p1.y + dy * s,
    };
  }

  const p0 = p1.type === 'drag_end' ? p1 : waypoints[Math.max(0, idx - 1)];
  const p3 = p2.type === 'drag_start' ? p2 : waypoints[Math.min(n - 1, idx + 2)];
  const pt = catmullRomPoint(p0, p1, p2, p3, s);

  // Add subtle organic perpendicular bow on long deliberate travels
  if (dist > 24 && p1.type !== 'drag_start') {
    const nx = -dy / dist;
    const ny = dx / dist;
    // Deterministic gentle arc direction based on horizontal travel
    const dir = dx >= 0 ? -1 : 1;
    const bow = Math.min(22, dist * 0.055) * Math.sin(Math.PI * s) * dir;
    pt.x += nx * bow;
    pt.y += ny * bow;
  }

  return pt;
}

function clickPressScale(dtMs) {
  // Press down to 0.84 at 45ms, slight rebound to 1.05 at 140ms, settle to 1.0 at 260ms
  if (dtMs < 0 || dtMs > 260) return 1.0;
  if (dtMs < 45) {
    return 1.0 - 0.16 * smoothstep(dtMs / 45);
  }
  if (dtMs < 140) {
    return 0.84 + 0.21 * smoothstep((dtMs - 45) / 95);
  }
  return 1.05 - 0.05 * smoothstep((dtMs - 140) / 120);
}

/**
 * Evaluate synthetic animated cursor state at `storyMs`.
 * Returns `null` if no pointer events exist in `mappedEvents`.
 *
 * @param {Array<object>} mappedEvents
 * @param {number} storyMs
 * @param {{ cursor_size?: number, reduced_motion?: boolean }} [style]
 * @returns {null | { visible: boolean, x: number, y: number, scale: number, pressScale: number, rotation: number, velocity: { x: number, y: number }, pressed: boolean, rippleProgress: number, ripples: Array<{ x: number, y: number, progress: number, alpha: number, button: string }> }}
 */
function getCursorIndex(mappedEvents) {
  let cached = CURSOR_CACHE.get(mappedEvents);
  if (cached) return cached;

  const pointerEvents = [];
  for (const item of mappedEvents) {
    const ev = normalizeEventItem(item);
    if (ev && POINTER_TYPES.has(ev.type)) {
      pointerEvents.push(ev);
    }
  }
  pointerEvents.sort((a, b) => a.story_ms - b.story_ms);
  const { waypoints, drags } =
    pointerEvents.length > 0 ? buildPointerWaypoints(pointerEvents) : { waypoints: [], drags: [] };

  cached = { pointerEvents, waypoints, drags };
  CURSOR_CACHE.set(mappedEvents, cached);
  return cached;
}

export function evaluateCursor(mappedEvents, storyMs, style = {}) {
  if (!Array.isArray(mappedEvents) || mappedEvents.length === 0) return null;

  const { pointerEvents, waypoints, drags } = getCursorIndex(mappedEvents);
  if (pointerEvents.length === 0 || waypoints.length === 0) return null;

  const reducedMotion = Boolean(style?.reduced_motion);
  const baseSize =
    typeof style?.cursor_size === 'number' && style.cursor_size > 0 ? style.cursor_size : 1.0;

  const pos = sampleCursorPosition(waypoints, storyMs, reducedMotion);

  // Velocity via central difference (±12ms)
  const eps = 12;
  const pPrev = sampleCursorPosition(waypoints, storyMs - eps, reducedMotion);
  const pNext = sampleCursorPosition(waypoints, storyMs + eps, reducedMotion);
  const vx = ((pNext.x - pPrev.x) / (2 * eps)) * 1000; // px/sec
  const vy = ((pNext.y - pPrev.y) / (2 * eps)) * 1000;

  // Subtle horizontal velocity tilt (clamped to ±0.22 rad), disabled under reduced_motion
  const rotation = reducedMotion ? 0 : clamp((vx / 1400) * 0.18, -0.22, 0.22);

  // Active drag state
  let pressed = false;
  let pressScale = 1.0;
  for (const d of drags) {
    if (storyMs >= d.start && storyMs <= d.end) {
      pressed = true;
      if (!reducedMotion) pressScale = 0.9;
      break;
    }
  }

  // Click / double-click bounce & expanding ripples
  const RIPPLE_DURATION_MS = 480;
  const DOUBLE_CLICK_GAP_MS = 130;
  const ripples = [];

  for (const ev of pointerEvents) {
    if (ev.type === 'click' || ev.type === 'double_click') {
      const dt1 = storyMs - ev.story_ms;
      const btn = ev.button ?? 'left';
      if (dt1 >= 0 && dt1 < 120) pressed = true;
      if (!reducedMotion && dt1 >= 0 && dt1 <= 260) {
        const s1 = clickPressScale(dt1);
        if (Math.abs(s1 - 1) > Math.abs(pressScale - 1)) pressScale = s1;
      }
      if (dt1 >= 0 && dt1 < RIPPLE_DURATION_MS) {
        const progress = dt1 / RIPPLE_DURATION_MS;
        const alpha = (1 - progress) * (1 - progress);
        ripples.push({
          x: ev.position.x,
          y: ev.position.y,
          progress,
          alpha,
          button: btn,
        });
      }

      if (ev.type === 'double_click') {
        const dt2 = storyMs - (ev.story_ms + DOUBLE_CLICK_GAP_MS);
        if (dt2 >= 0 && dt2 < 120) pressed = true;
        if (!reducedMotion && dt2 >= 0 && dt2 <= 260) {
          const s2 = clickPressScale(dt2);
          if (Math.abs(s2 - 1) > Math.abs(pressScale - 1)) pressScale = s2;
        }
        if (dt2 >= 0 && dt2 < RIPPLE_DURATION_MS) {
          const progress = dt2 / RIPPLE_DURATION_MS;
          const alpha = (1 - progress) * (1 - progress);
          ripples.push({
            x: ev.position.x,
            y: ev.position.y,
            progress,
            alpha,
            button: btn,
          });
        }
      }
    }
  }

  const rippleProgress = ripples.length > 0 ? ripples[ripples.length - 1].progress : 0;

  return {
    visible: true,
    x: pos.x,
    y: pos.y,
    scale: baseSize * pressScale,
    pressScale,
    rotation,
    velocity: { x: vx, y: vy },
    pressed,
    rippleProgress,
    ripples,
  };
}

const MACOS_MODIFIER_MAP = {
  CTRL: '⌃',
  CONTROL: '⌃',
  ALT: '⌥',
  OPT: '⌥',
  OPTION: '⌥',
  SHIFT: '⇧',
  CMD: '⌘',
  COMMAND: '⌘',
  META: '⌘',
  SUPER: '⌘',
};

const NON_MAC_MODIFIER_MAP = {
  CTRL: 'Ctrl',
  CONTROL: 'Ctrl',
  ALT: 'Alt',
  OPT: 'Alt',
  OPTION: 'Alt',
  SHIFT: 'Shift',
  CMD: 'Super',
  COMMAND: 'Super',
  META: 'Super',
  SUPER: 'Super',
};

const SPECIAL_KEY_MAC = {
  ENTER: '⏎',
  RETURN: '⏎',
  BACKSPACE: '⌫',
  DELETE: '⌫',
  TAB: '⇥',
  ARROWUP: '↑',
  UP: '↑',
  ARROWDOWN: '↓',
  DOWN: '↓',
  ARROWLEFT: '←',
  LEFT: '←',
  ARROWRIGHT: '→',
  RIGHT: '→',
  ESCAPE: 'Esc',
  ESC: 'Esc',
  SPACE: 'Space',
};

const SPECIAL_KEY_OTHER = {
  ENTER: 'Enter',
  RETURN: 'Enter',
  BACKSPACE: 'Backspace',
  DELETE: 'Del',
  TAB: 'Tab',
  ARROWUP: '↑',
  UP: '↑',
  ARROWDOWN: '↓',
  DOWN: '↓',
  ARROWLEFT: '←',
  LEFT: '←',
  ARROWRIGHT: '→',
  RIGHT: '→',
  ESCAPE: 'Esc',
  ESC: 'Esc',
  SPACE: 'Space',
};

function formatShortcut(ev, platform) {
  const isMac = platform === 'macos';
  const modMap = isMac ? MACOS_MODIFIER_MAP : NON_MAC_MODIFIER_MAP;
  const keyMap = isMac ? SPECIAL_KEY_MAC : SPECIAL_KEY_OTHER;

  const mods = Array.isArray(ev.modifiers) ? ev.modifiers : [];
  const tokens = [];
  for (const m of mods) {
    const up = String(m).trim().toUpperCase();
    tokens.push(modMap[up] ?? String(m));
  }

  const rawKey = String(ev.key ?? '').trim();
  const upKey = rawKey.toUpperCase();
  const mappedKey = keyMap[upKey] ?? (rawKey.length === 1 ? rawKey.toUpperCase() : rawKey);
  if (mappedKey) tokens.push(mappedKey);

  const label = isMac ? tokens.join(' ') : tokens.join(' + ');
  return { tokens, label };
}

function formatTyping(ev) {
  const display = ev.display ?? { mode: 'protected' };
  if (display.mode === 'protected') {
    return { label: 'Protected input', isProtected: true };
  }
  if (display.mode === 'count') {
    const n = display.characters ?? 0;
    return { label: `Typed ${n} chars`, isProtected: false };
  }
  if (display.mode === 'text') {
    return { label: String(display.text ?? ''), isProtected: false };
  }
  return { label: 'Protected input', isProtected: true };
}

/**
 * Evaluate active keyboard shortcut and typing badges at `storyMs`.
 *
 * @param {Array<object>} mappedEvents
 * @param {number} storyMs
 * @param {'macos' | 'windows' | 'linux' | null} [platform='macos']
 * @returns {Array<{ type: 'shortcut' | 'typing', label: string, tokens: string[], opacity: number, progress: number, story_ms: number, isProtected: boolean }>}
 */
function getBadgeEvents(mappedEvents) {
  let cached = BADGE_CACHE.get(mappedEvents);
  if (cached) return cached;

  const badgeEvents = [];
  for (const item of mappedEvents) {
    const ev = normalizeEventItem(item);
    if (ev && (ev.type === 'shortcut' || ev.type === 'typing')) {
      badgeEvents.push(ev);
    }
  }
  badgeEvents.sort((a, b) => a.story_ms - b.story_ms);
  BADGE_CACHE.set(mappedEvents, badgeEvents);
  return badgeEvents;
}

export function evaluateInputBadges(mappedEvents, storyMs, platform = 'macos') {
  if (!Array.isArray(mappedEvents) || mappedEvents.length === 0) return [];

  const badgeEvents = getBadgeEvents(mappedEvents);
  if (badgeEvents.length === 0) return [];

  const BADGE_DURATION_MS = 1400;
  const FADE_IN_MS = 140;
  const FADE_OUT_MS = 300;
  const effPlatform = platform || 'macos';
  const active = [];

  for (const ev of badgeEvents) {
    const dt = storyMs - ev.story_ms;
    if (dt < 0 || dt >= BADGE_DURATION_MS) continue;

    let opacity = 1;
    if (dt < FADE_IN_MS) {
      opacity = smoothstep(dt / FADE_IN_MS);
    } else if (dt > BADGE_DURATION_MS - FADE_OUT_MS) {
      opacity = smoothstep((BADGE_DURATION_MS - dt) / FADE_OUT_MS);
    }

    if (ev.type === 'shortcut') {
      const { tokens, label } = formatShortcut(ev, effPlatform);
      active.push({
        type: 'shortcut',
        label,
        tokens,
        opacity,
        progress: dt / BADGE_DURATION_MS,
        story_ms: ev.story_ms,
        isProtected: false,
      });
    } else {
      const { label, isProtected } = formatTyping(ev);
      active.push({
        type: 'typing',
        label,
        tokens: [label],
        opacity,
        progress: dt / BADGE_DURATION_MS,
        story_ms: ev.story_ms,
        isProtected,
      });
    }
  }

  return active;
}
