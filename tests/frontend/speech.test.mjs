// The speech text helpers: short utterances, "/" read as "या" only between Hindi words.
import { test } from "node:test";
import assert from "node:assert/strict";

import { chooseHindiVoice, PAUSE_MS, readMarks, readSlashes, sentences, speechParts, speechPlan, SPEECH_MAX_WORDS } from "../../frontend/js/speech.js";

const LOCAL_HI = { name: "local", lang: "hi-IN", localService: true };
const NETWORK_HI = { name: "online", lang: "hi_IN", localService: false };
const ENGLISH = { name: "english", lang: "en-IN", localService: true };
const HILIGAYNON = { name: "other", lang: "hil-PH", localService: true }; // starts with "hi", is not Hindi

test("a Hindi voice on the device is chosen, also when an online one comes first", () => {
  assert.equal(chooseHindiVoice([ENGLISH, NETWORK_HI, LOCAL_HI]), LOCAL_HI);
  assert.equal(chooseHindiVoice([NETWORK_HI, LOCAL_HI], true), LOCAL_HI);
});

test("an online Hindi voice is used only when allowed (the text would leave the phone)", () => {
  assert.equal(chooseHindiVoice([ENGLISH, NETWORK_HI]), null);
  assert.equal(chooseHindiVoice([ENGLISH, NETWORK_HI], false), null);
  assert.equal(chooseHindiVoice([ENGLISH, NETWORK_HI], true), NETWORK_HI);
});

test("no Hindi voice gives null, never another language", () => {
  assert.equal(chooseHindiVoice([]), null);
  assert.equal(chooseHindiVoice([ENGLISH, HILIGAYNON], true), null);
});

test("sentences end at the danda, not at the dots of a date", () => {
  assert.deepEqual(sentences("कार्य 12.03.2027 से शुरू होगा। ठीक है?"), ["कार्य 12.03.2027 से शुरू होगा।", "ठीक है?"]);
});

test("a slash between Hindi words is read as या, other slashes stay", () => {
  assert.equal(readSlashes("महोदय/महोदया"), "महोदय या महोदया");
  assert.equal(readSlashes("और/या"), "और या");
  assert.equal(readSlashes("दिनांक 5/3/2027"), "दिनांक 5/3/2027");
  assert.equal(readSlashes("पत्र 123/जल/2026"), "पत्र 123/जल/2026");
});

test("no utterance is longer than the word limit", () => {
  const long = Array.from({ length: 75 }, (_, i) => `शब्द${i}`).join(" ") + "।";
  for (const part of speechParts([long, "छोटा वाक्य।"])) {
    assert.ok(part.split(/\s+/).filter(Boolean).length <= SPEECH_MAX_WORDS, part);
  }
});

test("empty texts are skipped", () => {
  assert.deepEqual(speechParts(["", null, "नमस्ते।"]), ["नमस्ते।"]);
});

test("a pipe ends a sentence, other marks are a comma, and the pause grows to line and paragraph", () => {
  assert.equal(readMarks("राम घर गया| सीता आई॥"), "राम घर गया। सीता आई।");
  assert.equal(readMarks("सूचना: जल विभाग (काल्पनिक) - 10:30 बजे, 2026-27।"), "सूचना, जल विभाग, काल्पनिक, 10:30 बजे, 2026-27।");
  assert.equal(readMarks("- पहली बात;\nजल-विभाग"), "पहली बात\nजल-विभाग");
  const { sentence, line, paragraph } = PAUSE_MS;
  assert.deepEqual(speechPlan(["एक। दो|\nतीन\n\nचार", "पाँच।"]).map((p) => [p.text, p.pause]), [
    ["एक।", sentence], ["दो।", line], ["तीन", paragraph], ["चार", paragraph], ["पाँच।", paragraph],
  ]);
  const long = Array.from({ length: 30 }, (_, i) => `शब्द${i}`).join(" ") + "।";
  assert.deepEqual(speechPlan(long).map((p) => p.pause), [0, paragraph]);
});
