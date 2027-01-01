/*
 * What the listening blocks say on the three case screens where a wrong word would mislead: the
 * demand list, one demand, and the result. Each function speaks ONE block (the citizen taps a
 * block, then सुनें; js/listen.js). Pure functions, tested in tests/frontend/.
 *
 * Rules: a block says what it shows, in the same order; Hindi only; never "समाधान हुआ" before the
 * citizen's हाँ (every chip goes through labels.js); never an unchecked explanation.
 * No "/" between numbers: some voices read it as "slash", so "माँग 2 / 3" is spoken as words.
 */
import {
  checkChip, evidenceFor, answerText, finalChip, notFoundText, statusInfo, typeOf,
} from "./labels.js";
import { ANSWERS, QUESTIONS } from "./text.js";
import { tr } from "./lang.js";

// Step 3, the list: one demand's row. done = the demand has an answer (saved or in this tab).
export function listRowSpeech(d, n, done) {
  return [tr(`माँग ${n}: ${d.demand_hi}।`, `Demand ${n}: ${d.demand_hi}.`), done ? tr("आपने बताया।", "You answered.") : tr("बाकी।", "Not answered yet.")];
}

// Step 3, one demand: its four blocks. picked = the answer chosen on screen ("yes" / "no" /
// "unknown" / null), read at press time, so the question block always matches the buttons.
//   head      the demand
//   check     the app's check: the check chip (never "समाधान हुआ") and the plain-Hindi meaning
//   evidence  the report's verified words, or the fixed text when there are none
//   question  the question, its three buttons and the current pick
export function demandBlocks(d, n, total, unclear, picked) {
  const ev = evidenceFor(d, unclear);
  const choices = ANSWERS[typeOf(d)].map((a) => a.hi).join(", ");
  return {
    head: [tr(`माँग ${n}, कुल ${total} में से: ${d.demand_hi}।`, `Demand ${n} of ${total}: ${d.demand_hi}.`)],
    check: [
      tr(`रिपोर्ट से ऐप की जाँच, आपकी बात से पहले: ${checkChip(d).text}।`, `The app's check of the report, before your answer: ${checkChip(d).text}.`),
      // An unchecked quote's explanation is as unchecked as the quote: never said (ev.meaning is "").
      ev.kind !== "missing" && ev.meaning ? tr(`आसान भाषा में: ${ev.meaning}`, `In simple words: ${ev.meaning}`) : "",
    ].filter(Boolean),
    evidence: [ev.kind === "quote" ? quoteSpeech(ev.quote) : ev.text],
    question: [
      tr(`अब आप बताइए। ${QUESTIONS[typeOf(d)]}`, `Now you tell us. ${QUESTIONS[typeOf(d)]}`),
      tr(`तीन बटन हैं: ${choices}।`, `There are three buttons: ${choices}.`),
      picked ? tr(`आपने चुना है: ${answerText(d, picked)}।`, `You have chosen: ${answerText(d, picked)}.`) : "",
    ].filter(Boolean),
  };
}

// The report's own words, always introduced as such.
export function quoteSpeech(quote) {
  return tr(`रिपोर्ट में लिखा है: ${quote}`, `The report says: ${quote}`);
}

// Step 4: the case status from the server (the हाँ gate lives there).
export function statusSpeech(c) {
  return [tr(`शिकायत की स्थिति: ${statusInfo(c.status).hi}।`, `Complaint status: ${statusInfo(c.status).hi}.`)];
}

// Step 4: one demand's result row (its verified quote is a block of its own, in the fold).
export function resultRowSpeech(c, d, n) {
  return [
    tr(`माँग ${n}: ${d.demand_hi}।`, `Demand ${n}: ${d.demand_hi}.`),
    tr(`नतीजा: ${finalChip(d).text}।`, `Result: ${finalChip(d).text}.`),
    d.answer ? tr(`आपने कहा: ${answerText(d)}।`, `You said: ${answerText(d)}.`) : "",
    d.note ? tr(`आपकी बात: ${d.note}`, `What you said: ${d.note}`) : "",
    d.evidence_status === "not_found" ? notFoundText(d, c.report_unclear) : "",
  ].filter(Boolean);
}
