import { GoogleGenAI, InteractionWebRTCTransport } from '@google/genai';
import { summarizeElements } from '../src/diagram-engine.mjs';
import { createToolRunner, describeBoard, describeFocus, silentNote } from './tool-calls.mjs';
import { createCaptions } from '../src/captions.mjs';
import { matchNames } from '../src/name-match.mjs';
import { createCaptionLine, createVoiceState } from '../src/voice-state.mjs';
import { createVoiceMeter } from './voice-meter.mjs';
import { createTourGuide } from './tour-guide.mjs';
import { createTourRecorder } from './tour-recorder.mjs';

const NOTE_DEBOUNCE_MS = 200;
const VISION_DEBOUNCE_MS = 450;
const VISION_MIN_INTERVAL_MS = 1050;
const VISION_ANIM_RETRY_MS = 220;
const VISION_MAX_ANIM_RETRIES = 15; // longer than the longest drawing, so Gemini never sees half a diagram
const DOCK_GAP_PX = 14;
const DRAWING_FLASH_MS = 900;
const MAX_RECONNECT_ATTEMPTS = 3;
const STOP_COMPLETE_TIMEOUT_MS = 1500;
const VOICE_PREF = 'excaliflow_live_voice_enabled';
const WORKSPACE_STORAGE_KEY = 'excaliflow_live_workspace_v1';
const LEGACY_BOARD_STORAGE_KEY = 'excaliflow_live_board_v1';

const els = {
  canvasFrame: document.getElementById('canvasFrame'),
  apiKeyBanner: document.getElementById('apiKeyBanner'),
  dismissSetupBtn: document.getElementById('dismissSetupBtn'),
  errorBanner: document.getElementById('errorBanner'),
  errorBannerText: document.getElementById('errorBannerText'),
  dismissErrorBtn: document.getElementById('dismissErrorBtn'),
  emptyHint: document.getElementById('emptyHint'),
  helpBtn: document.getElementById('helpBtn'),
  closeHelpBtn: document.getElementById('closeHelpBtn'),
  helpPopover: document.getElementById('helpPopover'),
  voiceDock: document.getElementById('voiceDock'),
  voicePill: document.getElementById('voicePill'),
  talkBtn: document.getElementById('talkBtn'),
  talkBtnText: document.getElementById('talkBtnText'),
  talkDot: document.getElementById('talkDot'),
  micIcon: document.getElementById('micIcon'),
  liveControls: document.getElementById('liveControls'),
  voiceMeter: document.getElementById('voiceMeter'),
  voiceState: document.getElementById('voiceState'),
  captionLine: document.getElementById('captionLine'),
  captionText: document.getElementById('captionText'),
  sessionTimer: document.getElementById('sessionTimer'),
  muteBtn: document.getElementById('muteBtn'),
  muteOnIcon: document.getElementById('muteOnIcon'),
  muteOffIcon: document.getElementById('muteOffIcon'),
  endBtn: document.getElementById('endBtn'),
  remoteAudio: document.getElementById('remoteAudio')
};

const captions = createCaptions();
const voice = createVoiceState();
const captionLine = createCaptionLine();
const meter = createVoiceMeter(els.voiceMeter);
const state = {
  noteTimer: null,
  sentNotes: {},
  voiceEnabled: false,
  hasApiKey: false,
  excaliflowFound: true,
  elementCount: 0,
  sessionActive: false,
  sessionConnecting: false,
  stopping: false,
  sessionGen: 0,
  muted: false,
  startedAt: 0,
  timerInterval: null,
  barTimer: null,
  drawingTimer: null,
  penBusy: false,
  actionCount: 0,
  lastCaption: '',
  heard: null,
  visionTimer: null,
  persistTimer: null,
  lastVisionSentAt: 0,
  pendingAllowEmptyVision: false,
  micStream: null,
  activeSession: null,
  activeTransport: null,
  activeInteractionId: null,
  restoredFromStorage: false
};

function getBridge() {
  try {
    return els.canvasFrame?.contentWindow?.__excaliflowLive || null;
  } catch {
    return null;
  }
}

const guide = createTourGuide({
  getBridge,
  send: text => void state.activeSession?.send(text).catch(() => {}),
  say: showAction,
  film: createTourRecorder({
    canvases: () => getBridge()?.getLayers?.() || { layers: [] },
    speaker: () => els.remoteAudio.srcObject,
    caption: () => {
      const line = guide.active ? captionLine.current() : null;
      return line?.source === 'model' ? line.text : '';
    }
  })
});

