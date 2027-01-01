/*
 * Step 3 · one demand (#/case/{id}/demand/{n}, and .../edit when opened from Step 4's "बदलें").
 * The proof and the decision on one screen: the app's check (chip + the code-verified quote), then
 * the citizen's own answer (three big buttons) and an optional note.
 *
 * Safety: the chip is ALWAYS checkChip (never "समाधान हुआ" or green before हाँ); when the quote
 * was not found only the fixed text from evidenceFor() is shown, never explanation_hi.
 * Each tap and each key press is kept in this tab (store.js), so back or reload loses nothing.
 * The server hears the answers once, in ONE POST /confirm, on the last demand or in edit mode.
 * Edit mode saves THIS demand only: a change left unsaved on another demand is never sent unseen.
 */
import { el, fold, msgBox, notice, setBusy, clearBusy, setMsg, setMsgSoon } from "../dom.js";
import { icon } from "../icons.js";
import { api, TIMEOUT } from "../api.js";
import { sayable, sayField, sayFold } from "../listen.js";
import { answerNow, checkChip, evidenceFor, noteNow, typeOf } from "../labels.js";
import { demandBlocks } from "../spoken.js";
import { ANSWERS, QUESTIONS, STAYS_HERE_TEXT } from "../text.js";
import {
  chip, demandStepBar, errorScreen, loadingScreen, mainButton, retryUnless404, screenHead, setFrame, showScreen,
} from "../frame.js";
import {
  clearAnswer, clearAnswers, clearFeedbackEdit, getAnswers, markDraftStale, setAnswer, takeEditReturn,
} from "../store.js";
import { tr } from "../lang.js";

const CHECK_LABEL = tr("रिपोर्ट से ऐप की जाँच (आपकी बात से पहले)", "The app's check of the report (before your answer)");
const PICK_ONE = tr("ऊपर एक बटन चुनें: हाँ, नहीं या पता नहीं।", "Choose one button above: Yes, No or Don't know.");
// The server refuses a longer note (HTTP 413): MAX_NOTE_CHARS in backend/main.py, the same number
// (tests/test_api_hardening.py checks). The box stops typing there instead.
const MAX_NOTE_CHARS = 2000;

export async function render(ctx) {
  const { id, n, edit } = ctx;
  setFrame({ back: edit ? `#/case/${id}/result` : n > 1 ? `#/case/${id}/demand/${n - 1}` : `#/case/${id}` });
  loadingScreen();
  let c;
  try {
    c = await api(`/api/cases/${id}`, { timeout: TIMEOUT.normal });
  } catch (err) {
    if (ctx.isCurrent()) errorScreen(err.message, retryUnless404(err, () => render(ctx)));
    return;
  }
  if (!ctx.isCurrent()) return;
  // replace(): the back key never lands on a demand screen that only redirects.
  if (!c.report) return location.replace(`#/case/${id}/report`);
  const total = (c.demands || []).length;
  if (n < 1 || n > total) return location.replace(`#/case/${id}`);
  draw(ctx, c, total);
}

