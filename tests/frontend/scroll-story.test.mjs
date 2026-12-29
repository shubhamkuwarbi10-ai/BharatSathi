// The scroll-linked motion's arithmetic (frontend/js/scroll-story.js). The one rule that matters
// for reading: a statement is fully inked by the time its middle is at 55% of the screen, so pale
// words are only ever below the middle.
import { test } from "node:test";
import assert from "node:assert/strict";

import { exitAmount, inkedWords, pageProgress } from "../../frontend/js/scroll-story.js";

test("the hero's exit runs from 0 (top on screen) to 1 (gone), and never past either end", () => {
  assert.equal(exitAmount(120, 800), 0);
  assert.equal(exitAmount(0, 800), 0);
  assert.equal(exitAmount(-400, 800), 0.5);
  assert.equal(exitAmount(-800, 800), 1);
  assert.equal(exitAmount(-5000, 800), 1);
  assert.equal(exitAmount(-10, 0), 0); // a hero with no height (hidden) does not move
});

test("a statement inks from its top at 90% of the screen to its middle at 55%", () => {
  const vh = 800;
  const height = 200;
  const words = 16;
  assert.equal(inkedWords(vh, height, vh, words), 0); // still below the screen
  assert.equal(inkedWords(vh * 0.9, height, vh, words), 0); // just starting
  const done = vh * 0.55 - height / 2; // top when the middle is at 55%
  assert.equal(inkedWords(done, height, vh, words), words);
  assert.equal(inkedWords(done - 300, height, vh, words), words); // past the middle: stays inked
  const halfway = (vh * 0.9 + done) / 2;
  assert.equal(inkedWords(halfway, height, vh, words), words / 2);
});

test("the page progress line is empty at the top, full at the very end, and never past either", () => {
  assert.equal(pageProgress(0, 3000, 800), 0);
  assert.equal(pageProgress(1100, 3000, 800), 0.5);
  assert.equal(pageProgress(2200, 3000, 800), 1);
  assert.equal(pageProgress(2600, 3000, 800), 1); // overscroll (a phone's bounce)
  assert.equal(pageProgress(-40, 3000, 800), 0);
  assert.equal(pageProgress(0, 800, 800), 0); // a page that fits the screen
});
