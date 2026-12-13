import { describe, it } from "node:test";
import assert from "node:assert/strict";

import {
  DEFAULT_STYLE,
  SCREENPLAY_SCHEMA,
  ANNOTATIONS_SCHEMA,
  validateScreenplaySchema,
  validateAnnotationsSchema,
} from "../src/schema/screenplay.mjs";

import {
  buildTimeline,
  validateTimeline,
  storyTimeToSource,
  sourceTimeToStory,
  TimelineValidationError,
} from "../src/schema/timeline.mjs";

function makeMinimalPlan(overrides = {}) {
  return {
    version: 1,
    recording: {
      path: "recording.webm",
      ...(overrides.recording || {}),
    },
    edit: {
      clips: [{ start_ms: 0, end_ms: 4000 }],
      cover: { at_ms: 1000 },
      ...(overrides.edit || {}),
    },
    render: {
      width: 960,
      fps: 30,
      ...(overrides.render || {}),
    },
    ...Object.fromEntries(
      Object.entries(overrides).filter(([k]) => !["recording", "edit", "render"].includes(k)),
    ),
  };
}

const DEFAULT_VIDEO_META = {
  width: 960,
  height: 540,
  duration_ms: 20000,
  fps: 30,
  audio_streams: 1,
};

describe("Schema constants", () => {
  it("exports Draft 2020-12 SCREENPLAY_SCHEMA and ANNOTATIONS_SCHEMA", () => {
    assert.equal(SCREENPLAY_SCHEMA.$schema, "https://json-schema.org/draft/2020-12/schema");
    assert.equal(SCREENPLAY_SCHEMA.additionalProperties, false);
    assert.deepEqual(SCREENPLAY_SCHEMA.required, ["version", "recording", "edit", "render"]);
    assert.deepEqual(SCREENPLAY_SCHEMA.$defs.Render.properties.format.enum, [
      "webm",
      "mp4",
      "gif",
    ]);

    assert.equal(ANNOTATIONS_SCHEMA.$schema, "https://json-schema.org/draft/2020-12/schema");
    assert.equal(ANNOTATIONS_SCHEMA.additionalProperties, false);
    assert.ok(ANNOTATIONS_SCHEMA.properties.caption);
    assert.ok(ANNOTATIONS_SCHEMA.properties.highlights);
    assert.ok(ANNOTATIONS_SCHEMA.properties.redactions);
    assert.ok(ANNOTATIONS_SCHEMA.properties.accent);

    assert.deepEqual(DEFAULT_STYLE, {
      accent: "#4a8fff",
      camera_response_ms: 520,
      cursor_size: 1.0,
      reduced_motion: false,
    });
  });
});

