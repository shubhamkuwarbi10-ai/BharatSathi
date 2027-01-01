// English mode (js/lang.js): every fixed text in js/text.js is English, and English speech picks an
// English device voice. Node runs each test file in its own process, so setting the language here
// before the imports does not touch the other (Hindi) test files.
import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.window = { sessionStorage: { getItem: (key) => (key === "bharatsathi:lang" ? "en" : null) } };
const lang = await import("../../frontend/js/lang.js");
const text = await import("../../frontend/js/text.js");
const { chooseVoice, speechParts } = await import("../../frontend/js/speech.js");

const DEVANAGARI = /[\u0900-\u097F]/;

function strings(value) {
  if (typeof value === "string") return [value];
  if (typeof value === "function") return value.length === 1 ? strings(value(3)) : [];
  if (value && typeof value === "object") return Object.values(value).flatMap(strings);
  return [];
}

test("the switch is read from this tab's storage", () => {
  assert.equal(lang.LANG, "en");
  assert.equal(lang.tr("सुनें", "Listen"), "Listen");
});

test("every fixed text in text.js is English", () => {
  const all = Object.values(text).flatMap(strings);
  assert.ok(all.length > 40);
  for (const s of all) assert.ok(!DEVANAGARI.test(s), s);
});

test("English speech: an Indian English device voice first, full stops end sentences", () => {
  const voices = [
    { lang: "en-US", localService: true }, { lang: "en_IN", localService: true }, { lang: "hi-IN", localService: true },
  ];
  assert.equal(chooseVoice(voices, "en"), voices[1]);
  assert.equal(chooseVoice([{ lang: "en-GB", localService: false }], "en"), null);
  assert.deepEqual(speechParts("The report came on 12.03.2027. It says the work is done."),
    ["The report came on 12.03.2027.", "It says the work is done."]);
});
