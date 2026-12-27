// What the voice bar says: listening, thinking, drawing, talking or muted, and which single line of
// words it shows. Gemini does not report the end of your sentence until it answers, about a second
// later, so "thinking" starts when the microphone goes quiet.

const QUIET_MS = 250;
const THINKING_LIMIT_MS = 9000;
const DRAWING_LIMIT_MS = 8000;
const VOICE_LEVEL = 0.02;

export function createVoiceState({ now = () => performance.now() } = {}) {
  let userWords; // id of the transcript that carries your words
  let hearing; // between "someone is speaking" and their words arriving
  let loudest;
  let lastVoiceAt;
  let thinkingSince;
  let talking;
  let drawingSince;
  let muted;
  let reconnecting;

  const api = {
    reset() {
      hearing = false;
      loudest = 0;
      lastVoiceAt = null;
      thinkingSince = null;
      talking = false;
      drawingSince = null;
      muted = false;
      reconnecting = false;
    },
    event(ev) {
      const type = ev?.event_type;
      const source = ev?.source;
      if (type === 'output.transcript.start' && source === 'user') {
        hearing = true;
        userWords = ev.transcript_id;
        loudest = 0;
        lastVoiceAt = null;
        thinkingSince = null;
      } else if (type === 'function_call') {
        hearing = false;
        thinkingSince = now();
      } else if (type === 'output.transcript.stop' && hearing && ev.transcript_id === userWords) {
        hearing = false;
        thinkingSince ??= now();
      } else if (type === 'output.audio.start' || (type === 'output.transcript.start' && source === 'model')) {
        talking = true;
        thinkingSince = null;
      } else if (type === 'output.audio.stop') {
        talking = false;
      } else if (type === 'output.interrupted') {
        talking = false;
        thinkingSince = null;
      } else if (type === 'interaction.status_update' && ev.status === 'idle') {
        talking = false;
        thinkingSince = null;
      }
    },
    /** Microphone loudness (RMS, 0 to 1), as often as it is measured. */
    level(rms) {
      if (!hearing) return;
      loudest = Math.max(loudest, rms);
      if (rms > VOICE_LEVEL && rms > loudest * 0.2) {
        lastVoiceAt = now();
        thinkingSince = null;
      } else if (lastVoiceAt !== null && thinkingSince === null && now() - lastVoiceAt >= QUIET_MS && now() - lastVoiceAt < THINKING_LIMIT_MS) {
        thinkingSince = now();
      }
    },
    drawing(on) {
      drawingSince = on ? now() : null;
    },
    muted(on) {
      muted = Boolean(on);
      if (muted) hearing = false;
    },
    reconnecting(on) {
      reconnecting = Boolean(on);
      hearing = false;
      talking = false;
      thinkingSince = null;
    },
    state() {
      if (reconnecting) return 'reconnecting';
      if (drawingSince !== null && now() - drawingSince < DRAWING_LIMIT_MS) return 'drawing';
      if (talking) return 'talking';
      if (thinkingSince !== null && now() - thinkingSince < THINKING_LIMIT_MS) return 'thinking';
      return muted ? 'muted' : 'listening';
    }
  };
  api.reset();
  return api;
}

// How long a line stays before the next one may replace it.
const HOLD_MS = { user: 850, action: 1200, model: 0 };
const LINE_LIFE_MS = 6000;

/** One line of captions: your words, then what was done, then what Gemini says. */
export function createCaptionLine({ now = () => performance.now() } = {}) {
  let shown = null;
  let queue = [];
  const put = row => {
    shown = { ...row, since: shown?.id === row.id ? shown.since : now(), touched: now() };
  };
  const held = () => shown && now() - shown.since < (HOLD_MS[shown.source] ?? 0);
  return {
    /** row: { id, source: 'user' | 'action' | 'model', text }. The same id again updates that line. */
    set(row) {
      const clean = { id: row.id, source: row.source, text: String(row.text || '').replace(/\s+/g, ' ').trim() };
      if (!clean.text) return;
      if (shown?.id === clean.id) {
        if (shown.text !== clean.text) put(clean);
        return;
      }
      if (clean.source === 'user') {
        queue = [];
        put(clean);
        return;
      }
      const waiting = queue.findIndex(q => q.id === clean.id);
      if (waiting >= 0) queue[waiting] = clean;
      else if (held() || queue.length > 0) queue.push(clean);
      else put(clean);
    },
    current() {
      if (queue.length > 0 && !held()) put(queue.shift());
      if (shown && now() - shown.touched > LINE_LIFE_MS) shown = null;
      return shown && { id: shown.id, source: shown.source, text: shown.text };
    },
    clear() {
      shown = null;
      queue = [];
    }
  };
}
