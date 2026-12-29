// Unit tests for the frontend's pure logic (labels, speech text). Run: node --test tests/frontend
// (tests/test_frontend_js.py runs them from pytest when Node is installed).
// The main rule under test: "समाधान हुआ" and a green chip appear ONLY after the citizen's हाँ.
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  answerNow, answerText, checkChip, chipFor, evidenceFor, finalChip, firstUnsaved, labelHi, notFoundText, noteNow,
  resumeFor, someUnanswered, statusInfo,
} from "../../frontend/js/labels.js";
import {
  demandBlocks, listRowSpeech, quoteSpeech, resultRowSpeech, statusSpeech,
} from "../../frontend/js/spoken.js";
import {
  ADDRESSED_UNCONFIRMED_HI, LABELS, NOT_FOUND_TEXT, STATUS, UNCLEAR_TEXT,
} from "../../frontend/js/text.js";

const SOLVED = "समाधान हुआ";
const MODEL_LABELS = ["Addressed", "Unverified", "Promised later", "Deflected"];
const STATUSES = ["found", "not_required", "not_found"];
const ANSWERS = [null, "yes", "no", "unknown"];
const TYPES = ["action", "information"];
const EXPLANATION = "मॉडल की बिना जाँची व्याख्या।"; // a marker: must never appear for not_found

// rules.shown_label() from the backend, copied here so the tests can build realistic demands.
function shownLabel(model, status, answer) {
  const base = status === "not_found" ? "Evidence not found" : model;
  if (answer === "yes") return "Addressed";
  if (answer === "no" && (base === "Unverified" || base === "Addressed" || base === "Evidence not found")) return "Disputed";
  return base;
}

function demand({ model = "Unverified", status = "found", answer = null, type = "action", id = 1 } = {}) {
  return {
    id, position: id, demand_hi: "हैंडपंप की मरम्मत", demand_type: type,
    model_label: model, shown_label: shownLabel(model, status, answer),
    evidence_quote: status === "found" ? "हैंडपंप की मरम्मत करा दी गई है" : null,
    evidence_status: status, rule_note: null,
    explanation_hi: EXPLANATION, next_step_hi: "अगला कदम।", answer, note: "",
  };
}

function* allDemands() {
  for (const model of MODEL_LABELS) for (const status of STATUSES) for (const answer of ANSWERS) for (const type of TYPES) {
    yield demand({ model, status, answer, type });
  }
}

test("the solved words are spelled as the app spells them", () => {
  assert.equal(SOLVED, LABELS.Addressed.hi);
  assert.equal(SOLVED, STATUS.resolved.hi);
});

test("Addressed before हाँ is a neutral report chip, never solved or green", () => {
  for (const type of TYPES) for (const answer of [null, "unknown"]) {
    const chip = chipFor("Addressed", { demand_type: type, answer });
    assert.equal(chip.text, ADDRESSED_UNCONFIRMED_HI[type]);
    assert.equal(chip.tone, "neutral");
    assert.equal(chip.icon, "page");
    assert.equal(chip.filled, false);
  }
});

test("Addressed after हाँ is the filled green solved chip", () => {
  const chip = chipFor("Addressed", { demand_type: "action", answer: "yes" });
  assert.deepEqual([chip.text, chip.tone, chip.icon, chip.filled], [SOLVED, "green", "check", true]);
});

test("the check chip never says solved, even after हाँ", () => {
  for (const d of allDemands()) {
    const chip = checkChip(d);
    assert.notEqual(chip.text, SOLVED, JSON.stringify(d));
    assert.notEqual(chip.tone, "green");
    assert.equal(chip.filled, false);
  }
});

test("a green or solved final chip only after हाँ", () => {
  for (const d of allDemands()) {
    const chip = finalChip(d);
    if (chip.text === SOLVED || chip.tone === "green" || chip.icon === "check") assert.equal(d.answer, "yes", JSON.stringify(d));
    if (chip.filled) assert.ok(d.answer === "yes" || d.answer === "no");
  }
});

test("Disputed uses information words for information demands", () => {
  assert.equal(labelHi("Disputed", { demand_type: "information" }), "आपके अनुसार जानकारी नहीं मिली");
  assert.equal(labelHi("Disputed", { demand_type: "action" }), "आपके अनुसार नहीं हुआ");
  assert.equal(chipFor("Disputed", { demand_type: "action", answer: "no" }).filled, true);
});

