/*
 * What a label, an answer or a case status is called, and what the citizen sees for one demand.
 * Pure functions (no page access), so tests/frontend/ can check them with Node.
 *
 * The safety rule this file keeps: "समाधान हुआ" (and a green chip) appears ONLY after the citizen's
 * हाँ. Before it, an Addressed demand names the report as its source in a neutral chip.
 */
import {
  ADDRESSED_UNCONFIRMED_HI, ANSWERS, ASK_YOU, DISPUTED_INFO_HI, LABELS, NOT_FOUND_ANSWERED_TEXT,
  NOT_FOUND_TEXT, NOT_MENTIONED_TEXT, STATUS, UNCLEAR_ANSWERED_TEXT, UNCLEAR_TEXT,
} from "./text.js";
import { tr } from "./lang.js";

// "information" or "action"; anything unexpected counts as action (the stricter wording).
export function typeOf(d) {
  return d && d.demand_type === "information" ? "information" : "action";
}

// The check's label before the citizen answered. Mirrors rules.shown_label(model_label, status, None).
function labelBeforeAnswer(d) {
  return d.evidence_status === "not_found" ? "Evidence not found" : d.model_label;
}

// हाँ or नहीं: after these the shown label comes from the citizen, not from the check.
function saidYesOrNo(d) {
  return d.answer === "yes" || d.answer === "no";
}

// The Hindi words for a label. d gives the demand type and the citizen's answer, if any.
export function labelHi(name, d) {
  const type = typeOf(d);
  if (name === "Disputed" && type === "information") return DISPUTED_INFO_HI;
  if (name === "Addressed" && !(d && d.answer === "yes")) return ADDRESSED_UNCONFIRMED_HI[type];
  return (LABELS[name] || { hi: name }).hi;
}

// What a chip shows: { text, tone, icon, filled, dashed }.
// filled = the citizen decided it (their हाँ made it Addressed, or their नहीं made it Disputed).
// outline = the app read it in the report. Green and the check icon only after हाँ.
export function chipFor(name, d) {
  const yes = Boolean(d && d.answer === "yes");
  if (name === "Addressed" && !yes) {
    return { text: ADDRESSED_UNCONFIRMED_HI[typeOf(d)], tone: "neutral", icon: "page", filled: false, dashed: false };
  }
  const info = LABELS[name] || { tone: "grey", icon: "alert" };
  return {
    text: labelHi(name, d),
    tone: info.tone,
    icon: info.icon,
    filled: (name === "Addressed" && yes) || name === "Disputed",
    dashed: name === "Evidence not found",
  };
}

// The app's own check, named as before any answer (so never "समाधान हुआ", even after हाँ).
export function checkChip(d) {
  return chipFor(labelBeforeAnswer(d), { demand_type: d.demand_type });
}

// The label after the citizen's answer (shown_label is computed by the server).
export function finalChip(d) {
  return chipFor(d.shown_label, d);
}

export function statusInfo(status) {
  return STATUS[status] || { hi: status, tone: "grey", icon: "info", filled: false };
}

// The answer in the same words as the button that was pressed ("हाँ, मिली" / "हाँ हुआ").
export function answerText(d, answer = d.answer) {
  const choice = ANSWERS[typeOf(d)].find((a) => a.value === answer);
  return choice ? choice.hi : "";
}

// The fixed text for a demand whose quote the code could not find (it replaces the unchecked
// model explanation, on screen and in speech).
export function notFoundText(d, unclear) {
  if (saidYesOrNo(d)) return unclear ? UNCLEAR_ANSWERED_TEXT : NOT_FOUND_ANSWERED_TEXT;
  // "पता नहीं" is an answer too: do not ask for one again (Step 4 shows "आपने कहा: पता नहीं").
  if (d.answer === "unknown") return unclear ? UNCLEAR_TEXT : NOT_FOUND_TEXT;
  return `${unclear ? UNCLEAR_TEXT : NOT_FOUND_TEXT} ${ASK_YOU[typeOf(d)]}`;
}

// ---- Answers chosen in this tab (store.getAnswers: { "<demand id>": { answer, note } }) vs saved.

// This tab's answer for a demand if there is one, else the saved one, else null.
export function answerNow(d, local) {
  const mine = local && local[d.id];
  return (mine && mine.answer) || d.answer || null;
}

// This tab's note if there is one, else the saved one.
export function noteNow(d, local) {
  const mine = local && local[d.id];
  if (mine && typeof mine.note === "string") return mine.note;
  return d.note || "";
}

// Whether some demand has no SAVED answer: Step 3's list then shows the हाँ-gate sentence
// (ANSWER_NEEDED_TEXT). An answer only in this tab does not count: the server has not seen it.
export function someUnanswered(demands) {
  return demands.some((d) => !d.answer);
}

// The index of the first demand whose answer or note in this tab differs from what the server
// saved, or -1. Steps 3, 4 and 5 use this ONE test, so they agree on what is "not saved yet".
export function firstUnsaved(demands, local) {
  return demands.findIndex((d) => Boolean(local && local[d.id])
    && (answerNow(d, local) !== (d.answer || null) || noteNow(d, local).trim() !== (d.note || "").trim()));
}

// What the report says about one demand, for the demand screen (before the citizen's answer):
//   kind "quote":   the code found the quote in the report; meaning = the plain-Hindi explanation.
//   kind "none":    a Deflected demand the report never mentions; meaning = the explanation.
//   kind "missing": the quote failed the code check. Only fixed text; the model's explanation is
//                   neither shown nor spoken, because it is as unchecked as the quote.
// The text is about the CHECK (the chip above it says "before your answer"), so it never
// contradicts a later answer.
export function evidenceFor(d, unclear) {
  if (d.evidence_status === "not_found") {
    return { kind: "missing", quote: null, meaning: "", text: notFoundText({ demand_type: d.demand_type }, unclear) };
  }
  if (d.evidence_status === "found" && d.evidence_quote) {
    return { kind: "quote", quote: d.evidence_quote, meaning: d.explanation_hi || "", text: "" };
  }
  return { kind: "none", quote: null, meaning: d.explanation_hi || "", text: NOT_MENTIONED_TEXT };
}

// The verified quote for the result screen's "रिपोर्ट में लिखा है" fold, or null.
export function verifiedQuote(d) {
  return d.evidence_status === "found" && d.evidence_quote ? d.evidence_quote : null;
}

// Where a case on Home stopped and the ONE button that resumes it.
// item = a GET /api/cases entry. answered_count and has_draft may be missing on an older server:
// then every case with a report just opens its demand list ("खोलें").
export function resumeFor(item) {
  const id = item.id;
  if (item.status === "pending") return { step: 2, label: tr("रिपोर्ट जोड़ें", "Add report"), href: `#/case/${id}/report` };
  const known = typeof item.answered_count === "number" && typeof item.has_draft === "boolean";
  if (!known || !item.demand_count) return { step: 3, label: tr("खोलें", "Open"), href: `#/case/${id}` };
  if (item.answered_count < item.demand_count) return { step: 3, label: tr("माँगों पर बताएं", "Answer the demands"), href: `#/case/${id}` };
  if (!item.has_draft) return { step: 4, label: tr("फ़ीडबैक बनाएं", "Make feedback"), href: `#/case/${id}/result` };
  return { step: 5, label: tr("फ़ीडबैक देखें", "See feedback"), href: `#/case/${id}/feedback` };
}