function draw(ctx, c, total) {
  const { id, n, edit } = ctx;
  const d = c.demands[n - 1];
  const type = typeOf(d);
  const choices = ANSWERS[type]; // information demands get "मिली" words, never "काम"
  const local = getAnswers(id);
  let picked = answerNow(d, local); // this tab's choice, else the saved one (labels.js)

  const note = el("textarea", {
    id: "demand-note", class: "demand-note", rows: 3, maxlength: MAX_NOTE_CHARS, value: noteNow(d, local),
  });
  const keep = () => setAnswer(id, d.id, picked, note.value);
  note.addEventListener("input", keep);

  const buttons = choices.map((a) => el("button", {
    type: "button",
    class: `demand-answer demand-answer--${a.value}`,
    "aria-pressed": String(a.value === picked),
    onclick: () => choose(a.value),
  }, icon(a.icon), el("span", { class: "demand-answer-text" }, a.hi),
  // "आपका जवाब" (after a small CSS square) is for the eye only: aria-pressed says "chosen" to a
  // screen reader, and the button's name must not change with its state. Not "चुना": that word
  // belongs to the listening block the citizen picked to hear.
  el("span", { class: "demand-chosen", "aria-hidden": "true" }, tr("आपका जवाब", "Your answer"))));
  // The listening blocks' words (spoken.js), read at press time: the question block says the pick NOW.
  const blocks = () => demandBlocks(d, n, total, c.report_unclear, picked);
  // The question is a block of its own (the legend); the three buttons are not part of it.
  const question = el("fieldset", { class: "demand-question" },
    sayable(el("legend", {}, QUESTIONS[type]), tr("सवाल", "Question"), () => blocks().question),
    el("div", { class: "demand-answers" }, buttons));
  const pickMsg = sayable(msgBox(), tr("संदेश", "Message")); // "choose one" right under the buttons it is about
  pickMsg.id = "pick-msg";
  buttons[0].setAttribute("aria-describedby", "pick-msg"); // focus goes there with that message
  const saveMsg = sayable(msgBox(), tr("संदेश", "Message")); // a failed save right above the button that failed

  function choose(value) {
    if (value === picked) return; // pressing the chosen one again changes nothing
    picked = value;
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(choices[i].value === value)));
    keep(); // stored the moment it is tapped
    setMsg(pickMsg, "");
  }

  // While the save runs nothing can change, so the answers sent are the answers on screen
  // (a disabled fieldset turns off all three answer buttons; setBusy turns off the main button).
  function lock(on) {
    question.disabled = on;
    note.readOnly = on;
  }

  const last = n === total;
  const main = mainButton(edit
    ? { label: tr("बदलाव सहेजें", "Save changes"), icon: "check", onClick: next }
    : last
      ? { label: tr("नतीजा देखें", "See result"), icon: "check", onClick: next }
      : { label: tr("आगे", "Next"), iconEnd: "next", onClick: next });

  function next() {
    if (!picked) {
      setMsg(pickMsg, PICK_ONE, "error");
      buttons[0].focus();
      return;
    }
    keep();
    if (edit) return save(backToResult);
    if (!last) {
      location.hash = `#/case/${id}/demand/${n + 1}`;
      return;
    }
    // The result needs every answer: go to the first demand that has none yet (here or saved).
    const now = getAnswers(id);
    const gap = c.demands.findIndex((x) => !answerNow(x, now));
    if (gap >= 0) {
      location.hash = `#/case/${id}/demand/${gap + 1}`;
      return;
    }
    save(() => { location.hash = `#/case/${id}/result`; });
  }

  // Opened with Step 4's "बदलें": go BACK to that result entry, so the history does not get two
  // result entries in a row (the first back press would then seem to do nothing). Opened any
  // other way (a link, a reload of an old tab): replace this entry with the result.
  function backToResult() {
    if (takeEditReturn(location.hash)) history.back();
    else location.replace(`#/case/${id}/result`);
  }

  // ONE request with every demand's answer; the current demand uses what is on screen now. The
  // others: on the way through Step 3, this tab's choice, else the saved one; in edit mode, the
  // SAVED one only, so a change the citizen walked away from on another demand is not sent.
  async function save(go) {
    const now = getAnswers(id);
    const all = c.demands.map((x) => ({
      demand_id: x.id,
      answer: x.id === d.id ? picked : edit ? x.answer || null : answerNow(x, now),
      note: (x.id === d.id ? note.value : edit ? x.note || "" : noteNow(x, now)).trim(),
    }));
    // Edit mode forgets only this demand's tab entry; another demand's unsaved change stays, and
    // Steps 3-5 keep pointing at it.
    const forget = () => (edit ? clearAnswer(id, d.id) : clearAnswers(id));
    // Nothing differs from what the server holds: no request, so the server does not delete a
    // feedback draft that still fits (and the citizen is not told "आपने जवाब बदले").
    const same = all.every((a, i) => a.answer === (c.demands[i].answer || null) && a.note === (c.demands[i].note || "").trim());
    if (same) {
      forget();
      go();
      return;
    }
    setMsg(saveMsg, "");
    setBusy(main, tr("सहेजा जा रहा है…", "Saving…"));
    lock(true);
    try {
      // The server takes yes / no / unknown only; a demand with no answer at all (possible in edit
      // mode) is left out rather than failing the whole save.
      await api(`/api/cases/${id}/confirm`, {
        method: "POST", body: { answers: all.filter((a) => a.answer) }, timeout: TIMEOUT.normal,
      });
    } catch (err) {
      if (!ctx.isCurrent()) return; // every answer is still in the store
      lock(false);
      clearBusy(main);
      setMsgSoon(saveMsg, err.message, "error");
      return;
    }
    if (c.feedback_draft) markDraftStale(id); // the server has just deleted that draft
    clearFeedbackEdit(id); // changes to that draft do not fit the next one
    forget();
    if (ctx.isCurrent()) go();
  }

  const noteFold = fold(tr("कुछ और लिखना है? (चाहें तो)", "Want to add something? (optional)"),
    sayField(el("div", {}, el("label", { for: "demand-note" }, tr("असल में क्या हुआ?", "What really happened?")), note), tr("आपकी बात", "Your note")));
  noteFold.open = Boolean(note.value); // a note already written stays in sight

  const ev = evidenceFor(d, c.report_unclear);
  showScreen(
    demandStepBar(n, total, c.demands.map((x) => Boolean(answerNow(x, local)))),
    sayable(screenHead(tr(`माँग ${n}: ${d.demand_hi}`, `Demand ${n}: ${d.demand_hi}`), { demo: c.synthetic }), tr("माँग", "Demand"), () => blocks().head),
    el("section", { class: "demand-report" },
      sayable(el("div", { class: "demand-check" },
        el("h3", { class: "demand-label" }, CHECK_LABEL),
        // Always the check chip, never the final label: before हाँ an Addressed demand is neutral.
        el("p", {}, chip(checkChip(d))),
        // The plain-Hindi meaning sits with the check it explains. Never for an unchecked quote.
        ev.kind !== "missing" && ev.meaning ? el("p", {}, tr(`आसान भाषा में: ${ev.meaning}`, `In simple words: ${ev.meaning}`)) : null),
      tr("ऐप की जाँच", "App's check"), () => blocks().check),
      sayable(evidenceBlock(ev), tr("रिपोर्ट की बात", "What the report says"), () => blocks().evidence)),
    el("h3", { class: "demand-divider" }, tr("अब आप बताइए", "Now you tell us")),
    question,
    pickMsg,
    noteFold,
    saveMsg,
    // In the flow, not pinned: a pinned bar could cover "पता नहीं" on a small phone.
    main,
    sayable(el("p", { class: "small demand-stays" }, STAYS_HERE_TEXT), tr("ज़रूरी बात", "Important")),
    d.rule_note ? sayFold(tr("ऐप का नियम", "App's rule"), tr("ऐप ने ऐसा क्यों कहा?", "Why did the app say this?"), el("p", {}, tr(`ऐप का नियम: ${d.rule_note}`, `App's rule: ${d.rule_note}`))) : null,
  );
}

// What the report says about this demand (labels.evidenceFor decides which kind).
function evidenceBlock(ev) {
  if (ev.kind === "missing") {
    // The quote failed the code check: the fixed text ONLY. explanation_hi is as unchecked as the
    // quote, so it is never read here (not even ev.meaning).
    return notice(ev.text, "warn");
  }
  if (ev.kind === "quote") {
    return el("blockquote", { class: "quote demand-quote" },
      el("p", { class: "quote-label" }, icon("page"), el("span", {}, tr("रिपोर्ट में लिखा है:", "The report says:"))),
      el("p", { class: "quote-text" }, `“${ev.quote}”`));
  }
  // "none": a demand the report never mentions.
  return el("div", { class: "card demand-none" }, el("p", { class: "demand-muted" }, ev.text));
}
