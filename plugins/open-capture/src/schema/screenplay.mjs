/**
 * Screenplay v1 and Static Screenshot Annotations JSON Schemas & Validators.
 * Zero-dependency clean-room implementation matching JSON Schema Draft 2020-12.
 */

export const SCREENPLAY_VERSION = 1;

export const DEFAULT_STYLE = Object.freeze({
  accent: "#4a8fff",
  camera_response_ms: 520,
  cursor_size: 1.0,
  reduced_motion: false,
});

export const SEMANTIC_ACCENTS = Object.freeze({
  feature: "#4a8fff",
  bug: "#ef6b73",
  fix: "#58c98a",
});

export const VALID_PLATFORMS = Object.freeze(["macos", "windows", "linux"]);
export const VALID_BUTTONS = Object.freeze(["left", "middle", "right", "back", "forward"]);
export const VALID_FORMATS = Object.freeze(["webm", "mp4", "gif"]);
export const VALID_EVENT_TYPES = Object.freeze([
  "move",
  "click",
  "double_click",
  "scroll",
  "drag",
  "shortcut",
  "typing",
]);
export const VALID_TYPING_MODES = Object.freeze(["protected", "count", "text"]);

const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/;

export const SCREENPLAY_SCHEMA = Object.freeze({
  $schema: "https://json-schema.org/draft/2020-12/schema",
  title: "Screenplay",
  description:
    "Declarative video edit specification. All timestamps are in milliseconds. The cover frame is encoded as frame 0; story timestamps refer to the edited timeline that follows.",
  type: "object",
  additionalProperties: false,
  required: ["version", "recording", "edit", "render"],
  properties: {
    version: {
      description: "Screenplay schema contract version.",
      type: "integer",
      minimum: 1,
      maximum: 1,
    },
    recording: { $ref: "#/$defs/Recording" },
    edit: { $ref: "#/$defs/Edit" },
    render: { $ref: "#/$defs/Render" },
  },
  $defs: {
    Audio: {
      type: "object",
      additionalProperties: false,
      required: ["source_track"],
      properties: {
        source_track: {
          description:
            "Zero-based index among the source recording's audio streams. Requires contiguous clips at speed 1; frame 0 cover is silent.",
          type: "integer",
          minimum: 0,
        },
      },
    },
    Button: {
      type: "string",
      enum: ["left", "middle", "right", "back", "forward"],
    },
    Camera: {
      type: "object",
      additionalProperties: false,
      required: ["at_ms", "center", "zoom"],
      properties: {
        at_ms: {
          description: "Story-time millisecond position of the keyframe.",
          type: "integer",
          minimum: 0,
        },
        center: { $ref: "#/$defs/Point" },
        zoom: {
          description: "Zoom factor (1 = unzoomed viewport, larger values zoom in).",
          type: "number",
          minimum: 1,
          maximum: 1000,
        },
      },
    },
    Caption: {
      type: "object",
      additionalProperties: false,
      required: ["start_ms", "end_ms", "text"],
      properties: {
        start_ms: {
          description: "Inclusive story-time start in milliseconds.",
          type: "integer",
          minimum: 0,
        },
        end_ms: {
          description: "Exclusive story-time end in milliseconds.",
          type: "integer",
          exclusiveMinimum: 0,
        },
        text: {
          type: "string",
          minLength: 1,
          pattern: "\\S",
        },
      },
    },
    Clip: {
      type: "object",
      additionalProperties: false,
      required: ["start_ms", "end_ms"],
      properties: {
        start_ms: {
          description: "Inclusive source-time start in milliseconds.",
          type: "integer",
          minimum: 0,
        },
        end_ms: {
          description: "Exclusive source-time end in milliseconds.",
          type: "integer",
          exclusiveMinimum: 0,
        },
        speed: {
          description: "Positive finite playback speed multiplier (0.1 to 100).",
          type: "number",
          minimum: 0.1,
          maximum: 100,
          default: 1.0,
        },
      },
    },
    Cover: {
      type: "object",
      additionalProperties: false,
      required: ["at_ms"],
      properties: {
        at_ms: {
          description: "Story-time millisecond timestamp composed as frame 0 cover.",
          type: "integer",
          minimum: 0,
        },
      },
    },
    Crop: {
      type: "object",
      additionalProperties: false,
      required: ["x", "y", "width", "height"],
      properties: {
        x: { type: "integer", minimum: 0 },
        y: { type: "integer", minimum: 0 },
        width: { type: "integer", minimum: 1 },
        height: { type: "integer", minimum: 1 },
      },
    },
    Dimensions: {
      type: "object",
      additionalProperties: false,
      required: ["width", "height"],
      properties: {
        width: { type: "integer", minimum: 1 },
        height: { type: "integer", minimum: 1 },
      },
    },
    Edit: {
      type: "object",
      additionalProperties: false,
      required: ["clips", "cover"],
      properties: {
        clips: {
          description: "Ordered non-overlapping source-time clips.",
          type: "array",
          minItems: 1,
          items: { $ref: "#/$defs/Clip" },
        },
        cover: {
          description: "Story-time frame encoded first as frame 0 thumbnail.",
          $ref: "#/$defs/Cover",
        },
        crop: {
          description: "Optional crop region in full recording pixels.",
          anyOf: [{ $ref: "#/$defs/Crop" }, { type: "null" }],
        },
        camera: {
          description: "Story-time camera keyframes starting at 0ms.",
          type: "array",
          items: { $ref: "#/$defs/Camera" },
        },
        captions: {
          type: "array",
          items: { $ref: "#/$defs/Caption" },
        },
        highlights: {
          type: "array",
          items: { $ref: "#/$defs/Overlay" },
        },
        redactions: {
          description: "Opaque privacy masks applied before resampling and after overlays.",
          type: "array",
          items: { $ref: "#/$defs/Overlay" },
        },
        audio: {
          description: "Optional single source audio track selection.",
          anyOf: [{ $ref: "#/$defs/Audio" }, { type: "null" }],
        },
        style: {
          $ref: "#/$defs/Style",
          default: {
            accent: "#4a8fff",
            camera_response_ms: 520,
            cursor_size: 1.0,
            reduced_motion: false,
          },
        },
      },
    },
    Event: {
      description: "Recorded user interaction positioned in full recording pixel coordinates.",
      oneOf: [
        {
          type: "object",
          additionalProperties: false,
          required: ["type", "source_ms", "position"],
          properties: {
            type: { type: "string", const: "move" },
            source_ms: { type: "integer", minimum: 0 },
            position: { $ref: "#/$defs/Point" },
          },
        },
        {
          type: "object",
          additionalProperties: false,
          required: ["type", "source_ms", "position"],
          properties: {
            type: { type: "string", const: "click" },
            source_ms: { type: "integer", minimum: 0 },
            position: { $ref: "#/$defs/Point" },
            button: { $ref: "#/$defs/Button", default: "left" },
          },
        },
        {
          type: "object",
          additionalProperties: false,
          required: ["type", "source_ms", "position"],
          properties: {
            type: { type: "string", const: "double_click" },
            source_ms: { type: "integer", minimum: 0 },
            position: { $ref: "#/$defs/Point" },
            button: { $ref: "#/$defs/Button", default: "left" },
          },
        },
        {
          type: "object",
          additionalProperties: false,
          required: ["type", "source_ms", "position"],
          properties: {
            type: { type: "string", const: "scroll" },
            source_ms: { type: "integer", minimum: 0 },
            position: { $ref: "#/$defs/Point" },
          },
        },
        {
          type: "object",
          additionalProperties: false,
          required: ["type", "source_ms", "from", "to"],
          properties: {
            type: { type: "string", const: "drag" },
            source_ms: { type: "integer", minimum: 0 },
            from: { $ref: "#/$defs/Point" },
            to: { $ref: "#/$defs/Point" },
            button: { $ref: "#/$defs/Button", default: "left" },
          },
        },
        {
          type: "object",
          additionalProperties: false,
          required: ["type", "source_ms", "key"],
          properties: {
            type: { type: "string", const: "shortcut" },
            source_ms: { type: "integer", minimum: 0 },
            key: { type: "string", minLength: 1 },
            modifiers: {
              type: "array",
              default: [],
              items: { type: "string", minLength: 1 },
            },
          },
        },
        {
          type: "object",
          additionalProperties: false,
          required: ["type", "source_ms", "display"],
          properties: {
            type: { type: "string", const: "typing" },
            source_ms: { type: "integer", minimum: 0 },
            display: { $ref: "#/$defs/TypingDisplay" },
          },
        },
      ],
    },
    Overlay: {
      type: "object",
      additionalProperties: false,
      required: ["start_ms", "end_ms", "rect"],
      properties: {
        start_ms: { type: "integer", minimum: 0 },
        end_ms: { type: "integer", exclusiveMinimum: 0 },
        rect: { $ref: "#/$defs/Rect" },
      },
    },
    Platform: {
      type: "string",
      enum: ["macos", "windows", "linux"],
    },
    Point: {
      type: "object",
      additionalProperties: false,
      required: ["x", "y"],
      properties: {
        x: { type: "number", minimum: 0 },
        y: { type: "number", minimum: 0 },
      },
    },
    Recording: {
      type: "object",
      additionalProperties: false,
      required: ["path"],
      properties: {
        path: { type: "string", minLength: 1 },
        platform: {
          anyOf: [{ $ref: "#/$defs/Platform" }, { type: "null" }],
        },
        dimensions: {
          anyOf: [{ $ref: "#/$defs/Dimensions" }, { type: "null" }],
        },
        events: {
          type: "array",
          items: { $ref: "#/$defs/Event" },
        },
      },
    },
    Rect: {
      type: "object",
      additionalProperties: false,
      required: ["x", "y", "width", "height"],
      properties: {
        x: { type: "number", minimum: 0 },
        y: { type: "number", minimum: 0 },
        width: { type: "number", exclusiveMinimum: 0 },
        height: { type: "number", exclusiveMinimum: 0 },
      },
    },
    Render: {
      type: "object",
      additionalProperties: false,
      required: ["width", "fps"],
      properties: {
        width: {
          description: "Positive even output width in pixels.",
          type: "integer",
          minimum: 2,
          maximum: 16384,
          multipleOf: 2,
        },
        height: {
          description: "Positive even output height in pixels. Omit or null for proportional sizing.",
          type: ["integer", "null"],
          minimum: 2,
          maximum: 16384,
          multipleOf: 2,
        },
        fps: {
          type: "integer",
          minimum: 1,
          maximum: 240,
        },
        format: {
          description: "Output container/encoding format.",
          type: "string",
          enum: ["webm", "mp4", "gif"],
          default: "webm",
        },
      },
    },
    Style: {
      type: "object",
      additionalProperties: false,
      properties: {
        accent: {
          type: "string",
          pattern: "^#[0-9a-fA-F]{6}$",
          default: "#4a8fff",
        },
        camera_response_ms: {
          type: "number",
          exclusiveMinimum: 0,
          default: 520,
        },
        cursor_size: {
          type: "number",
          exclusiveMinimum: 0,
          maximum: 20,
          default: 1.0,
        },
        reduced_motion: {
          type: "boolean",
          default: false,
        },
      },
    },
    TypingDisplay: {
      oneOf: [
        {
          type: "object",
          additionalProperties: false,
          required: ["mode"],
          properties: {
            mode: { type: "string", const: "protected" },
          },
        },
        {
          type: "object",
          additionalProperties: false,
          required: ["mode", "characters"],
          properties: {
            mode: { type: "string", const: "count" },
            characters: { type: "integer", minimum: 1 },
          },
        },
        {
          type: "object",
          additionalProperties: false,
          required: ["mode", "text"],
          properties: {
            mode: { type: "string", const: "text" },
            text: { type: "string", minLength: 1 },
          },
        },
      ],
    },
  },
});

