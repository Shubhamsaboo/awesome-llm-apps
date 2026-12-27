// Complete bridge injected into /canvas.html (ExcaliFlow iframe).
// Exposes window.__excaliflowLive for undo-safe diagram edits, full studio voice control
// (flow speed/mode/on-off, theme, grid, zoom, undo/redo, clear, export),
// animation-aware <44 KB JPEG capture, and clean MutationObserver/onChange/onTabSwitch syncing.

(function initExcaliFlowLiveBridge() {
  if (typeof window === 'undefined' || typeof document === 'undefined') return;

  const BOX_TYPES = new Set(['rectangle', 'ellipse', 'diamond', 'sticky', 'text']);
  const FLOW_SPEED_PRESETS = [0.6, 1, 1.8];
  const SLOWER_WORDS = new Set(['slower', 'decrease', 'down', 'reduce']);
  const FASTER_WORDS = new Set(['faster', 'increase', 'up', 'speed up']);
  const FLOW_MODE_ALLOWLIST = new Set(['comets', 'pulses', 'neon', 'dashed']);
  const ROUGHNESS_PRESETS = {
    clean: '0',
    architectural: '0',
    crisp: '0',
    sketch: '0.85',
    artist: '0.85',
    normal: '0.85',
    rough: '1.75',
    cartoon: '1.75',
    sloppy: '1.75'
  };

  let jpegCanvas = null;

  function isBox(el) {
    return Boolean(el && BOX_TYPES.has(el.type));
  }

  function isReady() {
    const st = window.state;
    const sc = document.getElementById('staticCanvas');
    if (!st || !sc) return false;
    // Wait until ExcaliFlow's deferred initStudioDOM finishes wiring renderState.tickFn
    if (window.renderState && !window.renderState.tickFn) return false;
    return true;
  }

  function isAnimating() {
    const st = window.state;
    if (!st) return false;
    return Boolean(st.drawInAnim || st.cameraAnim || st.layoutAnim);
  }

  function isDarkTheme() {
    if (document.body.classList.contains('dark-canvas')) return true;
    if (typeof window.isDarkSurface === 'function') {
      return Boolean(window.isDarkSurface(window.state?.canvasBg));
    }
    return window.state?.canvasBg === '#000000';
  }

  function cloneElements(els) {
    return JSON.parse(JSON.stringify(Array.isArray(els) ? els : []));
  }

  function pushUndoSnapshot() {
    const st = window.state;
    if (!st || !st.history) return;
    const snap = JSON.stringify(st.elements || []);
    const stack = st.history.undoStack || (st.history.undoStack = []);
    if (stack.length > 0 && stack[stack.length - 1] === snap) return;
    stack.push(snap);
    if (stack.length > 60) stack.shift();
    st.history.redoStack = [];
  }

  function getRootNodeIds() {
    const els = window.state?.elements || [];
    const nodes = els.filter(isBox);
    if (nodes.length === 0) return [];
    const incoming = new Set();
    for (const el of els) {
      if (el?.type === 'arrow' && el.endBinding?.elementId) {
        incoming.add(el.endBinding.elementId);
      }
    }
    const roots = nodes.filter(n => !incoming.has(n.id)).map(n => n.id);
    return roots.length > 0 ? roots : nodes.slice(0, 3).map(n => n.id);
  }

  function postToParent(payload) {
    try {
      window.parent?.postMessage(
        { source: 'excaliflow-live-canvas', ...payload },
        window.location.origin
      );
    } catch {}
  }

  let hooked = false;
  let lastReportedDark = null;
  let lastElementsSnap = '';

  function snapshotElementsString() {
    try {
      return JSON.stringify(window.state?.elements || []);
    } catch {
      return '';
    }
  }

  function reportThemeIfChanged() {
    const dark = isDarkTheme();
    if (dark !== lastReportedDark) {
      lastReportedDark = dark;
      postToParent({ type: 'THEME_CHANGED', isDark: dark });
    }
  }

  function syncCurveRowWithDefaults() {
    const st = window.state;
    if (!st) return;
    const sel = st.selectedIds || new Set();
    const hasSelectedArrow = (st.elements || []).some(e => e && e.type === 'arrow' && sel.has(e.id));
    if (hasSelectedArrow) return;
    const curve = st.defaults?.curveType || 'curved';
    document.querySelectorAll('#curveTypeRow [data-curve-type]').forEach(b => {
      b.classList.toggle('active', b.getAttribute('data-curve-type') === curve);
    });
  }

  const POINTER_DWELL_MS = 400;
  const POINTER_MEMORY_MS = 15000;
  let pointed = { id: null, at: 0 };
  let pointerTimer = null;
  let lastFocus = '';

  /** Boxes and arrows as they are on screen right now, even halfway through a glide. */
  function visibleById() {
    return new Map((window.state?.elements || []).map(e => [e.id, { ...e }]));
  }

  function getPointerId() {
    if (!pointed.id || Date.now() - pointed.at > POINTER_MEMORY_MS) return null;
    const el = (window.state?.elements || []).find(e => e.id === pointed.id);
    return el && el.type !== 'zone' ? el.id : null;
  }

  /** Reduced motion: arrows start still. The flow button and voice can still switch them on. */
  function calmFlow() {
    if (!window.__canvasFeel?.reduced() || !window.state?.flowEnabled) return;
    window.state.flowEnabled = false;
    window.updateHeaderButtons?.();
    window.markInteractiveDirty?.();
  }

  function reportFocus() {
    const focus = `${[...(window.state?.selectedIds || [])].join()}|${getPointerId()}`;
    if (focus === lastFocus) return;
    lastFocus = focus;
    postToParent({ type: 'FOCUS_CHANGED' });
  }

  function installHooks() {
    if (hooked || !isReady()) return;
    hooked = true;
    lastElementsSnap = snapshotElementsString();

    const prevOnChange = window.__excaliflowOnChange;
    window.__excaliflowOnChange = (ws, meta) => {
      if (typeof prevOnChange === 'function') {
        try { prevOnChange(ws, meta); } catch {}
      }
      const nextSnap = snapshotElementsString();
      if (meta?.userEdit || nextSnap !== lastElementsSnap) {
        lastElementsSnap = nextSnap;
        postToParent({
          type: 'CANVAS_CHANGED',
          elementCount: window.state?.elements?.length || 0
        });
      }
      reportThemeIfChanged();
      reportFocus();
    };

    // What the user points at. It is kept when the pointer leaves for the voice bar, so "this" still works.
    document.addEventListener('pointermove', () => {
      const id = window.state?.hoveredId || null;
      if (!id || id === pointed.id) {
        if (id) pointed.at = Date.now();
        return;
      }
      pointed = { id, at: Date.now() };
      clearTimeout(pointerTimer);
      pointerTimer = setTimeout(reportFocus, POINTER_DWELL_MS);
    });

    // Never fight the user's hand over a box that is still gliding.
    document.addEventListener('pointerdown', finishLayoutAnim, true);
    // The same goes for a tour: touching the board takes over.
    for (const type of ['pointerdown', 'wheel']) {
      document.addEventListener(type, () => {
        if (!window.__canvasFeel?.touring) return;
        window.__canvasFeel.tourEnd({ fit: false });
        postToParent({ type: 'TOUCHED' });
      }, { capture: true, passive: true });
    }

    const button = document.createElement('button');
    button.id = 'voiceToggle';
    button.type = 'button';
    button.className = 'ui-btn';
    button.setAttribute('role', 'switch');
    button.setAttribute('aria-label', 'Voice');
    button.setAttribute('aria-checked', 'false');
    button.textContent = 'Voice: OFF';
    button.title = 'Show or hide voice controls';
    button.addEventListener('click', () => postToParent({ type: 'TOGGLE_VOICE' }));
    document.getElementById('masterFlowPill').after(button);

    calmFlow();
    if (window.__canvasFeel) window.__canvasFeel.onPen = busy => postToParent({ type: 'PEN', busy });

    const prevOnTabSwitch = window.__excaliflowOnTabSwitch;
    window.__excaliflowOnTabSwitch = tab => {
      if (typeof prevOnTabSwitch === 'function') {
        try { prevOnTabSwitch(tab); } catch {}
      }
      lastElementsSnap = snapshotElementsString();
      postToParent({
        type: 'CANVAS_CHANGED',
        elementCount: window.state?.elements?.length || 0
      });
      reportThemeIfChanged();
    };

    const observer = new MutationObserver(() => {
      reportThemeIfChanged();
    });
    observer.observe(document.body, {
      attributes: true,
      attributeFilter: ['class', 'data-surface']
    });

    const gridBtn = document.getElementById('gridToggleBtn');
    if (gridBtn) {
      gridBtn.addEventListener('click', () => {
        postToParent({ type: 'STUDIO_CHANGED' });
      });
    }

    reportThemeIfChanged();
  }

  function waitForReady() {
    if (isReady()) {
      installHooks();
      postToParent({
        type: 'CANVAS_READY',
        isDark: isDarkTheme(),
        elementCount: window.state?.elements?.length || 0
      });
      return;
    }
    setTimeout(waitForReady, 60);
  }

  function getStudioState() {
    const st = window.state;
    if (!st) return null;
    const boxes = (st.elements || []).filter(isBox).length;
    return {
      flow_enabled: st.flowEnabled !== false,
      flow_speed: Number(st.flowSpeed) || 1,
      flow_mode: st.flowMode || 'comets',
      theme: isDarkTheme() ? 'dark' : 'light',
      show_grid: st.showGrid !== false,
      roughness: Number(st.defaults?.roughness ?? 0.85),
      arrow_curve: st.defaults?.curveType || 'curved',
      zoom_pct: Math.round((Number(st.zoom) || 1) * 100),
      selected_count: st.selectedIds?.size || 0,
      box_count: boxes
    };
  }

  function syncFlowBadgeAndButtons() {
    const st = window.state;
    if (!st) return;
    const speed = Number(st.flowSpeed) || 1;
    const mode = st.flowMode || 'comets';
    const badge = document.getElementById('flowBadgeText');
    if (badge) {
      badge.textContent = `${mode.toUpperCase()} · ${speed}X`;
    }
    document.querySelectorAll('#flowSpeedRow [data-flow-speed]').forEach(btn => {
      btn.classList.toggle('active', Math.abs(Number(btn.getAttribute('data-flow-speed')) - speed) < 0.01);
    });
    document.querySelectorAll('#flowModeGrid [data-flow-mode]').forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-flow-mode') === mode);
    });
  }

  /**
   * Resolves flow speed:
   * - Relative/named keywords ("slower", "faster", "slow", "normal", "fast") step cleanly across
   *   ExcaliFlow's sidebar presets [0.6, 1, 1.8].
   * - Explicit numeric inputs (0.2–5) are respected verbatim without overriding the user's requested value.
   */
  function resolveSpeedValue(raw, currentSpeed = 1) {
    if (typeof raw === 'number' && Number.isFinite(raw)) {
      return Math.round(Math.max(0.2, Math.min(5.0, raw)) * 100) / 100;
    }
    const s = String(raw ?? '').trim().toLowerCase();
    if (!s) return null;
    if (SLOWER_WORDS.has(s)) {
      if (currentSpeed <= FLOW_SPEED_PRESETS[0] + 0.05) {
        return Math.round(Math.max(0.2, Math.min(currentSpeed, FLOW_SPEED_PRESETS[0])) * 100) / 100;
      }
      for (let i = FLOW_SPEED_PRESETS.length - 1; i >= 0; i--) {
        if (FLOW_SPEED_PRESETS[i] < currentSpeed - 0.05) {
          return FLOW_SPEED_PRESETS[i];
        }
      }
      return FLOW_SPEED_PRESETS[0];
    }
    if (FASTER_WORDS.has(s)) {
      if (currentSpeed >= FLOW_SPEED_PRESETS[FLOW_SPEED_PRESETS.length - 1] - 0.05) {
        return Math.round(Math.min(5.0, Math.max(currentSpeed, FLOW_SPEED_PRESETS[FLOW_SPEED_PRESETS.length - 1])) * 100) / 100;
      }
      for (let i = 0; i < FLOW_SPEED_PRESETS.length; i++) {
        if (FLOW_SPEED_PRESETS[i] > currentSpeed + 0.05) {
          return FLOW_SPEED_PRESETS[i];
        }
      }
      return FLOW_SPEED_PRESETS[FLOW_SPEED_PRESETS.length - 1];
    }
    if (s === 'slow' || s === 'very slow' || s === 'slowest') return 0.6;
    if (s === 'normal' || s === 'default' || s === 'medium' || s === 'reset') return 1;
    if (s === 'fast' || s === 'quick' || s === 'very fast' || s === 'fastest') return 1.8;
    const num = Number(s.replace(/x$/i, ''));
    if (Number.isFinite(num) && num > 0) {
      return Math.round(Math.max(0.2, Math.min(5.0, num)) * 100) / 100;
    }
    return null;
  }

  function controlStudio(cmd = {}, opts = {}) {
    if (!isReady()) return { ok: false, error: 'Canvas not ready' };
    const st = window.state;
    const applied = [];
    const errors = [];
    let boardChanged = false;
    let studioChanged = false;
    let historyPushed = false;

    // 1. Flow speed
    if (cmd.flow_speed !== undefined && cmd.flow_speed !== null && cmd.flow_speed !== '') {
      const prevSpeed = Number(st.flowSpeed) || 1;
      const nextSpeed = resolveSpeedValue(cmd.flow_speed, prevSpeed);
      if (nextSpeed !== null) {
        const presetBtn = FLOW_SPEED_PRESETS.includes(nextSpeed)
          ? document.querySelector(`#flowSpeedRow [data-flow-speed="${nextSpeed}"]`)
          : null;
        if (presetBtn) {
          presetBtn.click();
        } else {
          st.flowSpeed = nextSpeed;
          syncFlowBadgeAndButtons();
          window.markInteractiveDirty?.();
          studioChanged = true;
        }
        const rawKey = String(cmd.flow_speed).trim().toLowerCase();
        const atSlowLimit = nextSpeed <= 0.6 && Math.abs(nextSpeed - prevSpeed) < 0.01 && SLOWER_WORDS.has(rawKey);
        const atFastLimit = nextSpeed >= 1.8 && Math.abs(nextSpeed - prevSpeed) < 0.01 && FASTER_WORDS.has(rawKey);
        const note = atSlowLimit
          ? nextSpeed < 0.6
            ? ' (already below slowest preset, say an exact number like 0.2x)'
            : ' (slowest preset)'
          : atFastLimit
            ? nextSpeed > 1.8
              ? ' (already above fastest preset, say an exact number up to 5x)'
              : ' (fastest preset)'
            : '';
        applied.push(`Flow speed ${nextSpeed}x${note}`);
        window.showToast?.(`Flow speed: ${nextSpeed}x`);
      } else {
        errors.push(`Unsupported flow_speed "${cmd.flow_speed}"`);
      }
    }

    // 2. Flow mode (strict allowlist; "stream" alias for "dashed")
    if (cmd.flow_mode !== undefined && cmd.flow_mode !== null && cmd.flow_mode !== '') {
      const rawMode = String(cmd.flow_mode).trim().toLowerCase();
      const mode = rawMode === 'stream' ? 'dashed' : rawMode;
      if (FLOW_MODE_ALLOWLIST.has(mode)) {
        const modeBtn = document.querySelector(`#flowModeGrid [data-flow-mode="${mode}"]`);
        if (modeBtn) {
          modeBtn.click();
        } else {
          st.flowMode = mode;
          syncFlowBadgeAndButtons();
          window.markInteractiveDirty?.();
          studioChanged = true;
        }
        const label = mode === 'dashed' ? 'stream' : mode;
        applied.push(`Flow mode ${label}`);
        window.showToast?.(`Flow mode: ${label}`);
      } else {
        errors.push(`Unsupported flow_mode "${cmd.flow_mode}"`);
      }
    }

    // 3. Flow on/off
    if (typeof cmd.flow_enabled === 'boolean') {
      const currentlyOn = st.flowEnabled !== false;
      if (cmd.flow_enabled !== currentlyOn) {
        document.getElementById('masterFlowBtn')?.click();
        studioChanged = true;
      }
      applied.push(cmd.flow_enabled ? 'Flow resumed' : 'Flow paused');
    }

    // 4. Theme (dark / light)
    if (cmd.theme !== undefined && cmd.theme !== null && cmd.theme !== '') {
      const t = String(cmd.theme).trim().toLowerCase();
      if (t === 'dark' || t === 'light') {
        const targetBg = t === 'dark' ? '#000000' : '#faf8f4';
        if (typeof window.setCanvasBackground === 'function') {
          window.setCanvasBackground(targetBg);
        } else {
          document.querySelector(`.surface-dot[data-surface-bg="${targetBg}"]`)?.click();
        }
        reportThemeIfChanged();
        applied.push(t === 'dark' ? 'Dark mode' : 'Light mode');
        studioChanged = true;
      } else {
        errors.push(`Unsupported theme "${cmd.theme}"`);
      }
    }

    // 5. Dot grid
    if (typeof cmd.show_grid === 'boolean') {
      window.toggleDotGrid?.(cmd.show_grid);
      applied.push(cmd.show_grid ? 'Grid on' : 'Grid off');
      studioChanged = true;
    }

    // 5b. Global roughness / sloppiness (strict allowlist + finite numeric check)
    if (cmd.roughness !== undefined && cmd.roughness !== null && String(cmd.roughness).trim() !== '') {
      const key = String(cmd.roughness).trim().toLowerCase();
      const presetVal = ROUGHNESS_PRESETS[key];
      if (presetVal !== undefined) {
        const btn = document.querySelector(`#roughnessRow [data-roughness="${presetVal}"]`);
        if (btn) {
          btn.click();
        } else {
          window.applyStyleProperty?.('roughness', Number(presetVal));
        }
        applied.push(`Line style ${key}`);
        boardChanged = true;
        historyPushed = true;
      } else {
        const num = Number(key);
        if (Number.isFinite(num) && num >= 0 && num <= 3) {
          window.applyStyleProperty?.('roughness', num);
          applied.push(`Line roughness ${num}`);
          boardChanged = true;
          historyPushed = true;
        } else {
          errors.push(`Unsupported roughness "${cmd.roughness}"`);
        }
      }
    }

    // 5c. Global arrow curve default & sidebar state (element-level arrow mutation & routing live in diagram-engine/live-client)
    if (cmd.arrow_curve !== undefined && cmd.arrow_curve !== null && cmd.arrow_curve !== '') {
      const curve = String(cmd.arrow_curve).trim().toLowerCase();
      if (curve === 'curved' || curve === 'elbow' || curve === 'straight') {
        if (st.defaults) {
          st.defaults.curveType = curve;
          if (curve !== 'curved') st.defaults.curveOffset = 0;
        }
        syncCurveRowWithDefaults();
        applied.push(`Arrows ${curve}`);
        if (!opts.silentToast) window.showToast?.(`Arrows: ${curve}`);
      } else {
        errors.push(`Unsupported arrow_curve "${cmd.arrow_curve}"`);
      }
    }

    // 6. Zoom
    if (cmd.zoom !== undefined && cmd.zoom !== null && cmd.zoom !== '') {
      const z = String(cmd.zoom).trim().toLowerCase();
      const zoomMap = {
        in: ['zoomInBtn', 'Zoomed in'],
        out: ['zoomOutBtn', 'Zoomed out'],
        fit: ['zoomFitBtn', 'Fit to screen'],
        reset: ['zoomResetBtn', 'Zoom 100%']
      };
      if (zoomMap[z]) {
        document.getElementById(zoomMap[z][0])?.click();
        applied.push(zoomMap[z][1]);
      } else {
        errors.push(`Unsupported zoom "${cmd.zoom}"`);
      }
    }

    // 7. Canvas actions: undo / redo / clear (commit/close inline editor & dismiss Ghost Tab autocomplete first)
    if (cmd.action !== undefined && cmd.action !== null && cmd.action !== '') {
      const act = String(cmd.action).trim().toLowerCase();
      const seen = visibleById();
      if (act === 'undo' || act === 'redo' || act === 'clear') {
        finishLayoutAnim();
        if (st.editingId) {
          try { window.commitInlineEditor?.(); } catch {}
        }
        try { window.dismissGhostSuggestion?.(); } catch {}
      }
      if (act === 'undo') {
        const beforeUndoLen = st.history?.undoStack?.length || 0;
        const beforeRedoLen = st.history?.redoStack?.length || 0;
        const beforeSnap = JSON.stringify(st.elements || []);
        if (beforeUndoLen === 0) {
          errors.push('Nothing to undo');
        } else {
          window.undo?.();
          const afterRedoLen = st.history?.redoStack?.length || 0;
          const afterSnap = JSON.stringify(st.elements || []);
          if (afterRedoLen > beforeRedoLen || afterSnap !== beforeSnap) {
            applied.push('Undid last change');
            window.__canvasFeel?.show(seen, { pen: false });
            boardChanged = true;
            historyPushed = true;
          } else {
            errors.push('Nothing to undo');
          }
        }
      } else if (act === 'redo') {
        const beforeUndoLen = st.history?.undoStack?.length || 0;
        const beforeRedoLen = st.history?.redoStack?.length || 0;
        const beforeSnap = JSON.stringify(st.elements || []);
        if (beforeRedoLen === 0) {
          errors.push('Nothing to redo');
        } else {
          window.redo?.();
          const afterUndoLen = st.history?.undoStack?.length || 0;
          const afterSnap = JSON.stringify(st.elements || []);
          if (afterUndoLen > beforeUndoLen || afterSnap !== beforeSnap) {
            applied.push('Redid change');
            window.__canvasFeel?.show(seen, { pen: false });
            boardChanged = true;
            historyPushed = true;
          } else {
            errors.push('Nothing to redo');
          }
        }
      } else if (act === 'clear') {
        document.getElementById('btnClearScene')?.click();
        applied.push('Cleared canvas');
        boardChanged = true;
        historyPushed = true;
      } else {
        errors.push(`Unsupported action "${cmd.action}"`);
      }
    }

    // 8. Export: png / copy_png / svg / video / json
    if (cmd.export !== undefined && cmd.export !== null && cmd.export !== '') {
      const exp = String(cmd.export).trim().toLowerCase();
      if (exp === 'png') {
        const btn = document.getElementById('btnSavePng');
        if (btn) { btn.click(); applied.push('Exported PNG'); }
        else errors.push('PNG export unavailable');
      } else if (exp === 'copy_png' || exp === 'copy') {
        const btn = document.getElementById('btnCopyPng');
        if (btn && navigator.clipboard?.write) {
          btn.click();
          applied.push('Requested PNG copy');
        } else {
          errors.push('Clipboard image copy is unavailable in this browser context');
        }
      } else if (exp === 'svg') {
        if (typeof window.exportAnimatedSvg === 'function') {
          window.exportAnimatedSvg();
          applied.push('Exported animated SVG');
        } else {
          const btn = document.getElementById('btnExportSvg');
          if (btn) { btn.click(); applied.push('Exported animated SVG'); }
          else errors.push('SVG export unavailable');
        }
      } else if (exp === 'video' || exp === 'webm') {
        const btn = document.getElementById('btnRecordVideo');
        const supportsWebm =
          typeof MediaRecorder !== 'undefined' &&
          (typeof MediaRecorder.isTypeSupported !== 'function' || MediaRecorder.isTypeSupported('video/webm'));
        if (st.isRecording) {
          errors.push('Video recording is already in progress');
        } else if (btn && supportsWebm) {
          btn.click();
          applied.push('Recording 4s 60fps video');
        } else {
          errors.push('60fps WebM video recording is not supported in this browser');
        }
      } else if (exp === 'json') {
        const btn = document.getElementById('btnSaveJson');
        if (btn) { btn.click(); applied.push('Exported JSON'); }
        else errors.push('JSON export unavailable');
      } else {
        errors.push(`Unsupported export "${cmd.export}"`);
      }
    }

    if (boardChanged) {
      lastElementsSnap = snapshotElementsString();
      postToParent({ type: 'CANVAS_CHANGED', elementCount: st.elements?.length || 0 });
    } else if (studioChanged) {
      postToParent({ type: 'STUDIO_CHANGED' });
    }

    if (applied.length === 0) {
      return {
        ok: false,
        error: errors.join('; ') || 'No studio setting changed',
        applied,
        historyPushed,
        studio: getStudioState()
      };
    }

    return {
      ok: true,
      applied,
      historyPushed,
      warnings: errors.length > 0 ? errors : undefined,
      studio: getStudioState()
    };
  }

  /** Jumps a running Tidy glide to its end so edits never start from half-moved boxes. */
  function finishLayoutAnim() {
    const st = window.state;
    const anim = st?.layoutAnim;
    if (!anim) return;
    st.layoutAnim = null;
    for (const el of st.elements || []) {
      const t = anim.targets?.get(el.id);
      if (t) {
        el.x = t.toX;
        el.y = t.toY;
      }
    }
    anim.finalizeBindings?.();
    window.ShapeCache?.clear?.();
    window.markStaticDirty?.(true);
  }

  window.__excaliflowLive = {
    tidy(opts = {}) {
      if (!isReady()) return false;
      finishLayoutAnim();
      return Boolean(window.tidyFlowLayout?.({ ...opts, silent: true, pen: true }));
    },
    isReady,
    isAnimating,
    isDarkTheme,
    getStudioState,
    controlStudio,
    _resolveSpeedValue: resolveSpeedValue,
    getPointerId,
    /** Arrow id -> the path as drawn, for these elements. `quick` gives a rough path, for comparing options. */
    geometriesOf(elements, { quick } = {}) {
      const map = new Map(elements.filter(Boolean).map(e => [e.id, e]));
      const out = new Map();
      for (const e of elements) if (e?.type === 'arrow') out.set(e.id, window.getArrowGeometry(e, map, { quick }));
      return out;
    },
    /** Lights up boxes for a moment, for example when someone says their names. */
    glow(ids) {
      window.__canvasFeel?.glow(ids);
    },
    /** Moves the camera to a box, dims the rest, and pulses these arrows. False if the box is gone. */
    tourVisit(id, arrowIds) {
      return Boolean(window.__canvasFeel?.tourVisit(id, arrowIds));
    },
    tourEnd(opts) {
      window.__canvasFeel?.tourEnd(opts);
    },
    /** What a film of the board needs. */
    getLayers() {
      return {
        layers: [document.getElementById('staticCanvas'), document.getElementById('interactiveCanvas')],
        background: window.state?.canvasBg || '#faf8f4',
        dark: isDarkTheme()
      };
    },
    setVoiceEnabled(enabled) {
      const button = document.getElementById('voiceToggle');
      if (!button) return;
      button.classList.toggle('active', enabled);
      button.setAttribute('aria-checked', String(enabled));
      button.textContent = enabled ? 'Voice: ON' : 'Voice: OFF';
      document.body.classList.toggle('voice-enabled', enabled);
      window.__canvasFeel?.setVoiceEnabled(enabled);
    },
    /** Pixels at the bottom that the voice bar covers. */
    setSafeBottom(px) {
      window.__canvasFeel?.setSafeBottom(px);
    },
    getSelectedIds() {
      return Array.from(window.state?.selectedIds || []);
    },
    getElementCount() {
      return window.state?.elements?.length || 0;
    },
    getElements() {
      // During a Tidy glide, report where things will land without cutting the glide short.
      return cloneElements(window.state?.layoutAnim?.finalElements || window.state?.elements || []);
    },
    getWorkspace() {
      if (!isReady()) return null;
      if (typeof window.serializeWorkspace === 'function') {
        return window.serializeWorkspace();
      }
      return { elements: cloneElements(window.state?.elements || []) };
    },
    restoreWorkspace(data) {
      if (!isReady() || !data) return false;
      if (typeof window.restoreWorkspaceData === 'function' && !Array.isArray(data)) {
        const ok = Boolean(window.restoreWorkspaceData(data));
        if (ok) {
          syncCurveRowWithDefaults();
          calmFlow();
          window.__canvasFeel?.showAll(false);
          lastElementsSnap = snapshotElementsString();
          reportThemeIfChanged();
        }
        return ok;
      }
      const elements = Array.isArray(data) ? data : Array.isArray(data.elements) ? data.elements : null;
      if (!elements || elements.length === 0) return false;
      return window.__excaliflowLive.setElements(elements, {
        fit: true,
        animateFit: false,
        recordHistory: false,
        preserveSelection: false
      });
    },
    setElements(elements, opts = {}) {
      if (!isReady()) return false;
      const seen = visibleById();
      finishLayoutAnim();
      // Commit active inline text editing & dismiss Ghost Tab (ExcaliFlow's Tab-key AI autocomplete) before mutating elements
      if (window.state?.editingId) {
        try { window.commitInlineEditor?.(); } catch {}
      }
      try { window.dismissGhostSuggestion?.(); } catch {}

      if (opts.recordHistory !== false) {
        pushUndoSnapshot();
      }
      const prevSelected = Array.from(window.state?.selectedIds || []);
      const cloned = cloneElements(elements);
      const validIds = new Set(cloned.map(e => e.id));
      window.state.elements = cloned;

      if (opts.preserveSelection === false) {
        window.state.selectedIds = new Set();
      } else {
        window.state.selectedIds = new Set(prevSelected.filter(id => validIds.has(id)));
      }

      window.ShapeCache?.clear?.();
      window.markStaticDirty?.(true);
      const added = Array.isArray(opts.animateIds) ? opts.animateIds : [];
      if (window.__canvasFeel) {
        window.__canvasFeel.show(seen, { addedIds: added, fit: opts.fit !== false && cloned.length > 0, animate: opts.animateFit !== false });
      } else {
        if (opts.fit !== false && cloned.length > 0) window.fitToScreen?.({ animate: opts.animateFit !== false });
        if (added.length > 0) window.playDiagramDrawIn?.(added);
      }
      window.markInteractiveDirty?.();
      window.syncUIWithSelection?.();
      syncCurveRowWithDefaults();
      lastElementsSnap = snapshotElementsString();
      postToParent({ type: 'CANVAS_CHANGED', elementCount: cloned.length });
      return true;
    },
    /**
     * Fires flow pulses from concrete element IDs or "all" (root nodes).
     * Returns { pulsed: string[], spawned: number }.
     */
    pulseNodes(nodeIds, toastMsg) {
      if (!isReady()) return { pulsed: [], spawned: 0 };
      const refs = Array.isArray(nodeIds) ? nodeIds : [nodeIds];
      const targets = new Set();
      for (const ref of refs) {
        const key = String(ref || '').trim();
        if (key.toLowerCase() === 'all') {
          for (const id of getRootNodeIds()) targets.add(id);
        } else if (key) {
          targets.add(key);
        }
      }

      const pulsed = [];
      let spawned = 0;
      for (const id of targets) {
        const count = Number(window.triggerNodePulse?.(id) ?? 0);
        if (count > 0) {
          spawned += count;
          pulsed.push(id);
        }
      }
      if (spawned > 0 && toastMsg && typeof window.showToast === 'function') {
        window.showToast(String(toastMsg).slice(0, 80));
      }
      window.markInteractiveDirty?.();
      return { pulsed, spawned };
    },
    captureJpegBase64(maxWidth = 800, maxHeight = 450, quality = 0.72, opts = {}) {
      if (!isReady()) return null;
      if (!opts.allowEmpty && (window.state?.elements?.length || 0) === 0) return null;

      const staticCanvas = document.getElementById('staticCanvas');
      const interactiveCanvas = document.getElementById('interactiveCanvas');
      if (!staticCanvas || !staticCanvas.width || !staticCanvas.height) return null;

      if (!jpegCanvas) {
        jpegCanvas = document.createElement('canvas');
      }

      const renderAt = (w, h, q) => {
        jpegCanvas.width = w;
        jpegCanvas.height = h;
        const ctx = jpegCanvas.getContext('2d');
        ctx.fillStyle = window.state?.canvasBg || '#faf8f4';
        ctx.fillRect(0, 0, w, h);

        const scale = Math.min(w / staticCanvas.width, h / staticCanvas.height);
        const dw = staticCanvas.width * scale;
        const dh = staticCanvas.height * scale;
        const dx = (w - dw) / 2;
        const dy = (h - dh) / 2;

        ctx.drawImage(staticCanvas, dx, dy, dw, dh);
        if (interactiveCanvas && interactiveCanvas.width && interactiveCanvas.height) {
          ctx.drawImage(interactiveCanvas, dx, dy, dw, dh);
        }
        const url = jpegCanvas.toDataURL('image/jpeg', q);
        const comma = url.indexOf(',');
        return comma >= 0 ? url.slice(comma + 1) : '';
      };

      // Strictly keep raw JPEG bytes < 44 KB (~59 KB base64) to stay under WebRTC 64 KiB SCTP limit
      const attempts = [
        [maxWidth, maxHeight, quality],
        [maxWidth, maxHeight, 0.55],
        [640, 360, 0.45],
        [480, 270, 0.4]
      ];
      for (const [w, h, q] of attempts) {
        const b64 = renderAt(w, h, q);
        if (b64 && Math.ceil(b64.length * 0.75) <= 44 * 1024) {
          return b64;
        }
      }
      return null;
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', waitForReady);
  } else {
    waitForReady();
  }
})();
