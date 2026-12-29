// Tap-to-choose listening, the pure part (frontend/js/say.js): the hint said when nothing is chosen,
// the dock's status line, the text normaliser, and choosing / un-choosing a block.
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  blockTip, CHOOSE_TIP, CHOSEN_TIP, cleanText, EMPTY_BOX, fieldText, HINT, hintTexts, nextChoice, NOTHING_CHOSEN,
  pressLine, statusText, tabArrival,
} from "../../frontend/js/say.js";
import { speechParts } from "../../frontend/js/speech.js";

test("with nothing chosen, सुनें explains itself and names the blocks on the page", () => {
  assert.deepEqual(hintTexts(["सूचना", "परिचय", "5 कदम"]), [HINT, "इस पेज पर: सूचना, परिचय, 5 कदम।"]);
  assert.equal(HINT, "जो हिस्सा सुनना है, उसे छुएं, फिर 'सुनें' दबाएं।");
});

test("the hint says each name once, in page order, and skips empty names", () => {
  const labels = ["परिचय", "आपके मामले", "आपके मामले", "", null, "उदाहरण के मामले", "आपके मामले"];
  assert.deepEqual(hintTexts(labels), [HINT, "इस पेज पर: परिचय, आपके मामले, उदाहरण के मामले।"]);
});

test("a page without blocks gets only the first hint sentence", () => {
  assert.deepEqual(hintTexts([]), [HINT]);
  assert.deepEqual(hintTexts(undefined), [HINT]);
});

test("the dock's status says what a press will read", () => {
  assert.equal(statusText(null), NOTHING_CHOSEN);
  assert.equal(statusText(""), NOTHING_CHOSEN);
  assert.equal(statusText("माँग 2"), "चुना: माँग 2");
});

test("screen text is normalised for the voice: spaces folded, lines kept, middle dots become commas", () => {
  assert.equal(cleanText("  रिपोर्ट \u00A0 में\tलिखा   है  "), "रिपोर्ट में लिखा है");
  assert.equal(cleanText("\n\nपहली पंक्ति\n   \n\r\nदूसरी पंक्ति\n"), "पहली पंक्ति\nदूसरी पंक्ति");
  assert.equal(cleanText("कदम 3 पर रुके · 3 माँगें · 28 दिसंबर 2026"), "कदम 3 पर रुके, 3 माँगें, 28 दिसंबर 2026");
  assert.equal(cleanText(null), "");
  assert.equal(cleanText(undefined), "");
  assert.equal(cleanText(42), "42");
});

test("a normalised block still becomes one utterance per line", () => {
  assert.deepEqual(speechParts([cleanText("शिकायत की स्थिति:\n  जवाब मिला  ")]), ["शिकायत की स्थिति:", "जवाब मिला"]);
});

test("a text box speaks what is in it, or that it is empty", () => {
  assert.equal(fieldText("  हैंडपंप   खराब है।  "), "हैंडपंप खराब है।");
  assert.equal(fieldText(""), EMPTY_BOX);
  assert.equal(fieldText(" \n\t "), EMPTY_BOX);
  assert.equal(EMPTY_BOX, "बॉक्स अभी खाली है।");
});

test("one block at a time: tap chooses, another tap moves the choice, the same tap un-chooses", () => {
  const a = { name: "a" };
  const b = { name: "b" };
  assert.equal(nextChoice(null, a), a);
  assert.equal(nextChoice(a, b), b);
  assert.equal(nextChoice(b, b), null);
  assert.equal(nextChoice(null, null), null);
});

test("a text box stays chosen when tapped again (that tap places the cursor)", () => {
  const box = { name: "box" };
  const other = { name: "other" };
  assert.equal(nextChoice(box, box, true), box);
  assert.equal(nextChoice(other, box, true), box);
  assert.equal(nextChoice(box, other, false), other);
});

test("Tab into a text box chooses it only going forward with nothing chosen", () => {
  const box = { name: "box" };
  const help = { name: "help line below the box" };
  assert.equal(tabArrival(null, box), box); // first stop on the way down: the box
  assert.equal(tabArrival(null, box, true), null); // Shift+Tab never chooses
  // The review's case: a block below the box was chosen, then Shift+Tab back up to the dock
  // passes the box. The choice must not change (and सुनें must still read the help line).
  assert.equal(tabArrival(help, box, true), help);
  assert.equal(tabArrival(help, box, false), help); // a forward pass never replaces a choice either
  assert.equal(tabArrival(box, box, true), box);
});

test("a screen reader hears whether a block can be chosen or is chosen", () => {
  assert.equal(blockTip(false), CHOOSE_TIP);
  assert.equal(blockTip(true), CHOSEN_TIP);
  assert.notEqual(CHOOSE_TIP, CHOSEN_TIP);
});

test("the press line names the button, and nothing without one", () => {
  assert.equal(pressLine("आगे"), "आगे बढ़ने के लिए नीचे 'आगे' दबाएं।");
  assert.equal(pressLine(""), "");
  assert.equal(pressLine(null), ""); // the feedback guide when its button is above it, not below
});

test("every fixed listening sentence is Hindi only", () => {
  for (const text of [HINT, NOTHING_CHOSEN, EMPTY_BOX, statusText("माँग 1"), pressLine("आगे"), CHOOSE_TIP, CHOSEN_TIP]) {
    assert.ok(!/[A-Za-z]/.test(text), text);
  }
});