function showError(msg) {
  if (!msg) {
    els.errorBanner.classList.add('hidden');
    return;
  }
  els.errorBannerText.textContent = msg;
  els.errorBanner.classList.remove('hidden');
}

function formatActionSummary(raw) {
  const parts = String(raw || '')
    .split(' · ')
    .map(s => s.trim())
    .filter(Boolean);
  if (parts.length <= 2) return parts.join(' · ') || 'Updated board';
  return `${parts.slice(0, 2).join(' · ')} (+${parts.length - 2} more)`;
}

const STATE_WORDS = {
  listening: 'Listening',
  thinking: 'Thinking',
  drawing: 'Drawing',
  talking: 'Gemini',
  muted: 'Muted',
  reconnecting: 'Reconnecting'
};

function tipFor(voiceState) {
  if (voiceState === 'muted') return 'Gemini can’t hear you';
  if (voiceState === 'reconnecting') return 'One moment';
  const hint = guide.hint();
  if (hint) return hint;
  return state.elementCount > 0 ? 'Say what to change' : 'Say “Draw a RAG pipeline”';
}

/** Shows what Gemini is doing and one line of words. Cheap enough to run often: only touches what changed. */
function renderBar() {
  if (!state.sessionActive) return;
  const now = voice.state();
  if (els.voicePill.dataset.state !== now) els.voicePill.dataset.state = now;
  const word = guide.label && now !== 'reconnecting' ? guide.label : STATE_WORDS[now];
  if (els.voiceState.textContent !== word) els.voiceState.textContent = word;
  const line = now === 'reconnecting' || now === 'muted' ? null : captionLine.current();
  const text = line?.text || tipFor(now);
  if (els.captionText.textContent === text) return;
  els.captionText.textContent = text;
  els.captionLine.classList.toggle('tip', !line);
  els.captionLine.classList.toggle('done', line?.source === 'action');
  els.captionLine.classList.toggle('long', els.captionText.offsetWidth > els.captionLine.clientWidth);
}

/** What Gemini just did, as the caption. */
function showAction(text) {
  captionLine.set({ id: `action-${++state.actionCount}`, source: 'action', text: formatActionSummary(text) });
  renderBar();
}

/** Drawing lasts as long as the pen is busy, or a moment when there is no pen to watch. */
function showDrawing() {
  voice.drawing(true);
  clearTimeout(state.drawingTimer);
  state.drawingTimer = setTimeout(() => {
    if (!state.penBusy) voice.drawing(false);
    renderBar();
  }, DRAWING_FLASH_MS);
}

/** Lights up boxes as their names are heard. */
function glowNamed(event) {
  if (event.event_type === 'output.transcript.start') {
    if (event.source === 'user') state.heard = { id: event.transcript_id, text: '', glowed: new Set() };
    return;
  }
  const heard = state.heard;
  if (event.event_type !== 'output.transcript.delta' || !heard || heard.id !== event.transcript_id || !event.text) return;
  const sentence = heard.text + event.text;
  if (event.transcription_type !== 'interim') heard.text = sentence;
  const bridge = getBridge();
  if (!bridge?.isReady()) return;
  const fresh = matchNames(sentence, bridge.getElements()).filter(id => !heard.glowed.has(id));
  if (fresh.length === 0) return;
  for (const id of fresh) heard.glowed.add(id);
  bridge.glow?.(fresh);
}

function hearMic(rms) {
  voice.level(rms);
  guide.micLevel(rms);
}

/** Tells the canvas how much of its bottom edge the bar covers, so diagrams fit above it. */
function reportDock() {
  if (!state.voiceEnabled) return;
  const top = els.voicePill.getBoundingClientRect().top;
  if (top > 0) getBridge()?.setSafeBottom?.(window.innerHeight - top + DOCK_GAP_PX);
}

function setVoiceEnabled(enabled) {
  state.voiceEnabled = enabled;
  els.voiceDock.classList.toggle('hidden', !enabled);
  els.emptyHint.classList.toggle('hidden', !enabled);
  getBridge()?.setVoiceEnabled(enabled);
  if (!enabled) {
    setHelpOpen(false);
    els.apiKeyBanner.classList.add('hidden');
    showError('');
    if (state.sessionActive || state.sessionConnecting) void stopSession();
  }
  reportDock();
}

