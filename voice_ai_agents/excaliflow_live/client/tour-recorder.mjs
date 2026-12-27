// Films a tour: the board as it is on screen, Gemini's voice, and what it says as a subtitle.
// Toolbars are not part of the picture because only the two canvases are filmed.

const FPS = 30;
const VIDEO_BITS = 6_000_000;
const FORMATS = [
  { type: 'video/mp4;codecs=avc1.640028,mp4a.40.2', extension: 'mp4' },
  { type: 'video/webm;codecs=vp9,opus', extension: 'webm' },
  { type: 'video/webm', extension: 'webm' },
  { type: 'video/mp4', extension: 'mp4' }
];

/** Same shape as the canvas, at most 1080p, even numbers because video encoders need them. */
export function frameSize(w, h) {
  const k = Math.min(1, 1920 / Math.max(w, h), 1080 / Math.min(w, h));
  const even = v => 2 * Math.round((v * k) / 2);
  return { width: even(w), height: even(h) };
}

/** At most two lines. While someone is still speaking the newest words matter, so older lines go. */
export function wrapCaption(text, measure, maxWidth) {
  const lines = [];
  for (const word of String(text || '').split(/\s+/).filter(Boolean)) {
    const longer = lines.length > 0 ? `${lines.at(-1)} ${word}` : word;
    if (lines.length > 0 && measure(longer) <= maxWidth) lines[lines.length - 1] = longer;
    else lines.push(word);
  }
  return lines.slice(-2);
}

/**
 * canvases(): { layers: [canvas, ...], background, dark }. speaker(): Gemini's audio stream.
 * caption(): the sentence being spoken, or an empty string.
 */
export function createTourRecorder({ canvases, speaker, caption }) {
  let film = null; // while recording
  let video = null; // { blob, extension }

  function paint() {
    const { canvas, ctx } = film;
    const { layers, background, dark } = canvases();
    const { width: w, height: h } = canvas;
    ctx.fillStyle = background;
    ctx.fillRect(0, 0, w, h);
    for (const layer of layers) if (layer?.width) ctx.drawImage(layer, 0, 0, w, h);
    const size = Math.round(Math.min(w, h) * 0.034);
    ctx.font = `600 ${size}px -apple-system, "Segoe UI", sans-serif`;
    const lines = wrapCaption(caption(), s => ctx.measureText(s).width, Math.min(w * 0.86, size * 32));
    if (lines.length === 0) return;
    const wide = Math.max(...lines.map(l => ctx.measureText(l).width)) + size * 1.6;
    const tall = lines.length * size * 1.35 + size * 0.9;
    const top = h - tall - size * 0.9;
    ctx.fillStyle = dark ? 'rgba(244, 244, 245, 0.92)' : 'rgba(23, 23, 23, 0.86)';
    ctx.beginPath();
    ctx.roundRect((w - wide) / 2, top, wide, tall, size * 0.6);
    ctx.fill();
    ctx.fillStyle = dark ? '#09090b' : '#ffffff';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    lines.forEach((line, i) => ctx.fillText(line, w / 2, top + size * 0.45 + size * 1.35 * (i + 0.5)));
  }

  function roll() {
    clearInterval(film.timer);
    film.timer = setInterval(paint, 1000 / FPS);
  }

  /** A browser can claim a format and still fail to start its encoder, so try the next one then. */
  function record([format, ...others]) {
    const chunks = [];
    const mine = film;
    const recorder = new MediaRecorder(film.stream, { mimeType: format.type, videoBitsPerSecond: VIDEO_BITS });
    Object.assign(film, { recorder, chunks, format });
    recorder.ondataavailable = e => e.data?.size && chunks.push(e.data);
    recorder.onerror = e => {
      if (film !== mine || chunks.length > 0) return;
      console.warn(`[excaliflow-live] cannot film as ${format.type}:`, e.error?.message);
      if (others.length > 0) record(others);
      else release();
    };
    recorder.start(1000);
  }

  function tapVoice(voice, into) {
    // AAC cannot take the 96 kHz some sound cards run at. Firefox only accepts the card's own rate.
    for (const options of [{ sampleRate: 48_000 }, {}]) {
      into.audio = new AudioContext(options);
      try {
        const out = into.audio.createMediaStreamDestination();
        into.audio.createMediaStreamSource(voice).connect(out);
        into.audio.resume().catch(() => {});
        return out.stream.getAudioTracks()[0];
      } catch (err) {
        into.audio.close().catch(() => {});
        if (!options.sampleRate) throw err;
      }
    }
  }

  function release() {
    if (!film) return;
    clearInterval(film.timer);
    for (const t of film.stream.getTracks()) t.stop();
    film.audio?.close().catch(() => {});
    film = null;
  }

  return {
    get ready() { return Boolean(video); },
    /** Never throws: a tour without a video is still a tour. */
    start() {
      this.discard();
      try {
        const formats = FORMATS.filter(f => window.MediaRecorder?.isTypeSupported(f.type));
        const first = canvases().layers[0];
        if (formats.length === 0 || !first?.width) return false;
        const canvas = Object.assign(document.createElement('canvas'), frameSize(first.width, first.height));
        film = { canvas, ctx: canvas.getContext('2d'), stream: canvas.captureStream(FPS) };
        const voice = speaker();
        if (voice?.getAudioTracks().length) film.stream.addTrack(tapVoice(voice, film));
        paint();
        record(formats);
        roll();
        return true;
      } catch (err) {
        console.warn('[excaliflow-live] tour video unavailable:', err);
        release();
        return false;
      }
    },
    pause() {
      if (film?.recorder.state !== 'recording') return;
      film.recorder.pause();
      clearInterval(film.timer);
    },
    resume() {
      if (film?.recorder.state !== 'paused') return;
      film.recorder.resume();
      roll();
    },
    /** Ends the film and keeps it. Resolves to true when there is a video. */
    finish() {
      if (!film) return Promise.resolve(false);
      const { recorder, chunks, format } = film;
      return new Promise(resolve => {
        const done = () => {
          if (chunks.length > 0) video = { blob: new Blob(chunks, { type: format.type.split(';')[0] }), extension: format.extension };
          release();
          resolve(Boolean(video));
        };
        if (recorder.state === 'inactive') return done(); // it broke off on its own
        recorder.onstop = done;
        recorder.stop();
      });
    },
    discard() {
      if (film) {
        film.recorder && (film.recorder.onstop = null);
        try { film.recorder?.stop(); } catch {}
        release();
      }
      video = null;
    },
    /** Downloads the video once. */
    save() {
      if (!video) return false;
      const url = URL.createObjectURL(video.blob);
      Object.assign(document.createElement('a'), { href: url, download: `excaliflow-walkthrough.${video.extension}` }).click();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      return true;
    }
  };
}
