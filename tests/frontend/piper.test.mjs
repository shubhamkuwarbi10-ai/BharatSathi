// The Piper voice's pure part: the silent clip that unlocks audio on iPhones, and the Node defaults
// (no window: no audio, and Piper counts as "maybe there" until the server has answered).
import { test } from "node:test";
import assert from "node:assert/strict";

import { canPlayAudio, piperMaybe, silentWav } from "../../frontend/js/piper.js";

const text = (view, at, n) => String.fromCharCode(...new Uint8Array(view.buffer, at, n));

test("the silent clip is a valid 16-bit mono WAV of zeros", () => {
  const view = new DataView(silentWav(441, 22050));
  assert.equal(view.byteLength, 44 + 441 * 2);
  assert.equal(text(view, 0, 4), "RIFF");
  assert.equal(view.getUint32(4, true), 36 + 441 * 2);
  assert.equal(text(view, 8, 4), "WAVE");
  assert.equal(text(view, 12, 4), "fmt ");
  assert.equal(view.getUint16(20, true), 1); // PCM
  assert.equal(view.getUint16(22, true), 1); // mono
  assert.equal(view.getUint32(24, true), 22050);
  assert.equal(view.getUint32(28, true), 44100); // bytes per second
  assert.equal(view.getUint16(34, true), 16);
  assert.equal(text(view, 36, 4), "data");
  assert.equal(view.getUint32(40, true), 882);
  for (let i = 44; i < view.byteLength; i += 1) assert.equal(view.getUint8(i), 0);
});

test("without a browser there is no audio, and Piper is not ruled out before the server answers", () => {
  assert.equal(canPlayAudio, false);
  assert.equal(piperMaybe(), true);
});
