import { chmod, lstat, mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

const DEFAULT_OPTIONS = {
  hideCursor: true,
  captureKeyboard: true,
  protectAllTyping: false,
  format: "png",
  maxWidth: 3200,
  maxHeight: 2000,
  everyNthFrame: 1,
};

const MAX_CAPTURED_EVENTS = 50_000;
const MAX_CAPTURED_FRAMES = 50_000;
const ALLOWED_POINTER_TYPES = new Set([
  "pointermove",
  "pointerdown",
  "pointerup",
  "click",
  "dblclick",
  "wheel",
]);
const ALLOWED_BUTTONS = new Set(["left", "middle", "right", "back", "forward"]);
const ALLOWED_MODIFIERS = new Set(["CMD", "CTRL", "ALT", "SHIFT"]);

function sanitizeGeometry(geom) {
  if (!geom || typeof geom !== "object" || Array.isArray(geom)) return undefined;
  const vw = Number(geom.viewportWidth);
  const vh = Number(geom.viewportHeight);
  const dpr = Number(geom.devicePixelRatio);
  if (!Number.isFinite(vw) || !Number.isFinite(vh) || vw < 0 || vh < 0) return undefined;
  return {
    viewportWidth: vw,
    viewportHeight: vh,
    devicePixelRatio: Number.isFinite(dpr) && dpr > 0 ? dpr : 1,
  };
}

function validateRecordedEvent(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) return null;
  const type = payload.type;
  const epochSeconds = payload.epochSeconds;
  if (typeof type !== "string" || typeof epochSeconds !== "number" || !Number.isFinite(epochSeconds)) {
    return null;
  }
  const geometry = sanitizeGeometry(payload.geometry);

  if (ALLOWED_POINTER_TYPES.has(type)) {
    if (
      typeof payload.x !== "number" ||
      !Number.isFinite(payload.x) ||
      typeof payload.y !== "number" ||
      !Number.isFinite(payload.y)
    ) {
      return null;
    }
    const clean = {
      type,
      epochSeconds,
      x: payload.x,
      y: payload.y,
      button: ALLOWED_BUTTONS.has(payload.button) ? payload.button : "left",
      buttons:
        typeof payload.buttons === "number" && Number.isFinite(payload.buttons)
          ? payload.buttons
          : 0,
    };
    if (geometry) clean.geometry = geometry;
    if (type === "wheel") {
      clean.deltaX =
        typeof payload.deltaX === "number" && Number.isFinite(payload.deltaX) ? payload.deltaX : 0;
      clean.deltaY =
        typeof payload.deltaY === "number" && Number.isFinite(payload.deltaY) ? payload.deltaY : 0;
    }
    return clean;
  }

  if (type === "shortcut") {
    if (
      typeof payload.key !== "string" ||
      payload.key.length === 0 ||
      payload.key.length > 64 ||
      !Array.isArray(payload.modifiers)
    ) {
      return null;
    }
    const modifiers = payload.modifiers
      .filter((m) => typeof m === "string" && ALLOWED_MODIFIERS.has(m))
      .slice(0, 4);
    const clean = {
      type: "shortcut",
      epochSeconds,
      key: payload.key,
      modifiers,
    };
    if (geometry) clean.geometry = geometry;
    return clean;
  }

  if (type === "typing") {
    const disp = payload.display;
    if (!disp || typeof disp !== "object" || Array.isArray(disp)) return null;
    let cleanDisplay = null;
    if (disp.mode === "protected") {
      cleanDisplay = { mode: "protected" };
    } else if (
      disp.mode === "count" &&
      Number.isInteger(disp.characters) &&
      disp.characters >= 1
    ) {
      cleanDisplay = { mode: "count", characters: disp.characters };
    } else {
      return null;
    }
    const clean = {
      type: "typing",
      epochSeconds,
      display: cleanDisplay,
    };
    if (geometry) clean.geometry = geometry;
    return clean;
  }

  return null;
}

function detectPlatform() {
  if (process.platform === "darwin") return "macos";
  if (process.platform === "win32") return "windows";
  return "linux";
}

async function assertNotSymlinkFile(filePath) {
  try {
    const st = await lstat(filePath);
    if (st.isSymbolicLink()) {
      throw new Error(`Refusing to write to symbolic link path: ${filePath}`);
    }
  } catch (err) {
    if (err && err.code !== "ENOENT") {
      throw err;
    }
  }
}