test("an unchecked quote never shows the model's explanation", () => {
  for (const unclear of [false, true]) for (const type of TYPES) {
    const ev = evidenceFor(demand({ status: "not_found", type }), unclear);
    assert.equal(ev.kind, "missing");
    assert.equal(ev.meaning, "");
    assert.ok(!ev.text.includes(EXPLANATION));
    assert.ok(ev.text.startsWith(unclear ? UNCLEAR_TEXT : NOT_FOUND_TEXT));
  }
  assert.equal(evidenceFor(demand({ status: "found" }), false).kind, "quote");
  assert.equal(evidenceFor(demand({ model: "Deflected", status: "not_required" }), false).kind, "none");
});

test("not-found text after हाँ/नहीं says the result rests on the answer", () => {
  assert.ok(notFoundText(demand({ status: "not_found", answer: "no" }), false).includes("आपके जवाब पर आधारित"));
  // "पता नहीं" is an answer too: the result row does not ask for one again.
  const unknown = notFoundText(demand({ status: "not_found", answer: "unknown" }), false);
  assert.equal(unknown, NOT_FOUND_TEXT);
  assert.ok(!unknown.includes("आप ही बताएं"));
  assert.equal(notFoundText(demand({ status: "not_found", answer: "unknown" }), true), UNCLEAR_TEXT);
  // Before any answer (the demand screen) it still asks.
  assert.ok(notFoundText(demand({ status: "not_found", answer: null }), false).includes("आप ही बताएं"));
});

test("answers in this tab win over saved ones; a note may be emptied on purpose", () => {
  const d = { id: 7, answer: "yes", note: "पुरानी बात" };
  assert.equal(answerNow(d, {}), "yes");
  assert.equal(answerNow(d, { 7: { answer: "no", note: "" } }), "no");
  assert.equal(answerNow(d, { 7: { answer: null, note: "x" } }), "yes"); // a note alone keeps the answer
  assert.equal(answerNow({ id: 8, answer: null }, {}), null);
  assert.equal(noteNow(d, {}), "पुरानी बात");
  assert.equal(noteNow(d, { 7: { answer: "yes", note: "" } }), "");
});

test("firstUnsaved finds the first changed answer or note, and nothing when all match", () => {
  const demands = [
    { id: 1, answer: "yes", note: "" },
    { id: 2, answer: "no", note: "सड़क टूटी है" },
    { id: 3, answer: "unknown", note: null },
  ];
  assert.equal(firstUnsaved(demands, {}), -1);
  assert.equal(firstUnsaved(demands, { 2: { answer: "no", note: "सड़क टूटी है " } }), -1); // spaces only
  assert.equal(firstUnsaved(demands, { 1: { answer: "yes", note: "" }, 3: { answer: "unknown", note: "" } }), -1);
  assert.equal(firstUnsaved(demands, { 3: { answer: "yes", note: "" } }), 2);
  assert.equal(firstUnsaved(demands, { 2: { answer: "no", note: "" }, 3: { answer: "yes", note: "" } }), 1);
  assert.equal(firstUnsaved([{ id: 4, answer: null, note: "" }], { 4: { answer: "yes", note: "" } }), 0);
});

test("answer words follow the demand type", () => {
  assert.equal(answerText({ demand_type: "information", answer: "yes" }), "हाँ, मिली");
  assert.equal(answerText({ demand_type: "action", answer: "no" }), "नहीं हुआ");
  assert.equal(answerText({ demand_type: "weird", answer: "unknown" }), "पता नहीं");
});

// Speech is now per block (tap a block, then सुनें), so the old whole-screen speech tests below check
// EVERY block of each screen instead, with the same assertions (changed on purpose, 2026-12-28).

test("no block of a demand screen says solved or reads an unchecked explanation", () => {
  for (const unclear of [false, true]) for (const d of allDemands()) for (const picked of ANSWERS) {
    const blocks = demandBlocks(d, 1, 3, unclear, picked);
    assert.deepEqual(Object.keys(blocks), ["head", "check", "evidence", "question"]);
    for (const [name, texts] of Object.entries(blocks)) {
      const text = texts.join(" ");
      assert.ok(text, `${name} says something`);
      assert.ok(!text.includes(SOLVED), `${name}: ${JSON.stringify(d)}`);
      if (d.evidence_status === "not_found") assert.ok(!text.includes(EXPLANATION), name);
      assert.ok(!/[A-Za-z]/.test(text), text); // Hindi only
      assert.ok(!/\d\s*\/\s*\d/.test(text), "no 'slash' between numbers");
    }
  }
  const info = Object.values(demandBlocks(demand({ type: "information" }), 1, 1, false, null)).flat().join(" ");
  assert.ok(info.includes("हाँ, मिली") && !info.includes("काम"));
});

