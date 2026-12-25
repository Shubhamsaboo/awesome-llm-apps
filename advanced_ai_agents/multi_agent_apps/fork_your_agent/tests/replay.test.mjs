import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { LABEL, finishedAt, stepAt, title, wakeSeconds } from '../static/replay.mjs';

const run = JSON.parse(readFileSync(new URL('../recordings/sample.json', import.meta.url)));

test('steps follow the playhead', () => {
  const events = [{ t: 1, who: 'a', step: 'waking' }, { t: 2, who: 'a', step: 'awake' }];
  assert.equal(stepAt(events, 'a', 0.5), null);
  assert.equal(stepAt(events, 'a', 1), 'waking');
  assert.equal(stepAt(events, 'a', 9), 'awake');
  assert.equal(wakeSeconds(events, 'a'), 1);
});

test('the recording ends with a result for every fork', () => {
  for (const { name, passed } of run.branches) {
    assert.equal(stepAt(run.events, name, finishedAt(run.events)), passed ? 'passed' : 'failed');
  }
  for (const { step } of run.events) assert.ok(LABEL[step], step);
});

test('names read as words', () => assert.equal(title('last-pays-extra'), 'Last pays extra'));