function setHelpOpen(open) {
  els.helpPopover.classList.toggle('hidden', !open);
  els.helpBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  syncEmptyHint();
}

function applyTheme(isDark) {
  document.body.classList.toggle('theme-dark', Boolean(isDark));
  document.body.classList.toggle('theme-light', !isDark);
}

function syncEmptyHint() {
  const helpOpen = !els.helpPopover.classList.contains('hidden');
  const hide = state.sessionActive || state.sessionConnecting || state.elementCount > 0 || helpOpen;
  els.emptyHint.classList.toggle('fade', hide);
}

function syncMuteUi() {
  els.muteBtn.classList.toggle('muted', state.muted);
  els.muteOnIcon.classList.toggle('hidden', state.muted);
  els.muteOffIcon.classList.toggle('hidden', !state.muted);
  const label = state.muted ? 'Unmute microphone' : 'Mute microphone';
  els.muteBtn.title = label;
  els.muteBtn.setAttribute('aria-label', label);
  els.muteBtn.setAttribute('aria-pressed', state.muted ? 'true' : 'false');
}

function formatDuration(ms) {
  const sec = Math.max(0, Math.floor(ms / 1000));
  const mm = String(Math.floor(sec / 60)).padStart(2, '0');
  const ss = String(sec % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

function humanizeStartError(err) {
  console.error('[excaliflow-live] start error:', err);
  const name = err?.name || '';
  const msg = String(err?.message || '');
  const port = window.location.port || '4188';
  if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
    return 'Microphone access was blocked. Allow microphone permission in your browser site settings and click Talk & Sketch again.';
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
    return 'No microphone was found. Connect a microphone and try again.';
  }
  if (name === 'NotReadableError' || name === 'TrackStartError') {
    return 'Your microphone is in use by another app. Close the other app and try again.';
  }
  if (/secure context|mediaDevices/i.test(msg)) {
    return `Microphone access requires http://127.0.0.1:${port} or http://localhost:${port} (not a plain LAN IP).`;
  }
  if (/GEMINI_API_KEY/i.test(msg)) {
    return 'GEMINI_API_KEY is missing. Add it to .env and restart the server.';
  }
  if (/\b503\b|unavailable|overloaded/i.test(msg)) {
    return 'Gemini Live is temporarily unavailable. Please try again in a moment.';
  }
  if (/quota|429|resource_exhausted/i.test(msg)) {
    return 'Gemini API quota reached. Please wait a moment and try again.';
  }
  if (/api.?key|permission|unauthenticated|401|403/i.test(msg)) {
    return 'Authentication failed. Check your GEMINI_API_KEY and access to gemini-live-1.';
  }
  if (/not.?found|404|unsupported.*model/i.test(msg)) {
    return 'Configured Live model was not found. Ensure EXCALIFLOW_LIVE_MODEL=gemini-live-1 and your key has Live API access.';
  }
  if (/timeout|timed out/i.test(msg)) {
    return 'Connection timed out while joining the voice session. Check your network and try again.';
  }
  return msg ? `Could not start voice session: ${msg.slice(0, 140)}` : 'Could not start voice session.';
}

function humanizeLiveError(rawErr) {
  console.error('[excaliflow-live] live error:', rawErr);
  const msg = rawErr?.message || (typeof rawErr === 'string' ? rawErr : '');
  if (/refresh session token|unknown or expired interactionId/i.test(msg)) {
    return 'Voice session expired. Click Talk & Sketch to start a new session.';
  }
  if (/\b503\b|unavailable|overloaded/i.test(msg)) {
    return 'Gemini Live is temporarily unavailable. Please try again in a moment.';
  }
  if (/quota|429|resource_exhausted/i.test(msg)) {
    return 'Gemini API quota reached. Please wait a moment and try again.';
  }
  if (/auth.?token|unauthenticated|api.?key|permission|401|403/i.test(msg)) {
    return 'Voice session authentication failed. Check GEMINI_API_KEY and model access.';
  }
  return msg ? `Voice session error: ${msg.slice(0, 140)}` : 'Voice session encountered an error.';
}

function renderCaptions(rows) {
  const row = rows.at(-1);
  if (!row) return;
  // Only new words count: an old line must not come back over what was just done.
  const key = `${row.id}|${row.text}`;
  if (key !== state.lastCaption) {
    state.lastCaption = key;
    captionLine.set(row);
  }
}

function persistBoardNow() {
  clearTimeout(state.persistTimer);
  state.persistTimer = null;
  const bridge = getBridge();
  if (!bridge?.isReady()) return;
  try {
    const ws = bridge.getWorkspace?.();
    if (!ws) return;
    const hasAnyElements = Array.isArray(ws.tabs)
      ? ws.tabs.some(t => Array.isArray(t?.elements) && t.elements.length > 0)
      : Array.isArray(ws.elements) && ws.elements.length > 0;
    if (!hasAnyElements) {
      localStorage.removeItem(WORKSPACE_STORAGE_KEY);
      localStorage.removeItem(LEGACY_BOARD_STORAGE_KEY);
    } else {
      localStorage.setItem(WORKSPACE_STORAGE_KEY, JSON.stringify(ws));
    }
  } catch {}
}

function scheduleBoardPersist() {
  clearTimeout(state.persistTimer);
  state.persistTimer = setTimeout(persistBoardNow, 350);
}

function restorePersistedBoard(bridge) {
  if (state.restoredFromStorage || !bridge?.isReady()) return;
  state.restoredFromStorage = true;
  if ((bridge.getElementCount?.() || 0) > 0) return;
  try {
    const raw = localStorage.getItem(WORKSPACE_STORAGE_KEY) || localStorage.getItem(LEGACY_BOARD_STORAGE_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    if (bridge.restoreWorkspace?.(saved)) {
      state.elementCount = bridge.getElementCount?.() || 0;
      applyTheme(Boolean(bridge.isDarkTheme?.()));
      syncEmptyHint();
    }
  } catch {}
}

async function sendCanvasSnapshot(force = false, animRetry = 0) {
  const session = state.activeSession;
  const bridge = getBridge();
  if (!session || !state.sessionActive || !bridge?.isReady()) return;

  if (!force && bridge.isAnimating?.() && animRetry < VISION_MAX_ANIM_RETRIES) {
    clearTimeout(state.visionTimer);
    state.visionTimer = setTimeout(() => {
      void sendCanvasSnapshot(false, animRetry + 1);
    }, VISION_ANIM_RETRY_MS);
    return;
  }

  const now = Date.now();
  const elapsed = now - state.lastVisionSentAt;
  if (!force && elapsed < VISION_MIN_INTERVAL_MS) {
    clearTimeout(state.visionTimer);
    state.visionTimer = setTimeout(() => {
      void sendCanvasSnapshot(false, 0);
    }, VISION_MIN_INTERVAL_MS - elapsed + 20);
    return;
  }

  const allowEmpty = state.pendingAllowEmptyVision;
  state.pendingAllowEmptyVision = false;
  const b64 = bridge.captureJpegBase64?.(800, 450, 0.72, { allowEmpty });
  if (!b64) return;

  state.lastVisionSentAt = Date.now();
  try {
    await session.send({
      event_type: 'input.video.append',
      mime_type: 'image/jpeg',
      data: b64
    });
  } catch {}
}

function scheduleCanvasSnapshot({ allowEmpty = false } = {}) {
  if (!state.sessionActive || !state.activeSession) return;
  if (allowEmpty) state.pendingAllowEmptyVision = true;
  clearTimeout(state.visionTimer);
  state.visionTimer = setTimeout(() => {
    void sendCanvasSnapshot(false, 0);
  }, VISION_DEBOUNCE_MS);
}

/** Keeps Gemini's idea of the board current without making it speak. Sends only what changed. */
async function sendBoardNotes() {
  clearTimeout(state.noteTimer);
  const session = state.activeSession;
  const bridge = getBridge();
  if (!session || !state.sessionActive || !bridge?.isReady()) return;
  const notes = { board: describeBoard(bridge), focus: describeFocus(bridge) };
  for (const kind of ['board', 'focus']) {
    if (state.sentNotes[kind] === notes[kind]) continue;
    state.sentNotes[kind] = notes[kind];
    try {
      await session.send(silentNote(notes[kind]));
    } catch {
      state.sentNotes[kind] = null;
    }
  }
}

function scheduleBoardNotes() {
  if (!state.sessionActive) return;
  clearTimeout(state.noteTimer);
  state.noteTimer = setTimeout(() => void sendBoardNotes(), NOTE_DEBOUNCE_MS);
}

const toolRunner = createToolRunner();

function handleToolCall(event) {
  const outcome = toolRunner.run(event, { bridge: getBridge(), say: showAction, tour: guide });
  if (!outcome.is_error && !outcome.result?.repeat && event.name !== 'walk_through') showDrawing();
  state.elementCount = getBridge()?.getElementCount?.() ?? state.elementCount;
  syncEmptyHint();
  scheduleBoardPersist();
  // The result already describes the board, so don't send it again as a note.
  if (outcome.result?.board) state.sentNotes.board = outcome.result.board;
  return outcome;
}

async function refreshAuthToken(interactionId) {
  const resp = await fetch('/api/live/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ interactionId })
  });
  const data = await resp.json();
  if (!resp.ok || !data.authToken) {
    throw new Error(data?.error || 'Failed to refresh session token');
  }
  return data.authToken;
}

function cancelInteractionQuietly(interactionId, { keepalive = false } = {}) {
  if (!interactionId) return Promise.resolve();
  return fetch('/api/live/cancel', {
    method: 'POST',
    keepalive,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ interactionId })
  }).catch(() => {});
}