describe("validateScreenplaySchema", () => {
  it("accepts and normalizes a minimal screenplay", () => {
    const res = validateScreenplaySchema(makeMinimalPlan());
    assert.equal(res.valid, true);
    assert.deepEqual(res.errors, []);
    assert.deepEqual(res.normalized.edit.style, DEFAULT_STYLE);
    assert.equal(res.normalized.edit.clips[0].speed, 1.0);
    assert.equal(res.normalized.render.format, "webm");
    assert.equal(res.normalized.render.height, null);
    assert.equal(res.normalized.recording.platform, null);
    assert.deepEqual(res.normalized.recording.events, []);
  });

  it("accepts a full screenplay with all event types and typing modes", () => {
    const plan = makeMinimalPlan({
      recording: {
        path: "demo.webm",
        platform: "macos",
        dimensions: { width: 960, height: 540 },
        events: [
          { type: "move", source_ms: 0, position: { x: 100, y: 100 } },
          { type: "click", source_ms: 500, position: { x: 120, y: 120 } },
          {
            type: "double_click",
            source_ms: 900,
            position: { x: 150, y: 150 },
            button: "right",
          },
          { type: "scroll", source_ms: 1200, position: { x: 200, y: 200 } },
          {
            type: "drag",
            source_ms: 1500,
            from: { x: 200, y: 200 },
            to: { x: 400, y: 300 },
          },
          { type: "shortcut", source_ms: 2000, key: "K", modifiers: ["CMD"] },
          { type: "typing", source_ms: 2500, display: { mode: "protected" } },
          { type: "typing", source_ms: 3000, display: { mode: "count", characters: 12 } },
          { type: "typing", source_ms: 3500, display: { mode: "text", text: "open-capture" } },
        ],
      },
      edit: {
        clips: [{ start_ms: 0, end_ms: 4000, speed: 1 }],
        cover: { at_ms: 1000 },
        crop: { x: 0, y: 0, width: 960, height: 540 },
        camera: [
          { at_ms: 0, center: { x: 480, y: 270 }, zoom: 1 },
          { at_ms: 1500, center: { x: 300, y: 200 }, zoom: 1.5 },
        ],
        captions: [{ start_ms: 0, end_ms: 2000, text: "Hello world" }],
        highlights: [
          { start_ms: 500, end_ms: 1500, rect: { x: 100, y: 100, width: 200, height: 80 } },
        ],
        redactions: [
          { start_ms: 0, end_ms: 4000, rect: { x: 700, y: 20, width: 150, height: 40 } },
        ],
        audio: { source_track: 0 },
        style: {
          accent: "#58c98a",
          camera_response_ms: 400,
          cursor_size: 1.25,
          reduced_motion: true,
        },
      },
      render: { width: 960, height: 540, fps: 24, format: "mp4" },
    });

    const res = validateScreenplaySchema(plan);
    assert.equal(res.valid, true, JSON.stringify(res.errors));
    assert.equal(res.normalized.recording.events[1].button, "left");
    assert.equal(res.normalized.recording.events[2].button, "right");
    assert.equal(res.normalized.recording.events[4].button, "left");
    assert.equal(res.normalized.render.format, "mp4");
  });

  it("rejects unknown keys across nested objects with JSON-pointer paths", () => {
    const plan = makeMinimalPlan();
    plan.extraRoot = true;
    plan.edit.extraEdit = 123;
    plan.render.bitrate = 5000;
    const res = validateScreenplaySchema(plan);
    assert.equal(res.valid, false);
    const paths = res.errors.map((e) => e.path);
    assert.ok(paths.includes("/extraRoot"));
    assert.ok(paths.includes("/edit/extraEdit"));
    assert.ok(paths.includes("/render/bitrate"));
  });

  it("rejects odd dimensions, invalid hex accent, invalid format, and invalid typing modes", () => {
    const plan = makeMinimalPlan({
      recording: {
        path: "a.webm",
        events: [
          { type: "typing", source_ms: 100, display: { mode: "protected", text: "secret" } },
          { type: "typing", source_ms: 200, display: { mode: "count", characters: 0 } },
          { type: "typing", source_ms: 300, display: { mode: "text", text: "" } },
          { type: "typing", source_ms: 400, display: { mode: "raw" } },
        ],
      },
      edit: {
        clips: [{ start_ms: 0, end_ms: 1000, speed: 0 }],
        cover: { at_ms: 0 },
        style: { accent: "#4a8ff", camera_response_ms: -10, reduced_motion: "no" },
      },
      render: { width: 961, height: 541, fps: 300, format: "avi" },
    });

    const res = validateScreenplaySchema(plan);
    assert.equal(res.valid, false);
    const paths = new Set(res.errors.map((e) => e.path));
    assert.ok(paths.has("/recording/events/0/display/text"));
    assert.ok(paths.has("/recording/events/1/display/characters"));
    assert.ok(paths.has("/recording/events/2/display/text"));
    assert.ok(paths.has("/recording/events/3/display/mode"));
    assert.ok(paths.has("/edit/clips/0/speed"));
    assert.ok(paths.has("/edit/style/accent"));
    assert.ok(paths.has("/edit/style/camera_response_ms"));
    assert.ok(paths.has("/edit/style/reduced_motion"));
    assert.ok(paths.has("/render/width"));
    assert.ok(paths.has("/render/height"));
    assert.ok(paths.has("/render/fps"));
    assert.ok(paths.has("/render/format"));
  });

  it("rejects wrong version and non-object inputs", () => {
    assert.equal(validateScreenplaySchema(null).valid, false);
    assert.equal(validateScreenplaySchema([]).valid, false);
    const res = validateScreenplaySchema(makeMinimalPlan({ version: 2 }));
    assert.equal(res.valid, false);
    assert.equal(res.errors[0].path, "/version");
  });
});