test("a demand screen's blocks say what they show: the quote first names the report, the pick is current", () => {
  const found = demandBlocks(demand({ status: "found" }), 2, 3, false, "no");
  assert.deepEqual(found.evidence, [quoteSpeech("हैंडपंप की मरम्मत करा दी गई है")]);
  assert.ok(found.evidence[0].startsWith("रिपोर्ट में लिखा है:"));
  assert.ok(found.check.some((t) => t.includes(EXPLANATION))); // the checked quote's meaning sits with the check
  assert.ok(found.question.at(-1).includes("नहीं हुआ"));
  assert.ok(!demandBlocks(demand(), 2, 3, false, null).question.join(" ").includes("आपने चुना"));
  assert.ok(demandBlocks(demand({ status: "not_found" }), 1, 1, false, null).evidence[0].startsWith(NOT_FOUND_TEXT));
});

test("result blocks say solved only for a demand or case the citizen said हाँ to", () => {
  for (const unclear of [false, true]) for (const d of allDemands()) {
    const c = { status: d.answer === "yes" ? "resolved" : "disposed", report_unclear: unclear, demands: [d] };
    for (const texts of [statusSpeech(c), resultRowSpeech(c, d, 1)]) {
      const text = texts.join(" ");
      if (text.includes(SOLVED)) assert.equal(d.answer, "yes", JSON.stringify(d));
      if (d.evidence_status === "not_found") assert.ok(!text.includes(EXPLANATION));
      assert.ok(!/[A-Za-z]/.test(text), text);
    }
  }
  // The case status is the server's: "समाधान हुआ" only for a resolved case (every demand हाँ).
  for (const status of Object.keys(STATUS)) {
    assert.equal(statusSpeech({ status }).join(" ").includes(SOLVED), status === "resolved", status);
  }
});

test("a demand list row says its demand and whether it is answered, never a verdict", () => {
  for (const d of allDemands()) for (const done of [false, true]) {
    const text = listRowSpeech(d, 2, done).join(" ");
    assert.ok(text.startsWith("माँग 2: "));
    assert.ok(!text.includes(SOLVED));
    assert.ok(text.includes(done ? "आपने बताया" : "बाकी"));
  }
});

test("the answer-needed line shows only while some demand has no SAVED answer", () => {
  // Was: list speech says the line only then. The line is now its own block, shown when this is true.
  assert.equal(someUnanswered([demand({ id: 1 }), demand({ id: 2, answer: "yes" })]), true);
  assert.equal(someUnanswered([demand({ id: 1, answer: "no" }), demand({ id: 2, answer: "yes" })]), false);
  assert.equal(someUnanswered([demand({ id: 1, answer: "unknown" })]), false); // पता नहीं is an answer too
});

test("a Home card resumes at the step where the case stopped", () => {
  const base = { id: 7, status: "disposed", demand_count: 3 };
  assert.equal(resumeFor({ ...base, status: "pending", demand_count: 0 }).href, "#/case/7/report");
  assert.equal(resumeFor({ ...base }).label, "खोलें"); // an older server without the two fields
  assert.equal(resumeFor({ ...base, answered_count: 0, has_draft: false }).step, 3);
  assert.equal(resumeFor({ ...base, answered_count: 3, has_draft: false }).href, "#/case/7/result");
  assert.equal(resumeFor({ ...base, answered_count: 3, has_draft: true }).href, "#/case/7/feedback");
});

test("every label and status is plain Hindi and filled only when the citizen decided", () => {
  for (const info of Object.values(LABELS)) assert.ok(!/[A-Za-z]/.test(info.hi));
  for (const [key, info] of Object.entries(STATUS)) {
    assert.ok(!/[A-Za-z]/.test(info.hi));
    assert.equal(info.filled, key === "resolved" || key === "disputed");
  }
  assert.equal(statusInfo("nonsense").filled, false);
});