function stopStreamTracks(stream) {
  if (!stream) return;
  for (const track of stream.getTracks()) {
    try { track.stop(); } catch {}
  }
}

function releaseLocalMediaAndAudio() {
  stopStreamTracks(state.micStream);
  state.micStream = null;
  try {
    els.remoteAudio.pause?.();
    els.remoteAudio.srcObject = null;
  } catch {}
}

async function runEventLoop(gen, interactionId, initialToken, initialSession, transport) {
  let token = initialToken;
  let session = initialSession;
  let consecutiveReconnects = 0;

  while (!state.stopping && gen === state.sessionGen) {
    let reconnect = false;
    for await (const event of session.receive()) {
      if (state.stopping || gen !== state.sessionGen) return;
      const et = event?.event_type;
      if (!et) continue;
      voice.event(event);
      guide.event(event);

      if (
        et === 'output.transcript.start' ||
        et === 'output.transcript.delta' ||
        et === 'output.transcript.stop'
      ) {
        consecutiveReconnects = 0;
        const rows = captions.handleEvent(event);
        renderCaptions(rows);
        glowNamed(event);
      } else if (et === 'output.interrupted') {
        captions.markInterrupted();
        toolRunner.newTurn();
      } else if (et === 'interaction.status_update') {
        if (event.status === 'idle') toolRunner.newTurn();
      } else if (et === 'function_call') {
        consecutiveReconnects = 0;
        const outcome = handleToolCall(event);
        await session.send({
          event_type: 'function_result',
          call_id: event.call_id,
          name: event.name,
          is_error: outcome.is_error,
          result: outcome.result
        });
      } else if (et === 'interaction.requires_reconnection') {
        reconnect = true;
        state.activeSession = null;
        session.detach?.();
        consecutiveReconnects++;
        if (consecutiveReconnects > MAX_RECONNECT_ATTEMPTS) {
          throw new Error('Lost voice connection after multiple reconnect attempts.');
        }
        voice.reconnecting(true);
        renderBar();
        token = await refreshAuthToken(interactionId);
        break;
      } else if (et === 'interaction.completed') {
        state.activeInteractionId = null;
        state.activeSession = null;
        try { session.detach?.(); } catch {}
        return;
      } else if (et === 'error') {
        showError(humanizeLiveError(event.error));
      }
      renderBar();
    }

    if (!reconnect || state.stopping || gen !== state.sessionGen) break;
    await new Promise(r => setTimeout(r, Math.min(2000, consecutiveReconnects * 400)));
    if (state.stopping || gen !== state.sessionGen) break;

    const clientAi = new GoogleGenAI({ apiKey: token, apiVersion: 'v1beta' });
    session = await clientAi.interactions.connect(
      interactionId,
      { transport, api_version: 'v1beta' },
      { timeout_ms: 20_000 }
    );
    if (state.stopping || gen !== state.sessionGen) {
      session.detach?.();
      return;
    }
    state.activeSession = session;
    voice.reconnecting(false);
    renderBar();
  }
}