describe("validateAnnotationsSchema", () => {
  it("normalizes defaults and validates valid annotations", () => {
    const empty = validateAnnotationsSchema({});
    assert.equal(empty.valid, true);
    assert.deepEqual(empty.normalized, {
      caption: null,
      highlights: [],
      redactions: [],
      accent: "#4a8fff",
    });

    const full = validateAnnotationsSchema({
      caption: "Updated filter drawer",
      highlights: [{ x: 10, y: 20, width: 100, height: 50 }],
      redactions: [{ x: 400, y: 10, width: 120, height: 30 }],
      accent: "#ef6b73",
    });
    assert.equal(full.valid, true);
    assert.equal(full.normalized.accent, "#ef6b73");
  });

  it("rejects unknown keys and invalid fields", () => {
    const res = validateAnnotationsSchema({
      caption: "",
      highlights: [{ x: -1, y: 0, width: 0, height: 10 }],
      accent: "blue",
      unknown: 1,
    });
    assert.equal(res.valid, false);
    const paths = new Set(res.errors.map((e) => e.path));
    assert.ok(paths.has("/caption"));
    assert.ok(paths.has("/highlights/0/x"));
    assert.ok(paths.has("/highlights/0/width"));
    assert.ok(paths.has("/accent"));
    assert.ok(paths.has("/unknown"));
  });
});

