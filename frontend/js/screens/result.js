/*
 * Step 4 · नतीजा (#/case/{id}/result): the case status FROM THE SERVER and each demand's final
 * result after the citizen's answers, that nothing was sent anywhere, and ONE way on: the feedback.
 * Every chip comes from labels.js, so "समाधान हुआ" and green appear only after the citizen's हाँ.
 * The model's explanation is never shown here: only the citizen's answer and the verified quote.
 */
import { api } from "../api.js";
import { el, fold, msgBox, notice } from "../dom.js";
import {
  chip, errorScreen, loadingScreen, mainButton, outlineButton, pinned, retryUnless404, screenHead, setFrame,
  showScreen, statusChip, stepBar,
} from "../frame.js";
import { answerText, finalChip, firstUnsaved, notFoundText, verifiedQuote } from "../labels.js";
import { sayable, shownText } from "../listen.js";
import { pressLine } from "../say.js";
import { quoteSpeech, resultRowSpeech, statusSpeech } from "../spoken.js";
import { clearEditReturn, getAnswers, isDraftStale, setEditReturn } from "../store.js";
import { MAKE_NEW, NEED_ANSWERS, SAVED_TEXT, STALE_DRAFT_TEXT, unsavedChangeText } from "../text.js";
import { makeFeedback } from "./feedback.js";

const TITLE = "आपकी बात के बाद नतीजा";
const CHANGE_HINT = "जवाब बदलने पर फ़ीडबैक फिर से बनेगा।";
const NEXT_STEP = "विभाग तक अपनी बात पहुँचाने के लिए फ़ीडबैक बनाएं और सरकारी पोर्टल पर खुद डालें।";

export async function render(ctx) {
  const id = ctx.id;
  clearEditReturn(); // this result entry is on screen now: an older "बदलें" mark no longer applies
  setFrame({ back: `#/case/${id}` });
  loadingScreen();
  let c;
  try {
    c = await api(`/api/cases/${id}`);
  } catch (err) {
    if (ctx.isCurrent()) errorScreen(err.message, retryUnless404(err, () => render(ctx)));
    return;
  }
  if (!ctx.isCurrent()) return;
  if (!c.report) return location.replace(`#/case/${id}/report`);

  // A result needs a SAVED answer on every demand (answers only in this tab do not count: the
  // feedback is built from what the server has). No demands at all is treated the same way.
  const demands = c.demands || [];
  if (!demands.length || demands.some((d) => !d.answer)) return showNeedAnswers(c, id);

  // An answer changed on a demand screen and not saved (e.g. left with the back key): this screen
  // still shows the saved one, so it says so, and its one button opens that demand instead of the
  // feedback, which would be built from the old answer. The same test as Steps 3 and 5.
  const u = firstUnsaved(demands, getAnswers(id));
  const unsaved = u >= 0 ? unsavedChangeText(u + 1) : null;
  // The stale note only while no new draft exists; the new draft replaces the old one.
  const stale = isDraftStale(id) && !c.feedback_draft;
  const msg = sayable(msgBox(), "संदेश");
  const main = unsaved ? editButton(id, u + 1, `माँग ${u + 1} खोलें`) : feedbackButton(ctx, c, msg, stale);
  // The block nearest the main button ends with its words, as they are NOW (an error can change them).
  const press = (node) => [shownText(node), pressLine(main.textContent.trim())];

  showScreen(
    stepBar(4),
    screenHead(TITLE, { demo: c.synthetic }),
    sayable(el("div", { class: "result-status" },
      el("p", { class: "result-status-label" }, "शिकायत की स्थिति:"),
      statusChip(c.status, "chip-big")), "स्थिति", () => statusSpeech(c)), // the server's status, never computed here
    sayable(notice(SAVED_TEXT, "ok"), "सहेजा गया"),
    unsaved ? sayable(notice(unsaved, "warn"), "सहेजना बाकी", press) : null,
    stale ? sayable(notice(STALE_DRAFT_TEXT, "info"), "फ़ीडबैक पुराना") : null,
    el("ol", { class: "result-list" }, demands.map((d, i) => resultRow(c, d, i + 1))),
    sayable(el("p", { class: "small" }, CHANGE_HINT), "जवाब बदलना"),
    unsaved ? null : sayable(notice(NEXT_STEP, "info"), "आगे क्या करें", press),
    // The message box sits right above the button, so an error is read where the citizen looks.
    pinned(msg, main),
  );
}