function setUiMode(mode) {
  if (mode === 'idle') {
    els.voicePill.className = 'voice-pill idle';
    els.talkBtn.classList.remove('hidden');
    els.talkBtn.disabled = !state.excaliflowFound;
    els.talkBtnText.textContent = state.hasApiKey ? 'Talk & Sketch' : 'Set up voice';
    els.talkDot.classList.add('hidden');
    els.micIcon.classList.remove('hidden');
    els.helpBtn.classList.remove('hidden');
    els.liveControls.classList.add('hidden');
  } else if (mode === 'connecting') {
    els.voicePill.className = 'voice-pill connecting';
    els.talkBtn.classList.remove('hidden');
    els.talkBtn.disabled = true;
    els.talkBtnText.textContent = 'Connecting…';
    els.talkDot.classList.remove('hidden');
    els.micIcon.classList.add('hidden');
    els.helpBtn.classList.remove('hidden');
    els.liveControls.classList.add('hidden');
  } else {
    els.voicePill.className = 'voice-pill live';
    els.talkBtn.classList.add('hidden');
    els.helpBtn.classList.remove('hidden');
    els.liveControls.classList.remove('hidden');
    syncMuteUi();
  }
  syncEmptyHint();
  reportDock();
}

async function startSession() {
  if (!state.voiceEnabled || state.stopping || state.sessionActive || state.sessionConnecting) return;
  showError('');

  if (!state.hasApiKey) {
    els.apiKeyBanner.classList.remove('hidden');
    return;
  }
  if (!state.excaliflowFound) {
    showError('ExcaliFlow canvas file is missing (../../advanced_llm_apps/excaliflow/index.html). Clone the full repository and restart.');
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    showError(humanizeStartError(new Error('mediaDevices unavailable in non-secure context')));
    return;
  }

  try {
    els.remoteAudio.muted = false;
    els.remoteAudio.play?.().catch(() => {});
  } catch {}

  const bridge = getBridge();
  if (!bridge || !bridge.isReady()) {
    showError('Canvas is still loading. Try again in a second.');
    return;
  }

  const gen = ++state.sessionGen;
  state.sessionConnecting = true;
  state.stopping = false;
  setUiMode('connecting');

  try {
    const initialElements = bridge.getElements();
    const initialDiagramSummary = summarizeElements(initialElements);
    const studioState = bridge.getStudioState?.() || null;

    const [micStream, sessionMeta] = await Promise.all([
      navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true
        },
        video: false
      }).then(stream => {
        // Off may be pressed while the permission prompt or session request is pending.
        if (gen !== state.sessionGen) stopStreamTracks(stream);
        else state.micStream = stream;
        return stream;
      }),
      fetch('/api/live/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          thinkingLevel: 'minimal',
          initialDiagramSummary,
          studioState
        })
      }).then(async resp => {
        const data = await resp.json();
        if (!resp.ok) throw new Error(data?.error || `Session HTTP ${resp.status}`);
        if (gen !== state.sessionGen) void cancelInteractionQuietly(data.interactionId);
        else state.activeInteractionId = data.interactionId;
        return data;
      })
    ]);

    if (gen !== state.sessionGen) return;
    const transport = new InteractionWebRTCTransport({
      mediaStream: micStream,
      audioElement: els.remoteAudio
    });
    state.activeTransport = transport;

    const clientAi = new GoogleGenAI({ apiKey: sessionMeta.authToken, apiVersion: 'v1beta' });
    const session = await clientAi.interactions.connect(
      sessionMeta.interactionId,
      { transport, api_version: 'v1beta' },
      { timeout_ms: 20_000 }
    );
    if (gen !== state.sessionGen || state.stopping) {
      session.detach?.();
      try { transport.close?.(); } catch {}
      return;
    }

    state.activeSession = session;

    state.sessionActive = true;
    state.sessionConnecting = false;
    state.muted = false;
    state.startedAt = Date.now();
    captions.reset();
    captionLine.clear();
    voice.reset();
    state.lastCaption = '';
    state.heard = null;
    els.sessionTimer.textContent = '00:00';
    setUiMode('live');
    renderBar();
    meter.start({ mic: micStream, speaker: () => els.remoteAudio.srcObject, state: voice.state, onLevel: hearMic, onSpeaker: guide.speakerLevel });
    state.barTimer = setInterval(() => {
      guide.tick();
      renderBar();
    }, 100);

    state.timerInterval = setInterval(() => {
      els.sessionTimer.textContent = formatDuration(Date.now() - state.startedAt);
    }, 500);

    const hasBoard = initialDiagramSummary.nodeCount > 0;
    if (hasBoard) {
      state.sentNotes = {};
      await sendBoardNotes();
      if (gen !== state.sessionGen) return;
      await sendCanvasSnapshot(true);
      if (gen !== state.sessionGen) return;
    }
    void session
      .send(
        hasBoard
          ? 'Give a quick 5-word hello and mention you see my board.'
          : 'Give a quick 5-word hello and ask what we are sketching.'
      )
      .catch(() => {});

    void runEventLoop(gen, sessionMeta.interactionId, sessionMeta.authToken, session, transport)
      .catch(err => {
        if (!state.stopping && gen === state.sessionGen) {
          showError(humanizeLiveError(err));
        }
      })
      .finally(() => {
        if (!state.stopping && gen === state.sessionGen) {
          void stopSession();
        }
      });
  } catch (err) {
    if (gen !== state.sessionGen) return;
    showError(humanizeStartError(err));
    await stopSession();
  }
}

