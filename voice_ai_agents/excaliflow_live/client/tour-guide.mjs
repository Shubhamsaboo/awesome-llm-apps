// Puts a tour together on the page: Gemini's sentences, the camera, the spotlight and the film.

import { createTour } from '../src/tour.mjs';

const QUIET_FOR_MS = 200;
const SPEAKER_LEVEL = 0.01;
const MIC_LEVEL = 0.02;
const SAME_REQUEST_MS = 6000; // Gemini sometimes asks twice
const HINT_MS = 30_000;
const LAST_SHOT_MS = 1500; // the camera pulls back to the whole board before the film ends

/**
 * getBridge(): the canvas. send(text): ask Gemini. film: see tour-recorder.mjs. say(text): show what was done.
 * Every tour is filmed, so "save that as a video" works afterwards without running it again.
 */
export function createTourGuide({ getBridge, send, film, say, now = () => performance.now(), later = setTimeout, cancel = clearTimeout }) {
  let wanted = false;
  let filming = false;
  let label = '';
  let loudAt = 0;
  let savedAt = -Infinity;
  let brokeOffAt = 0; // when the tour last paused or ended
  let ending = null;
  let run = 0; // tells a film that ends late that its tour is no longer the current one

  const save = () => {
    wanted = false;
    if (now() - savedAt < SAME_REQUEST_MS) return true;
    if (!film.save()) return false;
    savedAt = now();
    say('Saved the walkthrough video');
    return true;
  };
  const dropFilm = () => {
    run++;
    cancel(ending);
    ending = null;
    filming = false;
    savedAt = -Infinity;
    film.discard();
  };

  const tour = createTour({
    now,
    send,
    hasBox: id => Boolean(getBridge()?.getElements().some(e => e.id === id)),
    visit(stop) {
      const { at, of } = tour.position();
      label = `${at} of ${of}`;
      getBridge()?.tourVisit?.(stop.id, stop.arrows);
    },
    onPause() {
      brokeOffAt = now();
      label = '';
      getBridge()?.tourEnd?.({ fit: false });
      film.pause();
    },
    onDone() {
      brokeOffAt = now();
      label = '';
      getBridge()?.tourEnd?.();
      if (!filming) return;
      const mine = run;
      ending = later(async () => {
        ending = null;
        const ok = await film.finish();
        if (mine !== run) return;
        filming = false;
        if (!wanted) return;
        wanted = false;
        if (!ok || !save()) say('Could not make the video');
      }, LAST_SHOT_MS);
    }
  });

  return {
    get active() { return tour.active; },
    get paused() { return tour.paused; },
    /** "2 of 7" while a tour runs. */
    get label() { return label; },
    /** What to say next, for a while after a tour stops. */
    hint() {
      if (now() - brokeOffAt > HINT_MS) return '';
      if (tour.paused) return 'Say “go on” to continue';
      return this.hasVideo() && savedAt === -Infinity ? 'Say “save that as a video”' : '';
    },
    /** True from the end of a tour until the board changes. */
    hasVideo: () => !tour.active && !tour.paused && (film.ready || filming),
    begin(stops) {
      dropFilm();
      wanted = false;
      filming = film.start();
      return tour.begin(stops);
    },
    resume() {
      const text = tour.resume();
      if (text) film.resume();
      return text;
    },
    /** Save the film when this tour ends. False when this browser cannot film. */
    wantVideo() {
      wanted = filming;
      return filming;
    },
    /** True when it is saved now, false when it saves itself after the last second is filmed. */
    saveVideo() {
      if (film.ready) return save();
      wanted = true;
      return false;
    },
    /** Someone touched the board. */
    touched: () => tour.pause(),
    /** The board is different now, so a finished film no longer shows it. */
    boardChanged() {
      if (!tour.active && !tour.paused && (film.ready || filming) && !wanted) dropFilm();
    },
    event: ev => tour.event(ev),
    /** Loudness of Gemini's voice as it leaves the speaker. */
    speakerLevel(rms) {
      if (rms > SPEAKER_LEVEL) loudAt = now();
    },
    /** Loudness of the microphone. */
    micLevel(rms) {
      if (rms > MIC_LEVEL) tour.heardSomething();
    },
    tick: () => tour.tick({ quiet: now() - loudAt >= QUIET_FOR_MS }),
    /** The call ended. */
    stop() {
      if (tour.active) getBridge()?.tourEnd?.();
      tour.stop();
      label = '';
      // A finished film that was asked for is still saved; anything half done is thrown away.
      if (!(wanted && ending)) dropFilm();
    }
  };
}