// Some demand has no saved answer yet: say so and send the citizen back to the demand list.
function showNeedAnswers(c, id) {
  const label = "माँगों पर बताएं";
  showScreen(
    stepBar(4),
    screenHead(TITLE, { demo: c.synthetic }),
    sayable(notice(NEED_ANSWERS, "info"), "ज़रूरी बात", () => [NEED_ANSWERS, pressLine(label)]),
    mainButton({ label, iconEnd: "next", href: `#/case/${id}` }),
  );
}

// One demand: number + words, the final chip (filled = the citizen decided, outline = the app read
// it), what the citizen said, the fixed text when the quote was not found, the verified quote one
// tap away, and "बदलें" to reopen THAT demand in edit mode. The words above the fold are one
// listening block, the quote in the fold another; the fold and the button are not in either.
function resultRow(c, d, n) {
  const quote = verifiedQuote(d);
  const said = `आपने कहा: ${answerText(d)}${d.note ? ` — ${d.note}` : ""}`;
  const href = `#/case/${c.id}/demand/${n}/edit`;
  const change = outlineButton({ label: "बदलें", icon: "pencil", href, small: true });
  change.addEventListener("click", () => setEditReturn(href)); // the edit screen comes BACK here
  // Three "बदलें" in a row sound the same to a screen reader: say which demand (hidden from sight).
  change.append(el("span", { class: "visually-hidden" }, ` (माँग ${n})`));
  const text = el("div", { class: "result-text" },
    el("h3", {}, `${n}. `, d.demand_hi),
    el("div", { class: "result-verdict" },
      chip(finalChip(d)),
      el("span", { class: "result-said" }, said)),
    // Never explanation_hi or next_step_hi here; for a not-found quote only the fixed text.
    d.evidence_status === "not_found" ? notice(notFoundText(d, c.report_unclear), "warn") : null);
  return el("li", { class: "card result-row" },
    sayable(text, `माँग ${n} का नतीजा`, () => resultRowSpeech(c, d, n), { group: "हर माँग का नतीजा" }),
    quote ? fold("रिपोर्ट में लिखा है",
      sayable(el("blockquote", { class: "quote" }, el("p", { class: "quote-text" }, `“${quote}”`)),
        `माँग ${n}: रिपोर्ट की बात`, () => [quoteSpeech(quote)])) : null,
    el("div", { class: "result-actions" }, change));
}

// The main button while a change is not saved: the demand's edit screen, which comes back here.
function editButton(id, n, label) {
  const href = `#/case/${id}/demand/${n}/edit`;
  const button = mainButton({ label, iconEnd: "next", href });
  button.addEventListener("click", () => setEditReturn(href));
  return button;
}

// The ONE main button. With a current draft it only opens Step 5; otherwise it asks the server for
// a draft (feedback.makeFeedback, shared with Step 5) and then opens Step 5.
function feedbackButton(ctx, c, msg, stale) {
  const id = c.id;
  if (c.feedback_draft) {
    return mainButton({ label: "फ़ीडबैक देखें", iconEnd: "next", href: `#/case/${id}/feedback` });
  }
  // "नया" after the answers changed, as on Step 5, so the same action has one name.
  const button = mainButton({ label: stale ? MAKE_NEW : "फ़ीडबैक बनाएं", icon: "pencil", onClick: make });
  async function make() {
    const draft = await makeFeedback(ctx, id, button, msg);
    if (draft !== null) location.hash = `#/case/${id}/feedback`;
  }
  return button;
}
