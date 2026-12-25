// Pure functions, so the replay logic can be tested without a browser.

export const LABEL = {
  booting: 'Booting', awake: 'Awake', testing: 'Running tests', freezing: 'Freezing',
  frozen: 'Frozen', waking: 'Waking', editing: 'Editing split.py', passed: 'All tests pass',
  failed: 'Failed',
};

export function stepAt(events, who, time) {
  let step = null;
  for (const event of events) if (event.who === who && event.t <= time) step = event.step;
  return step;
}

export function wakeSeconds(events, who) {
  const at = step => events.find(e => e.who === who && e.step === step)?.t;
  return at('awake') - at('waking');
}

export function finishedAt(events) {
  return Math.max(...events.map(event => event.t));
}

export function title(name) {
  const words = name.replaceAll('-', ' ');
  return words[0].toUpperCase() + words.slice(1);
}
