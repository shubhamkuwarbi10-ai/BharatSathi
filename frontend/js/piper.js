/*
 * The Piper voice: a natural Hindi neural voice that runs on the app's own server (backend/tts.py),
 * played here with one <audio> element. js/speech.js decides when to use it: Piper first when the
 * server has it, the device's own Hindi voice when it does not or when a part fails.
 *
 * Why the parts one by one: a block is cut into parts of at most 20 words (speech.js speechParts).
 * Part 1 is asked for, played, and part 2 is fetched WHILE part 1 plays, so the first word comes
 * after one short wait instead of after the whole block was made.
 *
 * Made ahead (2026-12-30): when a screen opens, preparePiper() sends all its parts to
 * /api/tts/prepare, so the server makes them in the background before सुनें is pressed. On a slow
 * host that removes most pauses between parts; fixed lines were already made at build time.
 *
 * Privacy: the text goes only to the server that served this page (the same server that already
 * holds the case), never to an online voice service. The pure part (silentWav) is tested in Node.
 */
import { api, apiAudio } from "./api.js";

// ------------------------------------------------------------ is Piper there? (once per page load)

let state = null; // null = not known yet, true / false = the server's answer
let voiceName = null; // the server's voice file name, e.g. "hi_IN-priyamvada-medium" (for the credit)
let asking = null;

// A promise of true/false. A failed request is not kept, so the next press asks again.
export function piperReady() {
  if (state !== null) return Promise.resolve(state);
  if (!asking) {
    asking = api("/api/tts")
      .then((answer) => {
        state = Boolean(answer && answer.available === true);
        voiceName = state && typeof answer.voice === "string" ? answer.voice : null;
        return state;
      })
      .catch(() => false)
      .finally(() => { asking = null; });
  }
  return asking;
}

// false only once the server said it has no Piper voice (then the browser's voice is used at once).
export const piperMaybe = () => state !== false;

// The voice's name once piperReady() has said yes, else null.
export const piperVoice = () => voiceName;

// ------------------------------------------------------------ made ahead

// One id per page load: the server keeps one list of parts per id and replaces it on the next call.
const client = (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function")
  ? crypto.randomUUID() : `c${Date.now()}${Math.random().toString(36).slice(2)}`;
let lastSent = "";

// Ask the server to make these parts now, in this order (the screen's parts, the chosen block's
// first). Nothing is sent when the server has no Piper voice or the list did not change. Failures
// are ignored: the parts are then made when they are played, as before.
export function preparePiper(parts) {
  if (state === false || !parts.length) return;
  const key = JSON.stringify(parts);
  if (key === lastSent) return;
  piperReady().then((ok) => {
    if (!ok || key === lastSent) return;
    lastSent = key;
    api("/api/tts/prepare", { method: "POST", body: { client, texts: parts } }).catch(() => { lastSent = ""; });
  });
}

// ------------------------------------------------------------ a silent clip (pure)

// A WAV file of `samples` zero samples, 16-bit mono at `rate` Hz, as an ArrayBuffer.
export function silentWav(samples = 441, rate = 22050) {
  const bytes = samples * 2;
  const view = new DataView(new ArrayBuffer(44 + bytes));
  const text = (at, word) => [...word].forEach((ch, i) => view.setUint8(at + i, ch.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + bytes, true); text(8, "WAVE");
  text(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, bytes, true);
  return view.buffer;
}

// ------------------------------------------------------------ playing

let player = null; // the one <audio> element of the app
let silentUrl = null;
let current = null; // the run now playing: { cancel }

export const canPlayAudio = typeof window !== "undefined" && typeof window.Audio === "function"
  && typeof URL !== "undefined" && typeof URL.createObjectURL === "function";

// Called INSIDE the tap on सुनें: iPhones play sound later only from an element that was started
// by a tap. A 20 ms silent clip starts it; the voice then reuses the same element.
export function unlock() {
  if (!canPlayAudio) return;
  if (!player) player = new window.Audio();
  try {
    if (!silentUrl) silentUrl = URL.createObjectURL(new Blob([silentWav()], { type: "audio/wav" }));
    player.src = silentUrl;
    const started = player.play();
    if (started) started.catch(() => {}); // interrupted by the real clip, or refused: both fine
  } catch { /* the real clip will try again */ }
}

// Plays the parts in order. onDone() after the last one; onFail(i) when part i could not be made or
// played (the caller then speaks parts i… with the browser's voice). Neither runs after stopPiper().
// pauses[i]: ms of silence after part i (speech.js speechPlan); the next part is fetched meanwhile.
export function playParts(parts, onDone, onFail, pauses = []) {
  stopPiper();
  if (!player) player = new window.Audio();
  const controller = new AbortController();
  const urls = new Set();
  let stopped = false;
  let release = null; // ends the wait for the clip now playing

  const fetchPart = (i) => apiAudio("/api/tts", { text: parts[i] }, { signal: controller.signal })
    .then((blob) => { const url = URL.createObjectURL(blob); urls.add(url); return url; });
  const cleanUp = () => { urls.forEach((url) => URL.revokeObjectURL(url)); urls.clear(); };
  const play = (url) => new Promise((resolve, reject) => {
    release = resolve;
    player.onended = () => resolve();
    player.onerror = () => reject(new Error("audio"));
    player.src = url;
    const started = player.play();
    if (started) started.catch(reject); // e.g. the browser refused to play without a tap
  });

  current = {
    cancel() {
      stopped = true;
      controller.abort();
      player.onended = player.onerror = null;
      player.pause();
      if (release) release();
      cleanUp();
    },
  };

  (async () => {
    let next = fetchPart(0);
    for (let i = 0; i < parts.length; i += 1) {
      let url;
      try {
        url = await next;
        if (stopped) return;
        next = i + 1 < parts.length ? fetchPart(i + 1) : null; // made while this part plays
        if (next) next.catch(() => {}); // its failure is handled when its turn comes
        await play(url);
        if (next && pauses[i] > 0 && !stopped) {
          await new Promise((resolve) => { release = resolve; setTimeout(resolve, pauses[i]); });
        }
      } catch {
        if (!stopped) { current = null; cleanUp(); onFail(i); }
        return;
      }
      if (stopped) return;
      URL.revokeObjectURL(url);
      urls.delete(url);
    }
    current = null;
    cleanUp();
    onDone();
  })();
}

// Stops the Piper voice now (a new speech, "रोकें", a screen change). Calls neither onDone nor onFail.
export function stopPiper() {
  if (current) current.cancel();
  current = null;
}