async function stopSession() {
  if (state.stopping) return;
  state.stopping = true;
  state.sessionGen++;
  releaseLocalMediaAndAudio();

  clearInterval(state.timerInterval);
  clearInterval(state.barTimer);
  clearTimeout(state.drawingTimer);
  clearTimeout(state.visionTimer);
  clearTimeout(state.noteTimer);
  state.sentNotes = {};
  state.timerInterval = null;
  state.visionTimer = null;
  meter.stop();
  guide.stop();

  const session = state.activeSession;
  const transport = state.activeTransport;
  const interactionId = state.activeInteractionId;
  state.activeSession = null;
  state.activeTransport = null;
  state.activeInteractionId = null;

  try {
    let completedCleanly = false;
    if (session) {
      completedCleanly = await Promise.race([
        Promise.resolve(session.complete?.())
          .then(() => true)
          .catch(() => false),
        new Promise(r => setTimeout(() => r(false), STOP_COMPLETE_TIMEOUT_MS))
      ]);
      if (completedCleanly) {
        // Allow outbound DataChannel frame a brief tick to flush before tearing down WebRTC
        await new Promise(r => setTimeout(r, 80));
      }
      try { session.detach?.(); } catch {}
    }
    if (!completedCleanly && interactionId) {
      void cancelInteractionQuietly(interactionId);
    }
    try { transport?.close?.(); } catch {}
  } finally {
    state.sessionActive = false;
    state.sessionConnecting = false;
    state.muted = false;
    setUiMode('idle');
    state.stopping = false;
  }
}