function buildInstallScript() {
  return (cfg) => {
    const {
      bindingName: bName,
      cleanupName: cName,
      activeFlagName: aFlag,
      activeCheckName,
      hideCursor,
      captureKeyboard,
      protectAllTyping,
    } = cfg;

    if (typeof window[cName] === "function") {
      try {
        window[cName]();
      } catch {
        // ignore prior cleanup error
      }
    }

    if (cfg.active === false || window[aFlag] === false) {
      return;
    }
    window[aFlag] = true;

    const BUTTON_NAMES = ["left", "middle", "right", "back", "forward"];
    const MODIFIER_KEYS = new Set([
      "Shift",
      "Control",
      "Alt",
      "AltGraph",
      "Meta",
      "CapsLock",
      "NumLock",
    ]);
    const SHORTCUT_SPECIAL_KEYS = new Set([
      "Enter",
      "Escape",
      "Tab",
      "Backspace",
      "Delete",
      "ArrowUp",
      "ArrowDown",
      "ArrowLeft",
      "ArrowRight",
      "Home",
      "End",
      "PageUp",
      "PageDown",
    ]);
    const SENSITIVE_INPUT_TYPES = new Set(["password", "hidden", "tel", "credit-card"]);
    const SENSITIVE_ATTR_RE =
      /(password|passwd|passcode|secret|token|api[_-]?key|private[_-]?key|bearer|auth|cvv|cvc|cc-|card[_-]?number|ssn|one-time-code)/i;

    const getGeometry = () => ({
      viewportWidth: window.innerWidth || 0,
      viewportHeight: window.innerHeight || 0,
      devicePixelRatio: window.devicePixelRatio || 1,
    });

    const toEpochSeconds = (event) =>
      (performance.timeOrigin +
        (typeof event.timeStamp === "number" ? event.timeStamp : performance.now())) /
      1000;

    const pendingEmits = new Set();

    const emit = (payload) => {
      if (window[aFlag] === false) return;
      const fn = window[bName];
      if (typeof fn === "function") {
        try {
          const res = fn(payload);
          if (res && typeof res.then === "function") {
            const tracked = Promise.resolve(res).then(
              () => {},
              () => {}
            );
            pendingEmits.add(tracked);
            tracked.then(() => pendingEmits.delete(tracked));
          }
        } catch {
          // ignore bridge disconnection during shutdown
        }
      }
    };

    let styleEl = null;
    let domReadyHandler = null;

    const mountCursorStyle = () => {
      if (!hideCursor || window[aFlag] === false || styleEl) return true;
      const container = document.head || document.documentElement;
      if (!container || typeof document.createElement !== "function") return false;
      styleEl = document.createElement("style");
      styleEl.setAttribute("data-open-capture-cursor", "hidden");
      styleEl.textContent = "* { cursor: none !important; }";
      container.appendChild(styleEl);
      return true;
    };

    if (hideCursor) {
      if (!mountCursorStyle()) {
        domReadyHandler = () => {
          domReadyHandler = null;
          mountCursorStyle();
        };
        window.addEventListener("DOMContentLoaded", domReadyHandler, { once: true });
      }
    }

    const pointerHandler = (event) => {
      if (!event.isTrusted || window[aFlag] === false) return;
      const base = {
        type: event.type,
        epochSeconds: toEpochSeconds(event),
        x: event.clientX,
        y: event.clientY,
        button: BUTTON_NAMES[event.button] ?? "left",
        buttons: typeof event.buttons === "number" ? event.buttons : 0,
        geometry: getGeometry(),
      };
      if (event.type === "wheel") {
        base.deltaX = event.deltaX;
        base.deltaY = event.deltaY;
      }
      emit(base);
    };

    const hasContentEditableAttr = (node) => {
      if (!node || typeof node !== "object") return false;
      if (Boolean(node.isContentEditable)) return true;
      if (typeof node.getAttribute === "function") {
        const val = node.getAttribute("contenteditable");
        return val !== null && String(val).toLowerCase() !== "false";
      }
      return false;
    };

    const hasSensitiveHintAttrs = (node) => {
      if (!node || typeof node !== "object") return false;
      const getAttrOrProp = (attr, prop) => {
        const a = typeof node.getAttribute === "function" ? node.getAttribute(attr) : null;
        const p = prop && node[prop] !== undefined && node[prop] !== null ? node[prop] : null;
        return `${a || ""} ${p || ""}`;
      };
      const hint = [
        getAttrOrProp("name", "name"),
        getAttrOrProp("id", "id"),
        getAttrOrProp("autocomplete", "autocomplete"),
        getAttrOrProp("aria-label", "ariaLabel"),
        getAttrOrProp("placeholder", "placeholder"),
      ].join(" ");
      return SENSITIVE_ATTR_RE.test(hint);
    };

    const checkNodeSensitiveAttrs = (node) => {
      if (!node || typeof node !== "object") return false;
      const tag = String(node.tagName || "").toLowerCase();

      if (tag === "input") {
        const domType = String(node.type || "").toLowerCase();
        const rawType =
          typeof node.getAttribute === "function"
            ? String(node.getAttribute("type") || "").toLowerCase()
            : "";
        if (SENSITIVE_INPUT_TYPES.has(domType) || SENSITIVE_INPUT_TYPES.has(rawType)) {
          return true;
        }
      }

      const isContentEdit = hasContentEditableAttr(node);
      if (tag === "input" || tag === "textarea" || isContentEdit) {
        if (hasSensitiveHintAttrs(node)) {
          return true;
        }
      }

      return false;
    };

    const isSensitiveElement = (el, pathNodes = null) => {
      if (!el || typeof el !== "object") {
        if (!Array.isArray(pathNodes) || pathNodes.length === 0) return false;
      } else {
        if (checkNodeSensitiveAttrs(el)) return true;

        if (typeof el.closest === "function") {
          if (el.closest("[data-sensitive='true'], [data-sensitive=''], [data-sensitive]")) {
            return true;
          }
          const editableHost = el.closest("input, textarea, [contenteditable]");
          if (editableHost && editableHost !== el && checkNodeSensitiveAttrs(editableHost)) {
            return true;
          }
        } else if (typeof el.getAttribute === "function" && el.getAttribute("data-sensitive") !== null) {
          return true;
        }

        try {
          const textSec = window.getComputedStyle?.(el)?.webkitTextSecurity;
          if (textSec && textSec !== "none") {
            return true;
          }
        } catch {
          // ignore non-Element nodes (e.g. document/window)
        }
      }

      if (Array.isArray(pathNodes)) {
        for (const node of pathNodes) {
          if (!node || typeof node !== "object") continue;
          const isElementLike =
            typeof node.getAttribute === "function" || typeof node.tagName === "string";
          if (!isElementLike) continue;
          if (
            typeof node.getAttribute === "function" &&
            node.getAttribute("data-sensitive") !== null
          ) {
            return true;
          }
          if (
            typeof node.closest === "function" &&
            node.closest("[data-sensitive='true'], [data-sensitive=''], [data-sensitive]")
          ) {
            return true;
          }
          if (checkNodeSensitiveAttrs(node) || hasSensitiveHintAttrs(node)) {
            return true;
          }
        }
      }

      return false;
    };

    const isEditableElement = (el) => {
      if (!el || typeof el !== "object") return false;
      const tag = String(el.tagName || "").toLowerCase();
      if (tag === "input" || tag === "textarea" || hasContentEditableAttr(el)) {
        return true;
      }
      if (typeof el.closest === "function" && el.closest("input, textarea, [contenteditable]")) {
        return true;
      }
      return false;
    };

    let typingBurst = null;
    const flushTypingBurst = () => {
      if (!typingBurst) return;
      const burst = typingBurst;
      typingBurst = null;
      if (burst.timer) {
        clearTimeout(burst.timer);
      }
      emit({
        type: "typing",
        epochSeconds: burst.epochSeconds,
        display: burst.protected
          ? { mode: "protected" }
          : { mode: "count", characters: burst.characters },
        geometry: burst.geometry,
      });
    };

    const appendToTypingBurst = (event, isProtected) => {
      if (!typingBurst) {
        typingBurst = {
          epochSeconds: toEpochSeconds(event),
          protected: Boolean(isProtected),
          characters: 1,
          geometry: getGeometry(),
          timer: setTimeout(flushTypingBurst, 650),
        };
      } else {
        typingBurst.protected = typingBurst.protected || Boolean(isProtected);
        typingBurst.characters += 1;
        clearTimeout(typingBurst.timer);
        typingBurst.timer = setTimeout(flushTypingBurst, 650);
      }
    };

    const keydownHandler = (event) => {
      if (!event.isTrusted || !captureKeyboard || window[aFlag] === false) return;
      const key = String(event.key || "");
      if (!key || MODIFIER_KEYS.has(key)) return;

      const pathNodes =
        typeof event.composedPath === "function" ? event.composedPath() : [event.target];
      const target = pathNodes[0] || event.target;
      const sensitive = protectAllTyping || isSensitiveElement(target, pathNodes);

      if (sensitive) {
        // Never emit a shortcut event in sensitive fields; count printable keys
        // (including Alt/Option or AltGr ctrlKey+altKey) and Backspace/Delete in protected burst.
        const isCmdOrCtrlChord = Boolean(event.metaKey || (event.ctrlKey && !event.altKey));
        const isPrintableOrDelete =
          (!isCmdOrCtrlChord && key.length === 1) || key === "Backspace" || key === "Delete";
        if (isPrintableOrDelete) {
          appendToTypingBurst(event, true);
        }
        return;
      }

      const modifiers = [];
      if (event.metaKey) modifiers.push("CMD");
      if (event.ctrlKey) modifiers.push("CTRL");
      if (event.altKey) modifiers.push("ALT");
      if (
        event.shiftKey &&
        (event.metaKey || event.ctrlKey || event.altKey || SHORTCUT_SPECIAL_KEYS.has(key))
      ) {
        modifiers.push("SHIFT");
      }

      const isChord = event.metaKey || event.ctrlKey || event.altKey;
      const isSpecial = SHORTCUT_SPECIAL_KEYS.has(key);

      if (isChord || isSpecial) {
        flushTypingBurst();
        const safeKey = key.length === 1 ? key.toUpperCase() : key;
        emit({
          type: "shortcut",
          epochSeconds: toEpochSeconds(event),
          key: safeKey,
          modifiers,
          geometry: getGeometry(),
        });
        return;
      }

      if (isEditableElement(target) && key.length === 1) {
        appendToTypingBurst(event, false);
      }
    };

    const pointerEvents = ["pointermove", "pointerdown", "pointerup", "click", "dblclick", "wheel"];
    for (const ev of pointerEvents) {
      window.addEventListener(ev, pointerHandler, { capture: true, passive: true });
    }
    if (captureKeyboard) {
      window.addEventListener("keydown", keydownHandler, { capture: true, passive: true });
    }

    window[cName] = async () => {
      flushTypingBurst();
      window[aFlag] = false;
      if (domReadyHandler) {
        window.removeEventListener("DOMContentLoaded", domReadyHandler);
        domReadyHandler = null;
      }
      for (const ev of pointerEvents) {
        window.removeEventListener(ev, pointerHandler, { capture: true });
      }
      if (captureKeyboard) {
        window.removeEventListener("keydown", keydownHandler, { capture: true });
      }
      if (styleEl && styleEl.parentNode) {
        styleEl.parentNode.removeChild(styleEl);
      }
      styleEl = null;
      delete window[cName];
      if (pendingEmits.size > 0) {
        await Promise.allSettled([...pendingEmits]);
      }
    };

    if (activeCheckName && typeof window[activeCheckName] === "function") {
      try {
        Promise.resolve(window[activeCheckName]())
          .then((isActive) => {
            if (!isActive && typeof window[cName] === "function") {
              window[cName]();
            }
          })
          .catch(() => {});
      } catch {
        // ignore bridge error
      }
    }
  };
}