export const ANNOTATIONS_SCHEMA = Object.freeze({
  $schema: "https://json-schema.org/draft/2020-12/schema",
  title: "ScreenshotAnnotations",
  description: "Static screenshot annotation specification for highlights, redactions, and caption.",
  type: "object",
  additionalProperties: false,
  properties: {
    caption: {
      description: "Optional bottom caption text.",
      anyOf: [{ type: "string", minLength: 1, pattern: "\\S" }, { type: "null" }],
    },
    highlights: {
      description: "Highlight rectangles in screenshot pixels.",
      type: "array",
      items: { $ref: "#/$defs/Rect" },
    },
    redactions: {
      description: "Opaque privacy mask rectangles in screenshot pixels, applied last.",
      type: "array",
      items: { $ref: "#/$defs/Rect" },
    },
    accent: {
      description: "Hex accent color for highlights (#RRGGBB).",
      type: "string",
      pattern: "^#[0-9a-fA-F]{6}$",
      default: "#4a8fff",
    },
  },
  $defs: {
    Rect: {
      type: "object",
      additionalProperties: false,
      required: ["x", "y", "width", "height"],
      properties: {
        x: { type: "number", minimum: 0 },
        y: { type: "number", minimum: 0 },
        width: { type: "number", exclusiveMinimum: 0 },
        height: { type: "number", exclusiveMinimum: 0 },
      },
    },
  },
});