function syncFromBridge() {
  const b = getBridge();
  if (!b || !b.isReady()) return;
  b.setVoiceEnabled(state.voiceEnabled);
  applyTheme(Boolean(b.isDarkTheme()));
  state.elementCount = typeof b.getElementCount === 'function' ? b.getElementCount() : 0;
  reportDock();
  restorePersistedBoard(b);
  syncEmptyHint();
}

async function init() {
  // Register all DOM & iframe listeners synchronously before fetching /api/config
  els.talkBtn.disabled = true;

  window.addEventListener('message', ev => {
    if (ev.origin !== window.location.origin || ev.source !== els.canvasFrame.contentWindow) return;
    if (ev.data?.source !== 'excaliflow-live-canvas') return;

    if (ev.data.type === 'CANVAS_READY') {
      syncFromBridge();
    } else if (ev.data.type === 'TOGGLE_VOICE') {
      setVoiceEnabled(!state.voiceEnabled);
      try { localStorage.setItem(VOICE_PREF, String(state.voiceEnabled)); } catch {}
    } else if (ev.data.type === 'CANVAS_CHANGED') {
      state.elementCount = Number(ev.data.elementCount) || 0;
      syncEmptyHint();
      guide.boardChanged();
      scheduleBoardPersist();
      scheduleCanvasSnapshot({ allowEmpty: state.elementCount === 0 });
      scheduleBoardNotes();
    } else if (ev.data.type === 'PEN') {
      state.penBusy = Boolean(ev.data.busy);
      if (state.sessionActive) voice.drawing(state.penBusy);
      renderBar();
    } else if (ev.data.type === 'TOUCHED') {
      guide.touched();
      renderBar();
    } else if (ev.data.type === 'FOCUS_CHANGED') {
      scheduleBoardNotes();
    } else if (ev.data.type === 'THEME_CHANGED') {
      applyTheme(Boolean(ev.data.isDark));
      scheduleBoardPersist();
      scheduleCanvasSnapshot();
    } else if (ev.data.type === 'STUDIO_CHANGED') {
      scheduleBoardPersist();
      scheduleCanvasSnapshot();
    }
  });

  els.canvasFrame.addEventListener('load', () => {
    setTimeout(syncFromBridge, 120);
  });
  syncFromBridge();

  new ResizeObserver(reportDock).observe(els.voicePill);
  window.addEventListener('resize', reportDock);

  els.talkBtn.addEventListener('click', () => void startSession());
  els.endBtn.addEventListener('click', () => void stopSession());
  els.helpBtn.addEventListener('click', () => {
    setHelpOpen(els.helpPopover.classList.contains('hidden'));
  });
  els.closeHelpBtn.addEventListener('click', () => setHelpOpen(false));
  document.addEventListener('click', ev => {
    if (
      !els.helpPopover.classList.contains('hidden') &&
      !els.helpPopover.contains(ev.target) &&
      ev.target !== els.helpBtn
    ) {
      setHelpOpen(false);
    }
  });
  document.addEventListener('keydown', ev => {
    if (ev.key === 'Escape' && !els.helpPopover.classList.contains('hidden')) {
      setHelpOpen(false);
    }
  });
  // Clicking inside the full-viewport canvas iframe blurs the parent window — close help popover cleanly
  window.addEventListener('blur', () => {
    if (!els.helpPopover.classList.contains('hidden')) {
      setHelpOpen(false);
    }
  });

  els.muteBtn.addEventListener('click', () => {
    if (!state.activeSession && !state.micStream) return;
    state.muted = !state.muted;
    if (state.micStream) {
      for (const track of state.micStream.getAudioTracks()) {
        track.enabled = !state.muted;
      }
    }
    state.activeTransport?.setAudioEnabled?.(!state.muted);
    voice.muted(state.muted);
    syncMuteUi();
    renderBar();
  });
  els.dismissSetupBtn.addEventListener('click', () => {
    els.apiKeyBanner.classList.add('hidden');
    els.talkBtn.focus();
  });
  els.dismissErrorBtn.addEventListener('click', () => showError(''));

  const cleanup = () => {
    state.sessionGen++;
    persistBoardNow();
    const session = state.activeSession;
    const transport = state.activeTransport;
    const interactionId = state.activeInteractionId;
    state.activeSession = null;
    state.activeTransport = null;
    state.activeInteractionId = null;
    if (session) {
      try { void session.complete?.(); } catch {}
      try { session.detach?.(); } catch {}
    }
    if (interactionId) {
      void cancelInteractionQuietly(interactionId, { keepalive: true });
    }
    try { transport?.close?.(); } catch {}
    releaseLocalMediaAndAudio();
  };
  window.addEventListener('beforeunload', cleanup);
  window.addEventListener('pagehide', cleanup);

  try {
    const resp = await fetch('/api/config');
    if (!resp.ok) throw new Error('Voice configuration unavailable');
    const cfg = await resp.json();
    state.hasApiKey = Boolean(cfg.hasApiKey);
    state.excaliflowFound = cfg.excaliflowFound !== false;
    let enabled = state.hasApiKey;
    try {
      const saved = localStorage.getItem(VOICE_PREF);
      if (saved !== null) enabled = saved === 'true';
    } catch {}
    setVoiceEnabled(enabled);
    if (!state.hasApiKey) {
      els.emptyHint.textContent = 'Draw by hand or add voice control';
    }
    if (!state.excaliflowFound) {
      showError('ExcaliFlow canvas file not found (../../advanced_llm_apps/excaliflow/index.html). Clone the full repository and restart.');
    } else if (cfg.restartNeeded !== false) {
      // Servers from before this check don't send the field at all.
      showError('The server is still running an older version, so diagrams may look wrong. Stop it, run "npm start" again and reload this page.');
    }
  } catch {
    showError('Could not load voice settings. Refresh the page to try again.');
    return;
  }
  setUiMode('idle');
}

void init();
