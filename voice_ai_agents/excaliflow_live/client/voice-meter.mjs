// The small moving shape in the voice bar. Listening follows your voice, talking follows Gemini's,
// thinking waits, drawing scribbles. With reduced motion each state keeps its shape but stands still.

const BARS = 5;
const LEVEL_EVERY_MS = 100;

function listen(ctx, stream, samples = 512) {
  const analyser = ctx.createAnalyser();
  analyser.fftSize = samples;
  ctx.createMediaStreamSource(stream).connect(analyser);
  const data = new Float32Array(analyser.fftSize);
  return () => {
    analyser.getFloatTimeDomainData(data);
    let sum = 0;
    for (const v of data) sum += v * v;
    return Math.sqrt(sum / data.length);
  };
}

export function createVoiceMeter(canvas) {
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)');
  let audio = null;
  let frame = null;
  let levelTimer = null;

  function paint(state, level, ms) {
    const ratio = window.devicePixelRatio || 1;
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (!w || !h) return;
    if (canvas.width !== Math.round(w * ratio)) {
      canvas.width = Math.round(w * ratio);
      canvas.height = Math.round(h * ratio);
    }
    const c = canvas.getContext('2d');
    c.setTransform(ratio, 0, 0, ratio, 0, 0);
    c.clearRect(0, 0, w, h);
    c.strokeStyle = c.fillStyle = getComputedStyle(canvas).color;
    c.lineCap = c.lineJoin = 'round';
    const t = calm.matches ? 0 : ms / 1000;
    const mid = h / 2;

    if (state === 'thinking' || state === 'reconnecting') {
      for (let i = 0; i < 3; i++) {
        const lift = calm.matches ? 0 : Math.max(0, Math.sin(t * 6 - i * 0.9));
        c.globalAlpha = 0.45 + 0.55 * lift;
        c.beginPath();
        c.arc(w / 2 + (i - 1) * 10, mid - lift * 5, 3.2, 0, Math.PI * 2);
        c.fill();
      }
      c.globalAlpha = 1;
      return;
    }
    if (state === 'drawing') {
      c.lineWidth = 2.6;
      c.beginPath();
      const reach = calm.matches ? 1 : (t * 1.5) % 1.35;
      for (let i = 0; i <= 40 && i / 40 <= reach; i++) {
        const k = i / 40;
        const x = 4 + k * (w - 8);
        const y = mid + Math.sin(k * Math.PI * 5) * 7 * (1 - k * 0.45);
        if (i === 0) c.moveTo(x, y);
        else c.lineTo(x, y);
      }
      c.stroke();
      return;
    }
    c.lineWidth = 3.6;
    for (let i = 0; i < BARS; i++) {
      const shape = 1 - Math.abs(i - 2) * 0.24;
      const wobble = calm.matches ? 1 : 0.75 + 0.25 * Math.sin(t * 9 + i * 1.7);
      const tall = state === 'muted' ? 0 : Math.min(1, level * 7) * (h / 2 - 3) * shape * wobble;
      const x = w / 2 + (i - 2) * 7;
      c.beginPath();
      c.moveTo(x, mid - Math.max(0.6, tall));
      c.lineTo(x, mid + Math.max(0.6, tall));
      c.stroke();
    }
  }

  return {
    /** speaker: returns Gemini's audio stream once it exists. onLevel and onSpeaker get the loudness of
     *  the microphone and of Gemini's voice ten times a second. */
    start({ mic, speaker, state, onLevel, onSpeaker = () => {} }) {
      this.stop();
      let micLevel = () => 0;
      let speakerLevel = null;
      let speakerWide = null;
      try {
        audio = new (window.AudioContext || window.webkitAudioContext)();
        audio.resume?.().catch(() => {});
        micLevel = listen(audio, mic);
        // Longer than the interval, so no word falls between two looks, however slowly the page paints.
        const wide = listen(audio, mic, 8192);
        levelTimer = setInterval(() => {
          onLevel(wide());
          const stream = speakerWide ? null : speaker?.();
          if (stream?.getAudioTracks?.().length) {
            try { speakerWide = listen(audio, stream, 8192); } catch {}
          }
          onSpeaker(speakerWide ? speakerWide() : 0);
        }, LEVEL_EVERY_MS);
      } catch {}
      let smooth = 0;
      const loop = ms => {
        frame = requestAnimationFrame(loop);
        const heard = micLevel();
        const now = state();
        let level = heard;
        if (now === 'talking') {
          const stream = speakerLevel ? null : speaker?.();
          if (audio && stream?.getAudioTracks?.().length) {
            try { speakerLevel = listen(audio, stream); } catch { speakerLevel = () => 0.05; }
          }
          level = speakerLevel ? speakerLevel() : 0.05;
        }
        smooth = Math.max(level, smooth * 0.86);
        paint(now, smooth, ms);
      };
      frame = requestAnimationFrame(loop);
    },
    stop() {
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      clearInterval(levelTimer);
      audio?.close().catch(() => {});
      audio = null;
    }
  };
}