/**
 * Start a clean-room Chromium CDP screencast + trusted pointer/keyboard recorder on a Playwright page.
 *
 * @param {object} page - Playwright Page instance
 * @param {string} dir - Output directory for PNG frames and manifest.json
 * @param {object} [options]
 * @param {boolean} [options.hideCursor=true]
 * @param {boolean} [options.captureKeyboard=true]
 * @param {boolean} [options.protectAllTyping=false]
 * @param {"png"|"jpeg"} [options.format="png"]
 * @param {number} [options.maxWidth=3200]
 * @param {number} [options.maxHeight=2000]
 * @param {number} [options.everyNthFrame=1]
 * @param {string} [options.platform]
 * @returns {Promise<{ dir: string, stop: (task?: string, outcome?: string) => Promise<object> }>}
 */
export async function startCapture(page, dir, options = {}) {
  if (!page || typeof page.context !== "function") {
    throw new Error("startCapture requires a Playwright Page instance with a .context() method.");
  }
  if (!dir || typeof dir !== "string") {
    throw new Error("startCapture requires a target output directory path.");
  }
  if (options && options.format !== undefined && options.format !== "png") {
    throw new Error('startCapture only supports format: "png"');
  }

  const opts = { ...DEFAULT_OPTIONS, ...options, format: "png" };
  const hideCursor = opts.hideCursor !== false;
  const captureKeyboard = opts.captureKeyboard !== false;
  const protectAllTyping = Boolean(opts.protectAllTyping);
  const platform = opts.platform || detectPlatform();
  const absDir = path.resolve(dir);

  await mkdir(absDir, { recursive: true, mode: 0o700 });
  const dirStat = await lstat(absDir);
  if (dirStat.isSymbolicLink()) {
    throw new Error(`Refusing to capture into symbolic link directory: ${absDir}`);
  }
  await chmod(absDir, 0o700).catch(() => {});

  const cdp = await page.context().newCDPSession(page);
  const captureId = `${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
  const bindingName = `__openCaptureEvent_${captureId}`;
  const cleanupName = `__openCaptureCleanup_${captureId}`;
  const activeFlagName = `__openCaptureActiveFlag_${captureId}`;
  const activeCheckName = `__openCaptureIsActive_${captureId}`;

  const startedAt = new Date().toISOString();
  const startEpochSeconds = Date.now() / 1000;
  const frames = [];
  const events = [];
  const pendingWrites = new Set();
  let writeError = null;
  let frameIndex = 0;
  let stopped = false;
  let latestGeometry = null;

  const recordEvent = (payload) => {
    if (stopped || events.length >= MAX_CAPTURED_EVENTS) return;
    const valid = validateRecordedEvent(payload);
    if (!valid) return;
    if (valid.geometry) {
      latestGeometry = valid.geometry;
    }
    events.push(valid);
  };

  if (typeof page.exposeFunction === "function") {
    await page.exposeFunction(bindingName, recordEvent);
    await page.exposeFunction(activeCheckName, () => !stopped);
  }

  const installConfig = {
    bindingName,
    cleanupName,
    activeFlagName,
    activeCheckName,
    active: true,
    hideCursor,
    captureKeyboard,
    protectAllTyping,
  };
  const installFn = buildInstallScript();

  if (typeof page.addInitScript === "function") {
    await page.addInitScript(installFn, installConfig);
  }
  if (typeof page.evaluate === "function") {
    await page.evaluate(installFn, installConfig);
    try {
      latestGeometry = await page.evaluate(() => ({
        viewportWidth: window.innerWidth || 0,
        viewportHeight: window.innerHeight || 0,
        devicePixelRatio: window.devicePixelRatio || 1,
      }));
    } catch {
      // ignore if page has no document yet
    }
  }

  const onScreencastFrame = (payload) => {
    if (!payload) return;
    if (payload.sessionId !== undefined) {
      cdp.send("Page.screencastFrameAck", { sessionId: payload.sessionId }).catch(() => {});
    }
    if (stopped || !payload.data || writeError || frames.length >= MAX_CAPTURED_FRAMES) return;

    const file = `frame-${String(frameIndex).padStart(6, "0")}.png`;
    frameIndex += 1;

    const meta = payload.metadata || {};
    const epochSeconds =
      typeof meta.timestamp === "number" && Number.isFinite(meta.timestamp)
        ? meta.timestamp
        : Date.now() / 1000;

    frames.push({
      file,
      epochSeconds,
      metadata: {
        deviceWidth: meta.deviceWidth ?? null,
        deviceHeight: meta.deviceHeight ?? null,
        pageScaleFactor: meta.pageScaleFactor ?? 1,
      },
    });

    const buf = Buffer.from(payload.data, "base64");
    const framePath = path.join(absDir, file);
    const p = assertNotSymlinkFile(framePath)
      .then(() => writeFile(framePath, buf, { mode: 0o600 }))
      .catch((err) => {
        if (!writeError) {
          writeError = err;
        }
      })
      .finally(() => {
        pendingWrites.delete(p);
      });
    pendingWrites.add(p);
  };

  cdp.on("Page.screencastFrame", onScreencastFrame);

  try {
    await cdp.send("Page.startScreencast", {
      format: opts.format,
      maxWidth: opts.maxWidth,
      maxHeight: opts.maxHeight,
      everyNthFrame: opts.everyNthFrame,
    });
  } catch (err) {
    // Cleanup immediately if startScreencast fails
    stopped = true;
    installConfig.active = false;
    if (typeof page.addInitScript === "function") {
      await page
        .addInitScript(
          ({ cName, aFlag }) => {
            window[aFlag] = false;
            if (typeof window[cName] === "function") window[cName]();
          },
          { cName: cleanupName, aFlag: activeFlagName }
        )
        .catch(() => {});
    }
    if (typeof cdp.off === "function") {
      cdp.off("Page.screencastFrame", onScreencastFrame);
    } else if (typeof cdp.removeListener === "function") {
      cdp.removeListener("Page.screencastFrame", onScreencastFrame);
    }
    try {
      await page.evaluate(
        ({ cName, aFlag }) => {
          window[aFlag] = false;
          if (typeof window[cName] === "function") window[cName]();
        },
        { cName: cleanupName, aFlag: activeFlagName }
      );
    } catch {
      // ignore
    }
    try {
      await cdp.detach();
    } catch {
      // ignore
    }
    throw err;
  }

  async function stop(task = "", outcome = "ok") {
    if (stopped) {
      throw new Error("Capture session has already been stopped.");
    }

    let cleanedUp = false;
    try {
      // Flush final paint frames before stopping screencast
      if (typeof page.evaluate === "function") {
        try {
          await page.evaluate(
            () =>
              new Promise((resolve) => {
                if (typeof requestAnimationFrame === "function") {
                  requestAnimationFrame(() => requestAnimationFrame(resolve));
                } else {
                  setTimeout(resolve, 32);
                }
              })
          );
        } catch {
          // page may already be closed
        }
      }

      // Flush any pending typing burst before flipping stopped=true
      installConfig.active = false;
      if (typeof page.evaluate === "function") {
        try {
          latestGeometry =
            (await page.evaluate(
              async ({ cName, aFlag }) => {
                const geom = {
                  viewportWidth: window.innerWidth || 0,
                  viewportHeight: window.innerHeight || 0,
                  devicePixelRatio: window.devicePixelRatio || 1,
                };
                if (typeof window[cName] === "function") {
                  await window[cName]();
                }
                window[aFlag] = false;
                return geom;
              },
              { cName: cleanupName, aFlag: activeFlagName }
            )) || latestGeometry;
          cleanedUp = true;
        } catch {
          // ignore if page navigated/closed
        }
      }

      stopped = true;
      if (typeof page.addInitScript === "function") {
        await page
          .addInitScript(
            ({ cName, aFlag }) => {
              window[aFlag] = false;
              if (typeof window[cName] === "function") {
                window[cName]();
              }
            },
            { cName: cleanupName, aFlag: activeFlagName }
          )
          .catch(() => {});
      }

      await cdp.send("Page.stopScreencast").catch(() => {});
      await Promise.all([...pendingWrites]);
      if (writeError) {
        throw writeError;
      }

      const stopEpochSeconds = Date.now() / 1000;
      const stoppedAt = new Date().toISOString();

      frames.sort((a, b) => a.epochSeconds - b.epochSeconds);
      events.sort((a, b) => a.epochSeconds - b.epochSeconds);

      const firstFrameEpochSeconds =
        frames.length > 0 ? frames[0].epochSeconds : startEpochSeconds;

      const manifest = {
        version: 1,
        platform,
        task: String(task || ""),
        outcome: String(outcome || "ok"),
        startedAt,
        stoppedAt,
        firstFrameEpochSeconds,
        stopEpochSeconds,
        geometry: latestGeometry || {
          viewportWidth: frames[0]?.metadata?.deviceWidth ?? 0,
          viewportHeight: frames[0]?.metadata?.deviceHeight ?? 0,
          devicePixelRatio: 1,
        },
        frames,
        events,
      };

      const manifestPath = path.join(absDir, "manifest.json");
      await assertNotSymlinkFile(manifestPath);
      await writeFile(manifestPath, `${JSON.stringify(manifest, null, 2)}\n`, {
        encoding: "utf8",
        mode: 0o600,
      });

      return {
        dir: absDir,
        manifestPath,
        manifest,
        frameCount: frames.length,
        eventCount: events.length,
      };
    } finally {
      stopped = true;
      installConfig.active = false;
      if (!cleanedUp && typeof page.evaluate === "function") {
        try {
          await page.evaluate(
            async ({ cName, aFlag }) => {
              window[aFlag] = false;
              if (typeof window[cName] === "function") {
                await window[cName]();
              }
            },
            { cName: cleanupName, aFlag: activeFlagName }
          );
        } catch {
          // ignore cleanup failure on closed page
        }
      }
      if (typeof cdp.off === "function") {
        cdp.off("Page.screencastFrame", onScreencastFrame);
      } else if (typeof cdp.removeListener === "function") {
        cdp.removeListener("Page.screencastFrame", onScreencastFrame);
      }
      if (typeof cdp.detach === "function") {
        try {
          await cdp.detach();
        } catch {
          // ignore detach errors
        }
      }
    }
  }

  return {
    dir: absDir,
    stop,
  };
}