describe("buildTimeline & time mapping", () => {
  it("computes storyDurationMs, totalFrames (with frame 0 cover), segments, and mappedEvents", () => {
    const plan = makeMinimalPlan({
      recording: {
        path: "recording.webm",
        platform: "macos",
        dimensions: { width: 960, height: 540 },
        events: [
          { type: "move", source_ms: 0, position: { x: 100, y: 180 } },
          { type: "shortcut", source_ms: 800, key: "K", modifiers: ["CMD"] },
          { type: "click", source_ms: 9000, position: { x: 400, y: 200 } }, // inside 6x clip (3000..15000) -> 3000 + 6000/6 = 4000
          { type: "click", source_ms: 15500, position: { x: 500, y: 250 } }, // inside omitted gap 15000..16000
          { type: "typing", source_ms: 17000, display: { mode: "protected" } }, // inside clip 2 (16000..19000) -> 5000 + 1000 = 6000
        ],
      },
      edit: {
        clips: [
          { start_ms: 0, end_ms: 3000, speed: 1.0 },
          { start_ms: 3000, end_ms: 15000, speed: 6.0 },
          { start_ms: 16000, end_ms: 19000, speed: 1.0 },
        ],
        cover: { at_ms: 2000 },
        camera: [
          { at_ms: 0, center: { x: 480, y: 270 }, zoom: 1 },
          { at_ms: 4000, center: { x: 400, y: 200 }, zoom: 1.5 },
        ],
        captions: [{ start_ms: 0, end_ms: 8000, text: "Full span" }],
      },
      render: { width: 960, fps: 24 },
    });

    const timeline = buildTimeline(plan, DEFAULT_VIDEO_META);
    // 3000ms @1x = 3000, 12000ms @6x = 2000, 3000ms @1x = 3000 -> total 8000ms
    assert.equal(timeline.storyDurationMs, 8000);
    assert.equal(timeline.storyFrames, 192);
    assert.equal(timeline.totalFrames, 193); // includes frame 0 cover
    assert.deepEqual(timeline.outputDimensions, { width: 960, height: 540 });
    assert.equal(timeline.segments.length, 3);

    // Event mapping
    assert.equal(timeline.mappedEvents[0].story_ms, 0);
    assert.equal(timeline.mappedEvents[0].omitted, false);
    assert.equal(timeline.mappedEvents[1].story_ms, 800);
    assert.equal(timeline.mappedEvents[2].story_ms, 4000);
    assert.equal(timeline.mappedEvents[2].speed, 6);
    assert.equal(timeline.mappedEvents[3].omitted, true);
    assert.equal(timeline.mappedEvents[3].story_ms, null);
    assert.equal(timeline.mappedEvents[4].story_ms, 6000);

    // sourceTimeToStory
    assert.equal(sourceTimeToStory(timeline, 1500), 1500);
    assert.equal(sourceTimeToStory(timeline, 9000), 4000);
    assert.equal(sourceTimeToStory(timeline, 15500), null);
    assert.equal(sourceTimeToStory(timeline, 19000), null);

    // storyTimeToSource
    assert.deepEqual(storyTimeToSource(timeline, 1500), {
      source_ms: 1500,
      clipIndex: 0,
      speed: 1,
      fastForwardElapsedSourceMs: 0,
      fastForwardSpanSourceMs: 0,
    });
    assert.deepEqual(storyTimeToSource(timeline, 4000), {
      source_ms: 9000,
      clipIndex: 1,
      speed: 6,
      fastForwardElapsedSourceMs: 6000,
      fastForwardSpanSourceMs: 12000,
    });
    assert.deepEqual(storyTimeToSource(timeline, 4800), {
      source_ms: 13800,
      clipIndex: 1,
      speed: 6,
      fastForwardElapsedSourceMs: 10800,
      fastForwardSpanSourceMs: 12000,
    });
    assert.deepEqual(storyTimeToSource(timeline, 8000), {
      source_ms: 19000,
      clipIndex: 2,
      speed: 1,
      fastForwardElapsedSourceMs: 0,
      fastForwardSpanSourceMs: 0,
    });
    assert.equal(storyTimeToSource(timeline, -1), null);
    assert.equal(storyTimeToSource(timeline, 8001), null);
  });

  it("accumulates fastForwardElapsedSourceMs across adjacent speed > 1 clips", () => {
    const plan = makeMinimalPlan({
      edit: {
        clips: [
          { start_ms: 0, end_ms: 6000, speed: 3 },
          { start_ms: 6000, end_ms: 14000, speed: 4 },
        ],
        cover: { at_ms: 0 },
      },
      render: { width: 960, fps: 30 },
    });

    const timeline = buildTimeline(plan, DEFAULT_VIDEO_META);
    // Clip 0: story [0, 2000), source [0, 6000)
    // Clip 1: story [2000, 4000), source [6000, 14000)
    const state = storyTimeToSource(timeline, 3500);
    assert.equal(state.clipIndex, 1);
    assert.equal(state.source_ms, 12000);
    assert.equal(state.fastForwardElapsedSourceMs, 12000);
    assert.equal(state.fastForwardSpanSourceMs, 14000);
  });

  it("computes proportional even height from crop aspect ratio when render.height is omitted", () => {
    const plan = makeMinimalPlan({
      edit: {
        clips: [{ start_ms: 0, end_ms: 2000 }],
        cover: { at_ms: 500 },
        crop: { x: 100, y: 50, width: 600, height: 400 },
      },
      render: { width: 900, fps: 30 },
    });
    const timeline = buildTimeline(plan, DEFAULT_VIDEO_META);
    assert.deepEqual(timeline.outputDimensions, { width: 900, height: 600 });
  });

  it("validates audio contiguity, speed 1, and source_track bounds", () => {
    // Valid contiguous speed 1
    const okPlan = makeMinimalPlan({
      edit: {
        clips: [
          { start_ms: 1000, end_ms: 3000, speed: 1 },
          { start_ms: 3000, end_ms: 5000, speed: 1 },
        ],
        cover: { at_ms: 500 },
        audio: { source_track: 0 },
      },
    });
    const timeline = buildTimeline(okPlan, DEFAULT_VIDEO_META);
    assert.deepEqual(timeline.audio, { source_track: 0, start_ms: 1000, end_ms: 5000 });

    // Non-contiguous gap
    const gapPlan = makeMinimalPlan({
      edit: {
        clips: [
          { start_ms: 0, end_ms: 2000, speed: 1 },
          { start_ms: 2500, end_ms: 4000, speed: 1 },
        ],
        cover: { at_ms: 0 },
        audio: { source_track: 0 },
      },
    });
    const gapRes = validateTimeline(gapPlan, DEFAULT_VIDEO_META);
    assert.equal(gapRes.valid, false);
    assert.ok(gapRes.errors.some((e) => e.path === "/edit/clips/1/start_ms"));

    // Speed != 1
    const fastPlan = makeMinimalPlan({
      edit: {
        clips: [{ start_ms: 0, end_ms: 4000, speed: 2 }],
        cover: { at_ms: 0 },
        audio: { source_track: 0 },
      },
    });
    const fastRes = validateTimeline(fastPlan, DEFAULT_VIDEO_META);
    assert.equal(fastRes.valid, false);
    assert.ok(fastRes.errors.some((e) => e.path === "/edit/clips/0/speed"));

    // source_track out of bounds
    const trackRes = validateTimeline(okPlan, { ...DEFAULT_VIDEO_META, audio_streams: 0 });
    assert.equal(trackRes.valid, false);
    assert.ok(trackRes.errors.some((e) => e.path === "/edit/audio/source_track"));
  });

  it("rejects overlapping clips, out-of-bounds crop/cover/camera/overlays/events, and missing platform for displayed shortcut", () => {
    const badPlan = makeMinimalPlan({
      recording: {
        path: "recording.webm",
        dimensions: { width: 800, height: 600 }, // mismatches 960x540
        events: [
          { type: "shortcut", source_ms: 1000, key: "P", modifiers: ["CMD"] }, // no platform!
          { type: "move", source_ms: 500, position: { x: 1000, y: 100 } }, // out of order + x out of bounds
          { type: "drag", source_ms: 25000, from: { x: 10, y: 10 }, to: { x: 10, y: 600 } }, // exceeds duration + y out of bounds
        ],
      },
      edit: {
        clips: [
          { start_ms: 0, end_ms: 5000 },
          { start_ms: 4000, end_ms: 25000 }, // overlaps + exceeds duration
        ],
        cover: { at_ms: 99999 },
        crop: { x: 500, y: 400, width: 500, height: 200 }, // exceeds 960x540
        camera: [
          { at_ms: 500, center: { x: 480, y: 270 }, zoom: 1 }, // does not start at 0
          { at_ms: 500, center: { x: 1200, y: 270 }, zoom: 2 }, // duplicate at_ms + x out of bounds
        ],
        captions: [{ start_ms: 0, end_ms: 99999, text: "Too long" }],
        highlights: [
          { start_ms: 0, end_ms: 99999, rect: { x: 900, y: 0, width: 100, height: 50 } },
        ],
        redactions: [
          { start_ms: 0, end_ms: 1000, rect: { x: 0, y: 500, width: 50, height: 100 } },
        ],
      },
    });

    assert.throws(() => buildTimeline(badPlan, DEFAULT_VIDEO_META), (err) => {
      assert.ok(err instanceof TimelineValidationError);
      const paths = new Set(err.errors.map((e) => e.path));
      assert.ok(paths.has("/recording/dimensions/width"));
      assert.ok(paths.has("/recording/dimensions/height"));
      assert.ok(paths.has("/edit/clips/1/start_ms"));
      assert.ok(paths.has("/edit/clips/1/end_ms"));
      assert.ok(paths.has("/edit/crop/width"));
      assert.ok(paths.has("/edit/crop/height"));
      assert.ok(paths.has("/edit/cover/at_ms"));
      assert.ok(paths.has("/edit/camera/0/at_ms"));
      assert.ok(paths.has("/edit/camera/1/at_ms"));
      assert.ok(paths.has("/edit/camera/1/center"));
      assert.ok(paths.has("/edit/captions/0/end_ms"));
      assert.ok(paths.has("/edit/highlights/0/end_ms"));
      assert.ok(paths.has("/edit/highlights/0/rect"));
      assert.ok(paths.has("/edit/redactions/0/rect"));
      assert.ok(paths.has("/recording/events/1/source_ms"));
      assert.ok(paths.has("/recording/events/1/position"));
      assert.ok(paths.has("/recording/events/2/source_ms"));
      assert.ok(paths.has("/recording/events/2/to"));
      assert.ok(paths.has("/recording/platform"));
      return true;
    });
  });

  it("allows omitting platform if shortcut event is trimmed outside clips", () => {
    const plan = makeMinimalPlan({
      recording: {
        path: "recording.webm",
        events: [{ type: "shortcut", source_ms: 10000, key: "K", modifiers: ["CMD"] }],
      },
      edit: {
        clips: [{ start_ms: 0, end_ms: 4000 }],
        cover: { at_ms: 1000 },
      },
    });
    const timeline = buildTimeline(plan, DEFAULT_VIDEO_META);
    assert.equal(timeline.mappedEvents[0].omitted, true);
  });

  it("rejects ultra-fast clips producing zero story frames", () => {
    const plan = makeMinimalPlan({
      edit: {
        clips: [{ start_ms: 0, end_ms: 100, speed: 100 }], // 1ms at 30fps = 0.03 frames
        cover: { at_ms: 0 },
      },
      render: { width: 960, fps: 30 },
    });
    const res = validateTimeline(plan, DEFAULT_VIDEO_META);
    assert.equal(res.valid, false);
    assert.ok(res.errors.some((e) => e.path === "/edit/clips"));
  });

  it("enforces half-open cover.at_ms bounds [0, storyDurationMs)", () => {
    const atZero = validateTimeline(
      makeMinimalPlan({ edit: { clips: [{ start_ms: 0, end_ms: 4000 }], cover: { at_ms: 0 } } }),
      DEFAULT_VIDEO_META,
    );
    assert.equal(atZero.valid, true);

    const atLastMs = validateTimeline(
      makeMinimalPlan({ edit: { clips: [{ start_ms: 0, end_ms: 4000 }], cover: { at_ms: 3999 } } }),
      DEFAULT_VIDEO_META,
    );
    assert.equal(atLastMs.valid, true);

    const atEnd = validateTimeline(
      makeMinimalPlan({ edit: { clips: [{ start_ms: 0, end_ms: 4000 }], cover: { at_ms: 4000 } } }),
      DEFAULT_VIDEO_META,
    );
    assert.equal(atEnd.valid, false);
    assert.ok(atEnd.errors.some((e) => e.path === "/edit/cover/at_ms"));
  });
});
