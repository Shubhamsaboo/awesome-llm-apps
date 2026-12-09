import assert from 'node:assert/strict';
import test from 'node:test';

import { buildTimeline, sourceTimeToStory, storyTimeToSource } from '../src/schema/timeline.mjs';

function timelineFor(clips, events = []) {
  return buildTimeline({
    version: 1,
    recording: { path: 'recording.webm', events },
    edit: { clips, cover: { at_ms: 0 } },
    render: { width: 320, fps: 10 },
  }, { width: 320, height: 240, duration_ms: clips.at(-1).end_ms, fps: 30 });
}

test('source and story lookups preserve gaps, boundary ownership, and playback metadata', () => {
  const clips = [
    { start_ms: 100, end_ms: 500, speed: 1 },
    { start_ms: 700, end_ms: 1300, speed: 2 },
    { start_ms: 1300, end_ms: 1600, speed: 3 },
    { start_ms: 2000, end_ms: 2300, speed: 0.5 },
  ];
  const events = [0, 100, 499, 500, 699, 700, 1300, 1600, 2000, 2300]
    .map(source_ms => ({ type: 'click', source_ms, position: { x: 20, y: 20 } }));
  const timeline = timelineFor(clips, events);
  const expected = [null, 0, 399, null, null, 400, 700, null, 800, null];
  assert.deepEqual(timeline.mappedEvents.map(event => event.story_ms), expected);
  for (let i = 0; i < events.length; i++) {
    assert.equal(sourceTimeToStory(timeline, events[i].source_ms), expected[i]);
  }
  for (const [story, source, index, speed, elapsed, span] of [
    [0, 100, 0, 1, 0, 0], [399, 499, 0, 1, 0, 0],
    [400, 700, 1, 2, 0, 900], [550, 1000, 1, 2, 300, 900],
    [700, 1300, 2, 3, 600, 900], [800, 2000, 3, 0.5, 0, 0],
    [1400, 2300, 3, 0.5, 0, 0],
  ]) {
    assert.deepEqual(storyTimeToSource(timeline, story), {
      source_ms: source, clipIndex: index, speed,
      fastForwardElapsedSourceMs: elapsed, fastForwardSpanSourceMs: span,
    });
  }
});

test('lookups keep invalid-time and terminal-epsilon behavior', () => {
  const timeline = timelineFor([{ start_ms: 100, end_ms: 500, speed: 1 }]);
  for (const value of [-1, NaN, Infinity, '100', null]) {
    assert.equal(sourceTimeToStory(timeline, value), null);
    assert.equal(storyTimeToSource(timeline, value), null);
  }
  assert.equal(storyTimeToSource(timeline, 400 + 5e-7).source_ms, 500);
  assert.equal(storyTimeToSource(timeline, 400 + 2e-6), null);
  assert.equal(sourceTimeToStory(timeline, 500), null);
});

test('a late timestamp does not scan thousands of unrelated clips', () => {
  const count = 4096;
  const timeline = timelineFor(Array.from({ length: count }, (_, i) => ({
    start_ms: i * 200, end_ms: i * 200 + 100, speed: 1,
  })));
  let reads = 0;
  timeline.segments = new Proxy(timeline.segments, {
    get(target, key, receiver) {
      if (typeof key === 'string' && /^\d+$/.test(key)) reads++;
      return Reflect.get(target, key, receiver);
    },
  });
  assert.equal(sourceTimeToStory(timeline, 4095 * 200 + 50), 4095 * 100 + 50);
  assert.ok(reads <= 64, `source lookup read ${reads} segments`);
  reads = 0;
  assert.equal(storyTimeToSource(timeline, 4095 * 100 + 50).source_ms, 4095 * 200 + 50);
  assert.ok(reads <= 64, `story lookup read ${reads} segments`);
});