// ---------------------------------------------------------------------------
// Internal validation helpers
// ---------------------------------------------------------------------------

function isPlainObject(val) {
  return val !== null && typeof val === "object" && !Array.isArray(val);
}

function isSafeInt(val) {
  return typeof val === "number" && Number.isInteger(val) && Number.isSafeInteger(val);
}

function isFiniteNumber(val) {
  return typeof val === "number" && Number.isFinite(val);
}

function joinPath(base, segment) {
  const escaped = String(segment).replace(/~/g, "~0").replace(/\//g, "~1");
  return base === "/" ? `/${escaped}` : `${base}/${escaped}`;
}

function checkAllowedKeys(obj, allowed, basePath, errors) {
  for (const key of Object.keys(obj)) {
    if (!allowed.has(key)) {
      errors.push({
        path: joinPath(basePath, key),
        message: `Unknown property "${key}".`,
      });
    }
  }
}

function validatePoint(val, basePath, errors) {
  if (!isPlainObject(val)) {
    errors.push({ path: basePath, message: "Must be an object with numeric x and y." });
    return null;
  }
  checkAllowedKeys(val, new Set(["x", "y"]), basePath, errors);

  let ok = true;
  if (!isFiniteNumber(val.x) || val.x < 0) {
    errors.push({ path: joinPath(basePath, "x"), message: "Must be a finite number >= 0." });
    ok = false;
  }
  if (!isFiniteNumber(val.y) || val.y < 0) {
    errors.push({ path: joinPath(basePath, "y"), message: "Must be a finite number >= 0." });
    ok = false;
  }
  return ok ? { x: val.x, y: val.y } : null;
}

function validateRect(val, basePath, errors) {
  if (!isPlainObject(val)) {
    errors.push({
      path: basePath,
      message: "Must be an object with numeric x, y, width, and height.",
    });
    return null;
  }
  checkAllowedKeys(val, new Set(["x", "y", "width", "height"]), basePath, errors);

  let ok = true;
  if (!isFiniteNumber(val.x) || val.x < 0) {
    errors.push({ path: joinPath(basePath, "x"), message: "Must be a finite number >= 0." });
    ok = false;
  }
  if (!isFiniteNumber(val.y) || val.y < 0) {
    errors.push({ path: joinPath(basePath, "y"), message: "Must be a finite number >= 0." });
    ok = false;
  }
  if (!isFiniteNumber(val.width) || val.width <= 0) {
    errors.push({ path: joinPath(basePath, "width"), message: "Must be a finite number > 0." });
    ok = false;
  }
  if (!isFiniteNumber(val.height) || val.height <= 0) {
    errors.push({ path: joinPath(basePath, "height"), message: "Must be a finite number > 0." });
    ok = false;
  }
  return ok ? { x: val.x, y: val.y, width: val.width, height: val.height } : null;
}

function validateButton(val, basePath, errors) {
  if (val === undefined) return "left";
  if (typeof val !== "string" || !VALID_BUTTONS.includes(val)) {
    errors.push({
      path: basePath,
      message: `Must be one of: ${VALID_BUTTONS.join(", ")}.`,
    });
    return null;
  }
  return val;
}

function validateTypingDisplay(val, basePath, errors) {
  if (!isPlainObject(val)) {
    errors.push({ path: basePath, message: "Must be an object with a valid typing mode." });
    return null;
  }
  if (typeof val.mode !== "string" || !VALID_TYPING_MODES.includes(val.mode)) {
    errors.push({
      path: joinPath(basePath, "mode"),
      message: `Must be one of: ${VALID_TYPING_MODES.join(", ")}.`,
    });
    return null;
  }

  if (val.mode === "protected") {
    checkAllowedKeys(val, new Set(["mode"]), basePath, errors);
    return { mode: "protected" };
  }

  if (val.mode === "count") {
    checkAllowedKeys(val, new Set(["mode", "characters"]), basePath, errors);
    if (!isSafeInt(val.characters) || val.characters < 1) {
      errors.push({
        path: joinPath(basePath, "characters"),
        message: "Must be an integer >= 1.",
      });
      return null;
    }
    return { mode: "count", characters: val.characters };
  }

  // mode === "text"
  checkAllowedKeys(val, new Set(["mode", "text"]), basePath, errors);
  if (typeof val.text !== "string" || val.text.length < 1) {
    errors.push({
      path: joinPath(basePath, "text"),
      message: "Must be a non-empty string.",
    });
    return null;
  }
  return { mode: "text", text: val.text };
}

function validateEvent(ev, basePath, errors) {
  if (!isPlainObject(ev)) {
    errors.push({ path: basePath, message: "Event must be an object." });
    return null;
  }
  if (typeof ev.type !== "string" || !VALID_EVENT_TYPES.includes(ev.type)) {
    errors.push({
      path: joinPath(basePath, "type"),
      message: `Must be one of: ${VALID_EVENT_TYPES.join(", ")}.`,
    });
    return null;
  }

  if (!isSafeInt(ev.source_ms) || ev.source_ms < 0) {
    errors.push({
      path: joinPath(basePath, "source_ms"),
      message: "Must be an integer >= 0.",
    });
  }

  switch (ev.type) {
    case "move":
    case "scroll": {
      checkAllowedKeys(ev, new Set(["type", "source_ms", "position"]), basePath, errors);
      const position = validatePoint(ev.position, joinPath(basePath, "position"), errors);
      return { type: ev.type, source_ms: ev.source_ms, position };
    }
    case "click":
    case "double_click": {
      checkAllowedKeys(ev, new Set(["type", "source_ms", "position", "button"]), basePath, errors);
      const position = validatePoint(ev.position, joinPath(basePath, "position"), errors);
      const button = validateButton(ev.button, joinPath(basePath, "button"), errors);
      return { type: ev.type, source_ms: ev.source_ms, position, button };
    }
    case "drag": {
      checkAllowedKeys(ev, new Set(["type", "source_ms", "from", "to", "button"]), basePath, errors);
      const from = validatePoint(ev.from, joinPath(basePath, "from"), errors);
      const to = validatePoint(ev.to, joinPath(basePath, "to"), errors);
      const button = validateButton(ev.button, joinPath(basePath, "button"), errors);
      return { type: "drag", source_ms: ev.source_ms, from, to, button };
    }
    case "shortcut": {
      checkAllowedKeys(ev, new Set(["type", "source_ms", "key", "modifiers"]), basePath, errors);
      if (typeof ev.key !== "string" || ev.key.length < 1) {
        errors.push({ path: joinPath(basePath, "key"), message: "Must be a non-empty string." });
      }
      let modifiers = [];
      if (ev.modifiers !== undefined) {
        if (!Array.isArray(ev.modifiers)) {
          errors.push({
            path: joinPath(basePath, "modifiers"),
            message: "Must be an array of non-empty strings.",
          });
        } else {
          modifiers = ev.modifiers.map((mod, idx) => {
            if (typeof mod !== "string" || mod.length < 1) {
              errors.push({
                path: joinPath(joinPath(basePath, "modifiers"), idx),
                message: "Modifier must be a non-empty string.",
              });
            }
            return mod;
          });
        }
      }
      return { type: "shortcut", source_ms: ev.source_ms, key: ev.key, modifiers };
    }
    case "typing": {
      checkAllowedKeys(ev, new Set(["type", "source_ms", "display"]), basePath, errors);
      const display = validateTypingDisplay(ev.display, joinPath(basePath, "display"), errors);
      return { type: "typing", source_ms: ev.source_ms, display };
    }
    default:
      return null;
  }
}

function validateOverlay(item, basePath, errors) {
  if (!isPlainObject(item)) {
    errors.push({ path: basePath, message: "Must be an object with start_ms, end_ms, and rect." });
    return null;
  }
  checkAllowedKeys(item, new Set(["start_ms", "end_ms", "rect"]), basePath, errors);

  const startOk = isSafeInt(item.start_ms) && item.start_ms >= 0;
  if (!startOk) {
    errors.push({ path: joinPath(basePath, "start_ms"), message: "Must be an integer >= 0." });
  }
  const endOk = isSafeInt(item.end_ms) && item.end_ms > 0;
  if (!endOk) {
    errors.push({ path: joinPath(basePath, "end_ms"), message: "Must be an integer > 0." });
  }
  if (startOk && endOk && item.end_ms <= item.start_ms) {
    errors.push({
      path: joinPath(basePath, "end_ms"),
      message: "Must be greater than start_ms.",
    });
  }
  const rect = validateRect(item.rect, joinPath(basePath, "rect"), errors);
  return { start_ms: item.start_ms, end_ms: item.end_ms, rect };
}

function validateEvenDimension(val, basePath, errors, { nullable = false } = {}) {
  if (val === undefined || val === null) {
    if (nullable) return null;
    errors.push({ path: basePath, message: "Must be an even integer between 2 and 16384." });
    return null;
  }
  if (!isSafeInt(val) || val < 2 || val > 16384 || val % 2 !== 0) {
    errors.push({
      path: basePath,
      message: "Must be a positive even integer between 2 and 16384.",
    });
    return null;
  }
  return val;
}

// ---------------------------------------------------------------------------
// Public Validators
// ---------------------------------------------------------------------------

/**
 * Validate a Screenplay v1 object against the schema contract.
 * @param {unknown} plan
 * @returns {{ valid: boolean, errors: Array<{ path: string, message: string }>, normalized: object | null }}
 */
export function validateScreenplaySchema(plan) {
  const errors = [];

  if (!isPlainObject(plan)) {
    errors.push({ path: "/", message: "Screenplay must be a JSON object." });
    return { valid: false, errors, normalized: null };
  }

  checkAllowedKeys(plan, new Set(["version", "recording", "edit", "render"]), "/", errors);

  // 1. version
  if (!isSafeInt(plan.version) || plan.version !== SCREENPLAY_VERSION) {
    errors.push({
      path: "/version",
      message: `Must be integer ${SCREENPLAY_VERSION}.`,
    });
  }

  // 2. recording
  let normalizedRecording = null;
  if (!isPlainObject(plan.recording)) {
    errors.push({ path: "/recording", message: "Required object." });
  } else {
    const rec = plan.recording;
    checkAllowedKeys(
      rec,
      new Set(["path", "platform", "dimensions", "events"]),
      "/recording",
      errors,
    );

    if (typeof rec.path !== "string" || rec.path.length < 1) {
      errors.push({ path: "/recording/path", message: "Must be a non-empty string." });
    }

    let platform = null;
    if (rec.platform !== undefined && rec.platform !== null) {
      if (typeof rec.platform !== "string" || !VALID_PLATFORMS.includes(rec.platform)) {
        errors.push({
          path: "/recording/platform",
          message: `Must be one of: ${VALID_PLATFORMS.join(", ")} (or null).`,
        });
      } else {
        platform = rec.platform;
      }
    }

    let dimensions = null;
    if (rec.dimensions !== undefined && rec.dimensions !== null) {
      if (!isPlainObject(rec.dimensions)) {
        errors.push({
          path: "/recording/dimensions",
          message: "Must be an object with positive integer width and height (or null).",
        });
      } else {
        checkAllowedKeys(rec.dimensions, new Set(["width", "height"]), "/recording/dimensions", errors);
        const wOk = isSafeInt(rec.dimensions.width) && rec.dimensions.width >= 1;
        const hOk = isSafeInt(rec.dimensions.height) && rec.dimensions.height >= 1;
        if (!wOk) {
          errors.push({
            path: "/recording/dimensions/width",
            message: "Must be an integer >= 1.",
          });
        }
        if (!hOk) {
          errors.push({
            path: "/recording/dimensions/height",
            message: "Must be an integer >= 1.",
          });
        }
        if (wOk && hOk) {
          dimensions = { width: rec.dimensions.width, height: rec.dimensions.height };
        }
      }
    }

    const events = [];
    if (rec.events !== undefined) {
      if (!Array.isArray(rec.events)) {
        errors.push({ path: "/recording/events", message: "Must be an array of events." });
      } else {
        for (let i = 0; i < rec.events.length; i++) {
          events.push(validateEvent(rec.events[i], `/recording/events/${i}`, errors));
        }
      }
    }

    normalizedRecording = {
      path: rec.path,
      platform,
      dimensions,
      events,
    };
  }

  // 3. edit
  let normalizedEdit = null;
  if (!isPlainObject(plan.edit)) {
    errors.push({ path: "/edit", message: "Required object." });
  } else {
    const edit = plan.edit;
    checkAllowedKeys(
      edit,
      new Set([
        "clips",
        "cover",
        "crop",
        "camera",
        "captions",
        "highlights",
        "redactions",
        "audio",
        "style",
      ]),
      "/edit",
      errors,
    );

    // clips
    const clips = [];
    if (!Array.isArray(edit.clips) || edit.clips.length < 1) {
      errors.push({
        path: "/edit/clips",
        message: "Must be a non-empty array of clip intervals.",
      });
    } else {
      for (let i = 0; i < edit.clips.length; i++) {
        const clip = edit.clips[i];
        const cp = `/edit/clips/${i}`;
        if (!isPlainObject(clip)) {
          errors.push({ path: cp, message: "Clip must be an object." });
          continue;
        }
        checkAllowedKeys(clip, new Set(["start_ms", "end_ms", "speed"]), cp, errors);
        const startOk = isSafeInt(clip.start_ms) && clip.start_ms >= 0;
        const endOk = isSafeInt(clip.end_ms) && clip.end_ms > 0;
        if (!startOk) {
          errors.push({ path: `${cp}/start_ms`, message: "Must be an integer >= 0." });
        }
        if (!endOk) {
          errors.push({ path: `${cp}/end_ms`, message: "Must be an integer > 0." });
        }
        if (startOk && endOk && clip.end_ms <= clip.start_ms) {
          errors.push({ path: `${cp}/end_ms`, message: "Must be greater than start_ms." });
        }
        let speed = 1.0;
        if (clip.speed !== undefined) {
          if (!isFiniteNumber(clip.speed) || clip.speed < 0.1 || clip.speed > 100) {
            errors.push({
              path: `${cp}/speed`,
              message: "Must be a finite number between 0.1 and 100.",
            });
          } else {
            speed = clip.speed;
          }
        }
        clips.push({ start_ms: clip.start_ms, end_ms: clip.end_ms, speed });
      }
    }

    // cover
    let cover = null;
    if (!isPlainObject(edit.cover)) {
      errors.push({ path: "/edit/cover", message: "Required object with at_ms." });
    } else {
      checkAllowedKeys(edit.cover, new Set(["at_ms"]), "/edit/cover", errors);
      if (!isSafeInt(edit.cover.at_ms) || edit.cover.at_ms < 0) {
        errors.push({ path: "/edit/cover/at_ms", message: "Must be an integer >= 0." });
      } else {
        cover = { at_ms: edit.cover.at_ms };
      }
    }

    // crop
    let crop = null;
    if (edit.crop !== undefined && edit.crop !== null) {
      if (!isPlainObject(edit.crop)) {
        errors.push({
          path: "/edit/crop",
          message: "Must be an object with integer x, y, width, height (or null).",
        });
      } else {
        checkAllowedKeys(edit.crop, new Set(["x", "y", "width", "height"]), "/edit/crop", errors);
        const xOk = isSafeInt(edit.crop.x) && edit.crop.x >= 0;
        const yOk = isSafeInt(edit.crop.y) && edit.crop.y >= 0;
        const wOk = isSafeInt(edit.crop.width) && edit.crop.width >= 1;
        const hOk = isSafeInt(edit.crop.height) && edit.crop.height >= 1;
        if (!xOk) errors.push({ path: "/edit/crop/x", message: "Must be an integer >= 0." });
        if (!yOk) errors.push({ path: "/edit/crop/y", message: "Must be an integer >= 0." });
        if (!wOk) errors.push({ path: "/edit/crop/width", message: "Must be an integer >= 1." });
        if (!hOk) errors.push({ path: "/edit/crop/height", message: "Must be an integer >= 1." });
        if (xOk && yOk && wOk && hOk) {
          crop = {
            x: edit.crop.x,
            y: edit.crop.y,
            width: edit.crop.width,
            height: edit.crop.height,
          };
        }
      }
    }

    // camera
    const camera = [];
    if (edit.camera !== undefined) {
      if (!Array.isArray(edit.camera)) {
        errors.push({ path: "/edit/camera", message: "Must be an array of camera keyframes." });
      } else {
        for (let i = 0; i < edit.camera.length; i++) {
          const kf = edit.camera[i];
          const kp = `/edit/camera/${i}`;
          if (!isPlainObject(kf)) {
            errors.push({ path: kp, message: "Camera keyframe must be an object." });
            continue;
          }
          checkAllowedKeys(kf, new Set(["at_ms", "center", "zoom"]), kp, errors);
          if (!isSafeInt(kf.at_ms) || kf.at_ms < 0) {
            errors.push({ path: `${kp}/at_ms`, message: "Must be an integer >= 0." });
          }
          const center = validatePoint(kf.center, `${kp}/center`, errors);
          if (!isFiniteNumber(kf.zoom) || kf.zoom < 1 || kf.zoom > 1000) {
            errors.push({
              path: `${kp}/zoom`,
              message: "Must be a finite number between 1 and 1000.",
            });
          }
          camera.push({ at_ms: kf.at_ms, center, zoom: kf.zoom });
        }
      }
    }

    // captions
    const captions = [];
    if (edit.captions !== undefined) {
      if (!Array.isArray(edit.captions)) {
        errors.push({ path: "/edit/captions", message: "Must be an array of captions." });
      } else {
        for (let i = 0; i < edit.captions.length; i++) {
          const cap = edit.captions[i];
          const cp = `/edit/captions/${i}`;
          if (!isPlainObject(cap)) {
            errors.push({ path: cp, message: "Caption must be an object." });
            continue;
          }
          checkAllowedKeys(cap, new Set(["start_ms", "end_ms", "text"]), cp, errors);
          const startOk = isSafeInt(cap.start_ms) && cap.start_ms >= 0;
          const endOk = isSafeInt(cap.end_ms) && cap.end_ms > 0;
          if (!startOk) errors.push({ path: `${cp}/start_ms`, message: "Must be an integer >= 0." });
          if (!endOk) errors.push({ path: `${cp}/end_ms`, message: "Must be an integer > 0." });
          if (startOk && endOk && cap.end_ms <= cap.start_ms) {
            errors.push({ path: `${cp}/end_ms`, message: "Must be greater than start_ms." });
          }
          if (typeof cap.text !== "string" || cap.text.trim().length < 1) {
            errors.push({ path: `${cp}/text`, message: "Must be a non-empty, non-whitespace string." });
          }
          captions.push({ start_ms: cap.start_ms, end_ms: cap.end_ms, text: cap.text });
        }
      }
    }

    // highlights
    const highlights = [];
    if (edit.highlights !== undefined) {
      if (!Array.isArray(edit.highlights)) {
        errors.push({ path: "/edit/highlights", message: "Must be an array of overlays." });
      } else {
        for (let i = 0; i < edit.highlights.length; i++) {
          highlights.push(validateOverlay(edit.highlights[i], `/edit/highlights/${i}`, errors));
        }
      }
    }

    // redactions
    const redactions = [];
    if (edit.redactions !== undefined) {
      if (!Array.isArray(edit.redactions)) {
        errors.push({ path: "/edit/redactions", message: "Must be an array of overlays." });
      } else {
        for (let i = 0; i < edit.redactions.length; i++) {
          redactions.push(validateOverlay(edit.redactions[i], `/edit/redactions/${i}`, errors));
        }
      }
    }

    // audio
    let audio = null;
    if (edit.audio !== undefined && edit.audio !== null) {
      if (!isPlainObject(edit.audio)) {
        errors.push({
          path: "/edit/audio",
          message: "Must be an object with source_track (or null).",
        });
      } else {
        checkAllowedKeys(edit.audio, new Set(["source_track"]), "/edit/audio", errors);
        if (!isSafeInt(edit.audio.source_track) || edit.audio.source_track < 0) {
          errors.push({
            path: "/edit/audio/source_track",
            message: "Must be an integer >= 0.",
          });
        } else {
          audio = { source_track: edit.audio.source_track };
        }
      }
    }

    // style
    const style = { ...DEFAULT_STYLE };
    if (edit.style !== undefined) {
      if (!isPlainObject(edit.style)) {
        errors.push({ path: "/edit/style", message: "Must be an object." });
      } else {
        checkAllowedKeys(
          edit.style,
          new Set(["accent", "camera_response_ms", "cursor_size", "reduced_motion"]),
          "/edit/style",
          errors,
        );
        if (edit.style.accent !== undefined) {
          if (typeof edit.style.accent !== "string" || !HEX_COLOR_RE.test(edit.style.accent)) {
            errors.push({
              path: "/edit/style/accent",
              message: "Must be a hex color matching #RRGGBB.",
            });
          } else {
            style.accent = edit.style.accent;
          }
        }
        if (edit.style.camera_response_ms !== undefined) {
          if (!isFiniteNumber(edit.style.camera_response_ms) || edit.style.camera_response_ms <= 0) {
            errors.push({
              path: "/edit/style/camera_response_ms",
              message: "Must be a finite number > 0.",
            });
          } else {
            style.camera_response_ms = edit.style.camera_response_ms;
          }
        }
        if (edit.style.cursor_size !== undefined) {
          if (
            !isFiniteNumber(edit.style.cursor_size) ||
            edit.style.cursor_size <= 0 ||
            edit.style.cursor_size > 20
          ) {
            errors.push({
              path: "/edit/style/cursor_size",
              message: "Must be a finite number > 0 and <= 20.",
            });
          } else {
            style.cursor_size = edit.style.cursor_size;
          }
        }
        if (edit.style.reduced_motion !== undefined) {
          if (typeof edit.style.reduced_motion !== "boolean") {
            errors.push({
              path: "/edit/style/reduced_motion",
              message: "Must be a boolean.",
            });
          } else {
            style.reduced_motion = edit.style.reduced_motion;
          }
        }
      }
    }

    normalizedEdit = {
      clips,
      cover,
      crop,
      camera,
      captions,
      highlights,
      redactions,
      audio,
      style,
    };
  }

  // 4. render
  let normalizedRender = null;
  if (!isPlainObject(plan.render)) {
    errors.push({ path: "/render", message: "Required object." });
  } else {
    const ren = plan.render;
    checkAllowedKeys(ren, new Set(["width", "height", "fps", "format"]), "/render", errors);

    const width = validateEvenDimension(ren.width, "/render/width", errors, { nullable: false });
    const height = validateEvenDimension(ren.height, "/render/height", errors, { nullable: true });

    if (!isSafeInt(ren.fps) || ren.fps < 1 || ren.fps > 240) {
      errors.push({
        path: "/render/fps",
        message: "Must be an integer between 1 and 240.",
      });
    }

    let format = "webm";
    if (ren.format !== undefined) {
      if (typeof ren.format !== "string" || !VALID_FORMATS.includes(ren.format)) {
        errors.push({
          path: "/render/format",
          message: `Must be one of: ${VALID_FORMATS.join(", ")}.`,
        });
      } else {
        format = ren.format;
      }
    }

    normalizedRender = {
      width,
      height,
      fps: ren.fps,
      format,
    };
  }

  if (errors.length > 0) {
    return { valid: false, errors, normalized: null };
  }

  return {
    valid: true,
    errors: [],
    normalized: {
      version: SCREENPLAY_VERSION,
      recording: normalizedRecording,
      edit: normalizedEdit,
      render: normalizedRender,
    },
  };
}

/**
 * Validate a static screenshot annotations object.
 * @param {unknown} annotations
 * @returns {{ valid: boolean, errors: Array<{ path: string, message: string }>, normalized: object | null }}
 */
export function validateAnnotationsSchema(annotations) {
  const errors = [];

  if (!isPlainObject(annotations)) {
    errors.push({ path: "/", message: "Annotations must be a JSON object." });
    return { valid: false, errors, normalized: null };
  }

  checkAllowedKeys(
    annotations,
    new Set(["caption", "highlights", "redactions", "accent"]),
    "/",
    errors,
  );

  let caption = null;
  if (annotations.caption !== undefined && annotations.caption !== null) {
    if (typeof annotations.caption !== "string" || annotations.caption.trim().length < 1) {
      errors.push({
        path: "/caption",
        message: "Must be a non-empty, non-whitespace string or null.",
      });
    } else {
      caption = annotations.caption;
    }
  }

  const highlights = [];
  if (annotations.highlights !== undefined) {
    if (!Array.isArray(annotations.highlights)) {
      errors.push({ path: "/highlights", message: "Must be an array of rectangles." });
    } else {
      for (let i = 0; i < annotations.highlights.length; i++) {
        highlights.push(validateRect(annotations.highlights[i], `/highlights/${i}`, errors));
      }
    }
  }

  const redactions = [];
  if (annotations.redactions !== undefined) {
    if (!Array.isArray(annotations.redactions)) {
      errors.push({ path: "/redactions", message: "Must be an array of rectangles." });
    } else {
      for (let i = 0; i < annotations.redactions.length; i++) {
        redactions.push(validateRect(annotations.redactions[i], `/redactions/${i}`, errors));
      }
    }
  }

  let accent = DEFAULT_STYLE.accent;
  if (annotations.accent !== undefined) {
    if (typeof annotations.accent !== "string" || !HEX_COLOR_RE.test(annotations.accent)) {
      errors.push({
        path: "/accent",
        message: "Must be a hex color matching #RRGGBB.",
      });
    } else {
      accent = annotations.accent;
    }
  }

  if (errors.length > 0) {
    return { valid: false, errors, normalized: null };
  }

  return {
    valid: true,
    errors: [],
    normalized: {
      caption,
      highlights,
      redactions,
      accent,
    },
  };
}
