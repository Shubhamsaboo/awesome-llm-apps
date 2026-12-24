// Turns transcript events into spoken lines, shared by the browser client and offline unit tests.
// The voice bar shows the newest one.

const MAX_LINES = 3;
const MAX_INTERRUPTED_IDS = 64;

export function createCaptions() {
  const openStreams = new Map();
  const interruptedIds = new Set();
  const rows = [];
  let nextRowId = 1;

  function appendText(source, text, transcriptId) {
    const latest = rows.at(-1);
    if (latest && latest.source === source && latest.transcriptId === transcriptId) {
      latest.text += text;
      return;
    }
    const trimmed = text.trimStart();
    if (!trimmed) return;
    rows.push({ id: nextRowId++, source, text: trimmed, transcriptId });
    while (rows.length > MAX_LINES) rows.shift();
  }

  return {
    reset() {
      openStreams.clear();
      interruptedIds.clear();
      rows.length = 0;
    },
    markInterrupted() {
      // Only interrupt model streams so active user barge-in streams are preserved
      for (const [id, stream] of openStreams.entries()) {
        if (stream.source === 'model') {
          openStreams.delete(id);
          if (id !== undefined && id !== null) {
            interruptedIds.add(id);
            if (interruptedIds.size > MAX_INTERRUPTED_IDS) {
              const oldest = interruptedIds.values().next().value;
              interruptedIds.delete(oldest);
            }
          }
        }
      }
    },
    handleEvent(event) {
      if (!event || typeof event !== 'object') return rows.map(r => ({ ...r }));
      const tid = event.transcript_id;
      if (event.event_type === 'output.transcript.start') {
        if (tid !== undefined && tid !== null) interruptedIds.delete(tid);
        openStreams.set(tid, { source: event.source ?? 'model' });
      } else if (
        event.event_type === 'output.transcript.delta' &&
        event.transcription_type !== 'interim' &&
        event.text
      ) {
        if (tid !== undefined && tid !== null && interruptedIds.has(tid)) {
          return rows.map(r => ({ ...r }));
        }
        const stream = openStreams.get(tid);
        const source = stream?.source || event.source;
        if (source) appendText(source, event.text, tid);
      } else if (event.event_type === 'output.transcript.stop') {
        openStreams.delete(tid);
        if (tid !== undefined && tid !== null) interruptedIds.delete(tid);
      }
      return rows.map(r => ({ ...r }));
    }
  };
}
